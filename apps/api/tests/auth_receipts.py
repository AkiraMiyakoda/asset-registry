"""Private, write-only evidence for the disposable test cluster (never ship with app).

No cleanup reads populate this stream. A RETURNING receipt is provisional until
the *same* outer xid is committed. No password hash or token digest is exported.
"""

import json
import os
import re
import subprocess
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import Engine, event, text

from app.cli.bootstrap_admin import create_admin

# Field tags avoid serializing credential material into the cross-process journal.
FIELDS = {
    "users": "id email display_name role password_hash is_active auth_version created_at updated_at edit_token must_change_password temporary_expires_at",
    "sessions": "id user_id token_digest auth_version created_at expires_at revoked_at",
    "audit_logs": "id actor_id action target_type target_id details request_id occurred_at",
}


def require(ok):
    if not ok:
        raise RuntimeError("Authentication fixture ownership lost")


def projection(fields):
    parts = []
    for name in fields:
        if name in ("password_hash", "token_digest"):
            expr = (
                "encode(sha256("
                + (
                    "convert_to(password_hash,'UTF8')"
                    if name == "password_hash"
                    else "token_digest"
                )
                + "),'hex')"
            )
        elif name.endswith("_at"):
            expr = "extract(epoch FROM " + name + ")::text"
        else:
            expr = name
        parts.append("'" + name + "'," + expr)
    return "jsonb_build_object(" + ",".join(parts) + ")"


def fixture_sql(sql):
    """Only explicitly declared setup changes can enter the fixture ledger."""
    return text(sql + " /* fixture_identity */").execution_options(t5_setup=True)


def epoch(value):
    from datetime import UTC, datetime
    from decimal import Decimal

    offset = value - datetime(1970, 1, 1, tzinfo=UTC)
    return Decimal(offset.days * 86400 + offset.seconds) + Decimal(offset.microseconds).scaleb(-6)


def observe(send):
    def before(conn, cursor, statement, params, ctx, many):
        sql = " ".join(statement.split())
        registered = ctx.execution_options.get("t5_setup") or sql.endswith("/* fixture_identity */")
        if sql.endswith("/* fixture_identity */"):
            sql = sql.removesuffix("/* fixture_identity */").rstrip()
            statement = statement.replace("/* fixture_identity */", "").rstrip()
        runtime = conn.engine.url.username == "asset_app"
        pruning = sql.startswith(
            "DELETE FROM asset_registry.sessions WHERE id IN ( SELECT id FROM asset_registry.sessions WHERE LEAST(expires_at,revoked_at) < clock_timestamp()"
        ) and sql.endswith("LIMIT 500 FOR UPDATE SKIP LOCKED)")
        if not registered and not runtime and not pruning:
            return statement, params
        if pruning:
            ctx.identity_table = "pruned"
            ctx.identity_insert = False
            return (
                statement + " RETURNING pg_current_xact_id()::text,jsonb_build_object('id',id)",
                params,
            )
        match = re.match(r"(INSERT INTO|UPDATE) asset_registry\.(users|sessions|audit_logs)\b", sql)
        if not match:
            return statement, params
        insert = match[1] == "INSERT INTO"
        table = match[2]
        if table == "audit_logs" and not ctx.execution_options.get("t5_bootstrap"):
            return statement, params
        require(not many and ";" not in sql)
        if insert:
            require(bool(registered) or (table == "sessions" and runtime))
            fields = FIELDS[table].split()
        else:
            assignment = sql.split(" SET ", 1)[1].split(" WHERE ")[0].split(" RETURNING ")[0]
            names = [a.split("=")[0].strip() for a in assignment.split(",")]
            if registered:
                allowed = {
                    "users": {"role", "display_name", "is_active", "auth_version", "updated_at"},
                    "sessions": {"created_at", "expires_at", "revoked_at"},
                }
                require(set(names) <= allowed[table])
            else:
                require(
                    (table, assignment)
                    in {
                        (
                            "users",
                            "password_hash=%(hash)s, edit_token=%(edit)s, must_change_password=false, temporary_expires_at=NULL",
                        ),
                        ("users", "auth_version=auth_version+1, updated_at=clock_timestamp()"),
                        ("sessions", "revoked_at=clock_timestamp()"),
                    }
                )
            fields = ["id", *names]
        ctx.identity_table = table
        ctx.identity_insert = insert
        suffix = "," if " RETURNING " in sql else " RETURNING "
        return statement.rstrip() + suffix + "pg_current_xact_id()::text," + projection(
            fields
        ), params

    def after(conn, cursor, statement, params, ctx, many):
        if not hasattr(ctx, "identity_table"):
            return
        result = cursor.pgresult
        require(result is not None and result.ntuples == cursor.rowcount and result.nfields >= 2)
        for i in range(result.ntuples):
            xid = result.get_value(i, result.nfields - 2).decode()
            data = json.loads(result.get_value(i, result.nfields - 1))
            if (
                ctx.identity_table == "users"
                and not ctx.identity_insert
                and "password_hash" in data
            ):
                from hashlib import sha256

                require(
                    result.ntuples == 1
                    and str(params["id"]) == data["id"]
                    and str(params["edit"]) == data["edit_token"]
                    and data["password_hash"] == sha256(params["hash"].encode()).hexdigest()
                    and data["must_change_password"] is False
                    and data["temporary_expires_at"] is None
                )
            if (
                ctx.identity_table == "sessions"
                and ctx.identity_insert
                and not ctx.execution_options.get("t5_setup")
            ):
                # The service supplies both IDs, version, digest and both instants.
                from hashlib import sha256

                require(
                    str(params["id"]) == data["id"]
                    and str(params["user"]) == data["user_id"]
                    and data["token_digest"] == sha256(bytes(params["digest"])).hexdigest()
                    and data["auth_version"] == params["version"]
                    and data["revoked_at"] is None
                    and str(epoch(params["started"])) == data["created_at"]
                    and str(epoch(params["expiry"])) == data["expires_at"]
                )
            send([xid, ctx.identity_table, ctx.identity_insert, data])

    event.listen(Engine, "before_cursor_execute", before, retval=True)
    event.listen(Engine, "after_cursor_execute", after)

    def close():
        event.remove(Engine, "after_cursor_execute", after)
        event.remove(Engine, "before_cursor_execute", before)

    return close


@contextmanager
def recording(records):
    global active
    require(active is None)
    active = records
    close = observe(records.append)
    try:
        yield
    finally:
        close()
        active = None


def fixture_sessions(c, declared):
    """Explicit issuance for the joint-cleanup test's two synthetic sessions."""
    from hashlib import sha256

    if active is None:
        raise RuntimeError("Unregistered synthetic sessions")
    for user in declared:
        key = uuid4()
        digest = user.bytes * 2
        row = c.execute(
            text("""INSERT INTO asset_registry.sessions VALUES(:id,:owner,:digest,1,now(),now()+interval '1 hour',NULL)
              RETURNING pg_current_xact_id()::text,extract(epoch from created_at)::text,extract(epoch from expires_at)::text"""),
            dict(id=key, owner=user, digest=digest),
        ).one()
        active.append(
            [
                row[0],
                "sessions",
                True,
                dict(
                    id=str(key),
                    user_id=str(user),
                    auth_version=1,
                    token_digest=sha256(digest).hexdigest(),
                    created_at=row[1],
                    expires_at=row[2],
                    revoked_at=None,
                ),
            ]
        )


def initialize(c, adapter, email, name, encoded, record):
    """Issue the identifiers independently, before either INSERT."""
    ids = [uuid4() for _ in range(4)]
    owner, edit, request, marker = ids
    require(len(set(ids)) == 4)
    record["seed"] = [str(x) for x in ids]
    with (
        patch("app.cli.bootstrap_admin.uuid4", side_effect=ids[:3]),
        patch("app.auth.service.uuid4", return_value=marker),
    ):
        c.execution_options(t5_setup=True, t5_bootstrap=True)
        try:
            require(create_admin(adapter, email, name, encoded))
        finally:
            c.execution_options(t5_setup=False, t5_bootstrap=False)
    if c.in_nested_transaction():
        record["outer"] = str(c.scalar(text("SELECT pg_current_xact_id()::text")))
    return owner, edit, marker


active: list | None = None


def foreign(directory):
    if active is None:
        raise RuntimeError("Observation ended")
    for line in (directory / "writes").read_bytes().splitlines():
        active.append(json.loads(line)[1])


def in_container():
    if active is None:
        raise RuntimeError("Observation ended")
    active.extend(container_events(int(active[0][0])))


def container_events(start):
    project = os.environ["TEST_COMPOSE_PROJECT"]
    [container] = subprocess.check_output(
        [
            "docker",
            "ps",
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--filter",
            "label=com.docker.compose.service=api",
        ],
        text=True,
        timeout=5,
    ).split()
    payload = subprocess.check_output(
        ["docker", "exec", "-i", container, "python", "/app/auth_receipts.py"],
        input=str(int(start)).encode(),
        stderr=subprocess.DEVNULL,
        timeout=5,
    )
    return json.loads(payload)


def verify(c, record, remote=()):
    if not record:
        raise RuntimeError("Missing identity evidence")
    owner, edit, request, marker = record["seed"]
    users: dict = {}
    sessions: dict = {}
    bootstrap: dict = {}
    expected = {"users": users, "sessions": sessions, "audit_logs": bootstrap}
    statuses = {}
    for xid, table, insert, row in (*record["writes"], *remote):
        if xid not in statuses:
            statuses[xid] = c.scalar(text("SELECT pg_xact_status(CAST(:x AS xid8))"), dict(x=xid))
        if statuses[xid] == "aborted":
            continue
        require(
            statuses[xid] == "committed"
            or c.scalar(text("SELECT pg_current_xact_id_if_assigned()::text")) == xid
            and record.get("outer") == xid
        )
        if table == "pruned":
            require(row["id"] in sessions)
            del sessions[row["id"]]
            continue
        rows = expected[table]
        uid = row["id"]
        if insert:
            require(uid not in rows)
            if table == "sessions":
                require(
                    row["user_id"] in users
                    and row["auth_version"] == users[row["user_id"]]["auth_version"]
                )
            if table == "users":
                require(
                    row["auth_version"] == 1
                    and row["is_active"]
                    and not row["must_change_password"]
                    and row["temporary_expires_at"] is None
                )
                require(record["initial"].get(uid) == row["edit_token"])
            rows[uid] = row.copy()
        else:
            require(uid in rows)
            rows[uid].update(row)
    require(
        owner in users and record["initial"][owner] == edit and set(record["initial"]) == set(users)
    )
    require(set(bootstrap) == {marker})
    log = bootstrap[marker]
    require(
        log["action"] == "auth.bootstrap_admin"
        and log["target_type"] == "user"
        and log["target_id"] == owner
        and log["actor_id"] is None
        and log["request_id"] == request
        and log["details"] == {"edit_token_after": edit}
    )
    for table, planned in expected.items():
        clause = " WHERE action='auth.bootstrap_admin'" if table == "audit_logs" else ""
        actual = c.scalars(
            text(
                "SELECT "
                + projection(FIELDS[table].split())
                + " FROM asset_registry."
                + table
                + clause
            )
        ).all()
        require(len(actual) == len(planned) and all(planned.get(r["id"]) == r for r in actual))

    return {key: row["edit_token"] for key, row in users.items()}


def serve():
    """Disposable local-auth container only. Owner-only, never under Playwright output."""
    import sys
    from pathlib import Path
    from threading import Lock

    if os.environ.get("DB_NAME") != "asset_registry_test" or os.environ.get("AUTH_MODE") != "local":
        raise RuntimeError("An isolated T5 container is required")
    directory = Path(os.environ.get("T5_PRIVATE_DIR", "/tmp/identity-receipts"))
    if __name__ == "__main__":
        start = int(sys.stdin.buffer.read(32))
        entries = []
        for index, raw in enumerate((directory / "writes").read_bytes().splitlines(), 1):
            sequence, receipt = json.loads(raw)
            require(index == sequence)
            if int(receipt[0]) >= start:
                entries.append(receipt)
        require(
            int((directory / "serial").read_text())
            == len((directory / "writes").read_bytes().splitlines())
        )
        sys.stdout.write(json.dumps(entries))
        return

    directory.mkdir(mode=0o700)
    lock = Lock()
    serial = 0
    fd = os.open(directory / "writes", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    counter = os.open(directory / "serial", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)

    def emit(receipt):
        nonlocal serial
        with lock:
            serial += 1
            size = str(serial).encode()
            require(os.pwrite(counter, size, 0) == len(size))
            buf = (json.dumps([serial, receipt]) + "\n").encode()
            require(os.write(fd, buf) == len(buf))

    observe(emit)


if __name__ in ("__main__", "auth_receipts") or (
    __name__ == "tests.auth_receipts" and os.environ.get("T5_PRIVATE_DIR")
):
    serve()
    if __name__ != "__main__":
        from app.main import app as app
