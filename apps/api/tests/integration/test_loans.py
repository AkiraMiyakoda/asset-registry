from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, text

from app.api.asset_models import MAX_VERSION as L
from tests import auth_receipts
from tests.conftest import eventually
from tests.inspect_e2e import api_time
from tests.integration import operation_ledger
from tests.integration.test_assets import (
    BODY,
    OTHER,
    PATH,
    blocked_by,
    browser,
    operate,
    records,
    remember,
)
from tests.integration.test_assets import stores as stores


def state(db):
    with db.connect() as c:
        return [
            c.execute(text("SELECT * FROM asset_registry." + table + " ORDER BY id")).all()
            for table in ["assets", "loans", "audit_logs"]
        ]


def create(c, code="TEST"):
    return c.post(PATH, json=BODY | {"asset_code": code}).headers["location"]


def me(c):
    return c.get("/api/v1/auth/me").json()["user"]["id"]


def test_policy(stores, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="uvicorn.error")
    with stores.begin() as c:
        second = str(
            c.scalar(
                auth_receipts.fixture_sql(
                    "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e RETURNING id"
                ),
                {"e": OTHER},
            )
        )
        c.execute(
            auth_receipts.fixture_sql("UPDATE asset_registry.users SET display_name='同名%_'")
        )
    with browser() as (a, _), browser(True) as (b, _):
        first = me(a)
        url = create(a)
        assert a.get(url).json()["current_loan"] is None
        candidates = "/api/v1/borrowers"
        history = "/api/v1/loans"
        for term, n in [("同名", 2), ("%_", 2), ("%%", 0), ("__", 0), ("他", 0)]:
            page = a.get(candidates, params={"q": term}).json()
            assert page["total"] == n
            if n:
                assert page["items"] == [
                    dict(id=k, display_name="同名%_") for k in sorted([first, second])
                ]
        assert b.get(candidates).status_code == 403
        assert a.get(candidates + "?page=3&page_size=1").json()["items"] == []
        for op in ("start-maintenance", "end-maintenance", "retire"):
            assert b.post(url + "/" + op, json={"version": 1}).status_code == 403
        for role in (first, str(uuid4())):
            assert (
                b.post(url + "/checkout", json={"version": 1, "borrower_id": role}).status_code
                == 403
            )
        assert (
            a.post(
                url + "/checkout", json={"version": 1}, headers={"X-CSRF-Token": "bad"}
            ).status_code
            == 403
        )
        assert (
            a.post(
                url + "/checkout", json={"version": 1}, headers={"Origin": "https://other.example"}
            ).status_code
            == 403
        )
        assert (
            a.post(PATH + "/" + str(uuid4()) + "/checkout", json={"version": 1}).status_code == 404
        )
        assert operate(stores, a, url, "checkout", 1).status_code == 200
        assert b.post(url + "/return", json={"version": 2}).status_code == 403
        sql = []

        @event.listens_for(b.app.state.auth.engine, "before_cursor_execute")
        def capture(conn, cursor, statement, *args):
            if "asset_registry.loans" in statement:
                sql.append(statement)

        assert b.get(url).json()["current_loan"] == {"is_mine": False}
        assert b.get(history).json() == dict(total=0, items=[], page=1, page_size=20)
        assert len(sql) == 2 and all("asset_registry.users" not in s for s in sql)
        assert "checked_out_at" not in sql[0] and "display_name" not in sql[0]
        assert operate(stores, a, url, "return", 2).status_code == 200
        assert operate(stores, a, url, "checkout", 3, borrower_id=second).status_code == 200
        assert b.get(url).json()["current_loan"] == {"is_mine": True}
        assert a.get(url).json()["current_loan"]["borrower"]["id"] == second
        assert b.get(history).json()["items"][0]["borrower"] == "SELF"
        assert b.get(history + "?page=2&page_size=1").json() == dict(
            total=1, items=[], page=2, page_size=1
        )
        assert a.get(history + "?page_size=1").json()["items"][0]["borrower"]["id"] == second
        assert a.get(history + "?page=3&page_size=1").json()["total"] == 2
        assert operate(stores, b, url, "return", 4).status_code == 200
        assert operate(stores, b, url, "checkout", 5).status_code == 200
        assert b.post(url + "/return", json={"version": 4}).status_code == 409
        assert operate(stores, a, url, "return", 6).status_code == 200
        assert a.post(url + "/return", json={"version": 7}).status_code == 409
        with stores.begin() as c:
            c.execute(
                auth_receipts.fixture_sql(
                    "UPDATE asset_registry.users SET is_active=false WHERE id=:id"
                ),
                {"id": second},
            )
        assert a.get(candidates).json()["total"] == 1
        for key in (second, str(uuid4())):
            r = a.post(url + "/checkout", json={"version": 7, "borrower_id": key})
            assert r.status_code == 409 and r.json()["code"] == "CONFLICT"
        with stores.begin() as conn:
            conn.execute(
                text(
                    "UPDATE asset_registry.loans SET checked_out_at=(SELECT min(checked_out_at) FROM asset_registry.loans)"
                )
            )
        assert [row["id"] for row in a.get(history).json()["items"]] == sorted(
            stores.ledger.loans, reverse=True
        )
        assert len(records(stores)) == 7
        assert not any(value in caplog.text for value in ("同名", second, OTHER))


def test_boundaries(stores):
    with browser() as (c, _):
        for i, (initial, op, target) in enumerate(
            [
                ("AVAILABLE", "checkout", "ON_LOAN"),
                ("AVAILABLE", "start-maintenance", "MAINTENANCE"),
                ("ON_LOAN", "return", "AVAILABLE"),
                ("MAINTENANCE", "end-maintenance", "AVAILABLE"),
                ("MAINTENANCE", "retire", "RETIRED"),
                ("AVAILABLE", "retire", "RETIRED"),
                *((s, "edit", s) for s in ("AVAILABLE", "ON_LOAN", "MAINTENANCE", "RETIRED")),
            ]
        ):
            for gap in [2, 1, 0]:
                url = create(c, f"A{i}-{gap}")
                version = L - gap
                if initial != "AVAILABLE":
                    setup = {
                        "ON_LOAN": "checkout",
                        "MAINTENANCE": "start-maintenance",
                        "RETIRED": "retire",
                    }[initial]
                    assert operate(stores, c, url, setup, 1).status_code == 200
                with stores.begin() as conn:
                    conn.execute(
                        text("UPDATE asset_registry.assets SET version=:v WHERE id=:id"),
                        dict(v=version, id=url.split("/")[-1]),
                    )
                # This committed test setup bypasses HTTP. Record the planned boundary,
                # never a value read back from the database.
                stores.ledger.rows[url.split("/")[-1]]["version"] = version
                before = state(stores)
                obj = c.get(url).json()
                assert c.patch(url, json=dict(name=obj["name"], version=version)).status_code == 200
                assert (
                    c.patch(url, json=dict(name=obj["name"], version=version - 1)).status_code
                    == 409
                )
                assert state(stores) == before
                r = (
                    c.patch(url, json=dict(name="変更", version=version))
                    if op == "edit"
                    else operate(stores, c, url, op, version)
                )
                after = state(stores)
                if gap <= int(target in {"ON_LOAN", "MAINTENANCE"}):
                    assert r.status_code == 409 and r.json()["code"] == "ASSET_VERSION_LIMIT"
                    assert before == after
                else:
                    assert r.status_code == 200 and r.json()["version"] == version + 1
                    assert r.json()["status"] == target
                    (stored,) = [row for row in after[0] if str(row.id) == obj["id"]]
                    assert api_time(r.json()["updated_at"]) == stored.updated_at
                    assert len(after[2]) == len(before[2]) + 1
                    if op not in {"checkout", "return"}:
                        assert before[1] == after[1]
                    else:
                        assert before[1] != after[1]
                    (audit,) = [
                        row
                        for row in records(stores)
                        if row["request_id"] == UUID(r.headers["x-request-id"])
                        and str(row["target_id"]) == obj["id"]
                    ]
                    assert audit["request_id"] == UUID(r.headers["x-request-id"])
                    assert (
                        audit["details"]["previous_version"] == version
                        and audit["details"]["new_version"] == version + 1
                    )
                    if op != "edit":
                        assert (
                            audit["details"]["previous_status"] == initial
                            and audit["details"]["new_status"] == target
                        )


def test_edges(stores):
    with browser() as (c, _):
        url = create(c)
        for version, (status, op) in enumerate(
            [
                ("AVAILABLE", "checkout"),
                ("ON_LOAN", "return"),
                ("AVAILABLE", "start-maintenance"),
                ("MAINTENANCE", "end-maintenance"),
                ("AVAILABLE", "retire"),
                ("RETIRED", None),
            ],
            1,
        ):
            assert c.get("/api/v1/dashboard").json()["by_status"][status] == 1
            assert c.get(PATH + "?status=" + status).json()["total"] == 1
            before = state(stores)
            for name, allowed in {
                "checkout": ["AVAILABLE"],
                "return": ["ON_LOAN"],
                "start-maintenance": ["AVAILABLE"],
                "end-maintenance": ["MAINTENANCE"],
                "retire": ["AVAILABLE", "MAINTENANCE"],
            }.items():
                if status not in allowed:
                    assert c.post(url + "/" + name, json={"version": version}).status_code == 409
            assert state(stores) == before
            if op:
                assert operate(stores, c, url, op, version).status_code == 200


def physical(conn):
    return conn.connection.driver_connection.info.backend_pid


def prove_wait(observer, waiting, holding, point):
    unrelated = physical(observer)
    assert len({waiting, holding, unrelated}) == 3
    eventually(lambda: blocked_by(observer, waiting, holding) or None, 1.5)
    assert not blocked_by(observer, waiting, unrelated)
    assert not blocked_by(observer, unrelated, holding)


@contextmanager
def watch(client, point):
    engine = client.app.state.auth.engine
    queue: Queue[int] = Queue()

    def target(conn, cursor, sql, *args):
        if (
            "FOR UPDATE" in sql
            and {
                "U": "FROM asset_registry.users WHERE id = ANY",
                "A": "FROM asset_registry.assets",
                "L": "FROM asset_registry.loans",
            }[point]
            in sql
        ):
            queue.put(physical(conn))

    event.listen(engine, "before_cursor_execute", target)
    try:
        yield queue
    finally:
        event.remove(engine, "before_cursor_execute", target)


def send(c, url, op, v, extra):
    if op == "edit":
        return c.patch(url, json=dict(version=v, name="競合"))
    return c.post(url + "/" + op, json=dict(version=v, **extra))


def test_serialization(stores):
    with (
        browser() as (a, _),
        browser(True) as (b, _),
        stores.connect() as observer,
        ThreadPoolExecutor(2) as pool,
    ):
        first, second = me(a), me(b)
        for i, (leader, follower, point) in enumerate(
            [
                ("checkout", "checkout", "A"),
                ("return", "return", "U"),
                ("checkout", "start-maintenance", "A"),
                ("start-maintenance", "checkout", "A"),
                ("checkout", "retire", "A"),
                ("retire", "checkout", "A"),
                ("return", "checkout", "A"),
                ("edit", "checkout", "A"),
                ("checkout", "edit", "A"),
                ("proxy", "proxy", "U"),
            ]
        ):
            url = create(a, str(i))
            other = create(b, "OTHER") if leader == "proxy" else url
            v = 1
            if leader == "return":
                assert operate(stores, a, url, "checkout", 1).status_code == 200
                v = 2
            proxy = leader == "proxy"
            if proxy:
                leader = follower = "checkout"
            holding: Queue[int] = Queue()
            release = Event()

            def pause(conn, cursor, sql, *args):
                if sql.startswith("INSERT INTO asset_registry.audit_logs"):
                    holding.put(physical(conn))
                    if not release.wait(6):
                        pytest.fail("barrier timeout")

            engine = a.app.state.auth.engine
            event.listen(engine, "after_cursor_execute", pause)
            try:
                with watch(b, point) as queue:
                    win = pool.submit(
                        send, a, url, leader, v, {"borrower_id": second} if proxy else {}
                    )
                    pid = holding.get(timeout=5)
                    lose = pool.submit(
                        send, b, other, follower, v, {"borrower_id": first} if proxy else {}
                    )
                    prove_wait(observer, queue.get(timeout=1.5), pid, point)
            finally:
                release.set()
                win.result()
                event.remove(engine, "after_cursor_execute", pause)
            r = win.result()
            assert r.status_code == 200
            remember(stores, a, url, leader, first, r, second if proxy else first)
            result = lose.result()
            assert result.status_code == (200 if proxy else 409)
            if proxy:
                remember(stores, b, other, follower, second, result, first)
            assert a.get(url).json()["version"] == v + 1
            assert engine.pool.checkedout() == b.app.state.auth.engine.pool.checkedout() == 0


@pytest.mark.parametrize(
    "point,scenario",
    [
        ("U", "revoke"),
        ("U", "role"),
        ("U", "disable"),
        ("A", "expire"),
        ("L", "expire"),
        ("A", "timeout"),
    ],
)
def test_wait_recheck(stores, point, scenario):
    from app.auth.service import invalidate_sessions

    with browser() as (a, _), stores.connect() as observer, ThreadPoolExecutor(1) as pool:
        uid = UUID(me(a))
        url = create(a)
        if point == "L":
            assert operate(stores, a, url, "checkout", 1).status_code == 200

        def business():
            return state(stores)[:2], records(stores)

        before = business()
        with stores.begin() as hold, watch(a, point) as queue:
            hold.execute(
                text(
                    "SELECT id FROM asset_registry."
                    + {"U": "users", "A": "assets", "L": "loans"}[point]
                    + " FOR UPDATE"
                )
            )
            extra = {}
            if scenario == "disable":
                extra["borrower_id"] = str(stores.ledger.second)
                hold.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.users SET is_active=false WHERE id=:id"
                    ),
                    {"id": stores.ledger.second},
                )
            if scenario == "role":
                hold.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.users SET role='MEMBER' WHERE id=:id"
                    ),
                    {"id": uid},
                )
            if scenario == "revoke":
                invalidate_sessions(hold.execution_options(t5_setup=True), uid)
            result = pool.submit(
                send,
                a,
                url,
                "return" if point == "L" else "checkout",
                2 if point == "L" else 1,
                extra,
            )
            prove_wait(observer, queue.get(timeout=1.5), physical(hold), point)
            if scenario == "expire":
                hold.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.sessions SET expires_at=clock_timestamp() WHERE user_id=:id"
                    ),
                    {"id": uid},
                )
            if scenario == "timeout":
                assert result.result(timeout=4).status_code == 503
        assert result.result().status_code == {"timeout": 503, "disable": 409}.get(scenario, 401)
        assert before == business()
        assert a.app.state.auth.engine.pool.checkedout() == 0
        with stores.begin() as c:
            for table in ("users", "assets", "loans"):
                c.execute(text("SELECT id FROM asset_registry." + table + " FOR UPDATE NOWAIT"))


def test_atomicity(stores):
    with browser() as (c, _):
        url = create(c)
        engine = c.app.state.auth.engine
        for op, v in [("checkout", 1), ("return", 2)]:
            before = state(stores)
            for failure in ("audit", "final", "zero"):

                def fail(conn, cursor, sql, *args):
                    if sql.startswith("INSERT INTO asset_registry.audit_logs"):
                        if failure == "audit":
                            conn.execute(text("SELECT 1 FROM asset_registry.audit_logs"))
                        elif failure == "final":
                            conn.execute(
                                auth_receipts.fixture_sql(
                                    "UPDATE asset_registry.sessions SET revoked_at=clock_timestamp()"
                                )
                            )

                def empty(conn, stmt, multi, params, options):
                    from sqlalchemy import Update, false

                    if (
                        failure == "zero"
                        and isinstance(stmt, Update)
                        and getattr(stmt.table, "name", None) == "assets"
                    ):
                        stmt = stmt.where(false())
                    return stmt, multi, params

                event.listen(engine, "before_execute", empty, retval=True)
                event.listen(engine, "after_cursor_execute", fail)
                try:
                    r = send(c, url, op, v, {})
                    assert r.status_code == {"audit": 503, "final": 401, "zero": 409}[failure]
                finally:
                    event.remove(engine, "after_cursor_execute", fail)
                    event.remove(engine, "before_execute", empty)
                assert state(stores) == before and engine.pool.checkedout() == 0
            assert operate(stores, c, url, op, v).status_code == 200


def test_prior_loan_replaced(stores):
    with browser() as (a, _), browser(True) as (b, _), ThreadPoolExecutor(1) as pool:
        url = create(a)
        assert operate(stores, a, url, "checkout", 1).status_code == 200
        ready, release = Event(), Event()

        def hold(conn, cursor, sql, *args):
            if "FROM asset_registry.loans" in sql and "FOR UPDATE" not in sql:
                ready.set()
                if not release.wait(8):
                    pytest.fail("prior read timed out")

        engine = b.app.state.auth.engine
        event.listen(engine, "after_cursor_execute", hold)
        # Supply even the future correct version: prior ID alone must block the return.
        future = pool.submit(send, b, url, "return", 4, {})
        try:
            assert ready.wait(4)
            assert operate(stores, a, url, "return", 2).status_code == 200
            assert operate(stores, a, url, "checkout", 3).status_code == 200
            before = state(stores)
        finally:
            release.set()
        result = future.result()
        event.remove(engine, "after_cursor_execute", hold)
        assert result.status_code == 409 and result.json()["code"] == "CONFLICT"
        assert state(stores) == before


def test_revocation_after_business(stores):
    from app.auth.service import invalidate_sessions

    with browser() as (c, _), stores.connect() as observer, ThreadPoolExecutor(2) as pool:
        uid = UUID(me(c))
        url = create(c)
        holding: Queue[int] = Queue()
        waiting: Queue[int] = Queue()
        release = Event()

        def pause(conn, cursor, sql, *args):
            if sql.startswith("INSERT INTO asset_registry.audit_logs"):
                holding.put(physical(conn))
                if not release.wait(6):
                    pytest.fail("barrier timeout")

        def revoke():
            with stores.begin() as conn:

                def watch_user(conn, cursor, sql, *args):
                    if "UPDATE asset_registry.users" in sql:
                        waiting.put(physical(conn))

                event.listen(conn, "before_cursor_execute", watch_user)
                invalidate_sessions(conn.execution_options(t5_setup=True), uid)

        engine = c.app.state.auth.engine
        event.listen(engine, "after_cursor_execute", pause)
        win = pool.submit(send, c, url, "start-maintenance", 1, {})
        try:
            leader = holding.get(timeout=4)
            other = pool.submit(revoke)
            prove_wait(observer, waiting.get(timeout=1.5), leader, "U")
        finally:
            release.set()
        assert win.result().status_code == 200
        other.result()
        event.remove(engine, "after_cursor_execute", pause)
        assert c.get(url).status_code == 401
        (started,) = [
            row
            for row in records(stores)
            if row["request_id"] == UUID(win.result().headers["x-request-id"])
            and str(row["target_id"]) == url.rsplit("/", 1)[1]
        ]
        assert started["action"] == "asset.maintenance_started"


def test_member_edges_and_broken_state(stores):
    with stores.begin() as conn:
        conn.execute(
            auth_receipts.fixture_sql(
                "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e"
            ),
            dict(e=OTHER),
        )
    with browser() as (a, _), browser(True) as (b, _):
        url = create(a)
        for status in ["AVAILABLE", "ON_LOAN", "MAINTENANCE", "RETIRED"]:
            before = state(stores)
            v = b.get(url).json()["version"]
            for op in ["start-maintenance", "end-maintenance", "retire"]:
                assert send(b, url, op, v, {}).status_code == 403
            for op in ("checkout", "return"):
                if (status, op) not in [("AVAILABLE", "checkout"), ("ON_LOAN", "return")]:
                    assert send(b, url, op, v, {}).status_code == 409
            assert state(stores) == before
            if status == "AVAILABLE":
                assert operate(stores, b, url, "checkout", v, borrower_id=me(b)).status_code == 200
            elif status == "ON_LOAN":
                assert operate(stores, b, url, "return", v).status_code == 200
                assert operate(stores, a, url, "start-maintenance", v + 1).status_code == 200
            elif status == "MAINTENANCE":
                assert operate(stores, a, url, "retire", v).status_code == 200
        try:
            with stores.begin() as conn:
                conn.execute(text("UPDATE asset_registry.assets SET status='ON_LOAN'"))
            broken = state(stores)
            assert a.get(url).status_code == 500
            assert send(a, url, "return", v, {}).status_code == 500
            assert send(a, url, "edit", v, {}).status_code == 500
            assert state(stores) == broken
        finally:
            with stores.begin() as conn:
                conn.execute(text("UPDATE asset_registry.assets SET status='RETIRED'"))


def check_disclosure(detail, pages, expected, hidden, logs):
    assert detail["current_loan"] == {"is_mine": False}
    assert pages == expected
    for value in (hidden["id"], hidden["borrower"]["id"], hidden["borrower"]["display_name"]):
        assert value not in str(detail) + str(pages) + logs
    # Asset timestamps may legitimately equal checkout time. Only allow the
    # member detail schema, and only the exact independently seeded own rows.
    assert set(detail) == {
        "id",
        "asset_code",
        "name",
        "category",
        "status",
        "updated_at",
        "created_at",
        "version",
        "manufacturer",
        "model",
        "serial_number",
        "notes",
        "current_loan",
    }
    assert hidden["checked_out_at"] not in logs


@pytest.mark.parametrize(("delta", "small"), [(1, False), (-1, True), (0, True), (0, False)])
def test_other_loans_do_not_move_member_pages(stores, caplog, monkeypatch, delta, small):
    import logging

    caplog.set_level(logging.INFO, logger="uvicorn.error")
    with stores.begin() as conn:
        conn.execute(
            auth_receipts.fixture_sql(
                "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e"
            ),
            {"e": OTHER},
        )
    with browser() as (admin, _), browser(True) as (member, _):
        url = create(admin)
        history = "/api/v1/loans"
        asset = url.rsplit("/", 1)[1]
        keys = sorted(uuid4() for _ in range(3))
        other = keys.pop(0 if small else -1)
        base = datetime(2025, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)
        end = base + timedelta(seconds=2)

        def stamp(t):
            return t.isoformat().replace("+00:00", "Z")

        def checkout(client, version, key):
            # Only the first issuance in checkout is the loan. Keep the ledger's
            # purpose, confirmation and rollback checks for every generated ID.
            with monkeypatch.context() as m:
                planned = [key]
                m.setattr(operation_ledger, "uuid4", lambda: planned.pop() if planned else uuid4())
                assert operate(stores, client, url, "checkout", version).status_code == 200
            assert stores.ledger.loans[str(key)]["borrower"] == me(client)

        for v, key in zip((1, 3), keys, strict=True):
            checkout(member, v, key)
            assert operate(stores, member, url, "return", v + 1).status_code == 200
            with stores.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE asset_registry.loans SET checked_out_at=:t,returned_at=:end WHERE id=:id"
                    ),
                    dict(t=base, end=end, id=key),
                )

        expected = [
            dict(
                total=2,
                page=i,
                page_size=1,
                items=[]
                if key is None
                else [
                    dict(
                        id=str(key),
                        borrower="SELF",
                        checked_out_at=stamp(base),
                        returned_at=stamp(end),
                        asset=dict(id=asset, asset_code="TEST", name=BODY["name"]),
                    )
                ],
            )
            for i, key in enumerate([*reversed(keys), None], 1)
        ]

        def visible():
            pages = []
            for i in (1, 2, 3):
                r = member.get(history, params={"page": i, "page_size": 1})
                assert r.status_code == 200 and r.json()["total"] == 2
                assert len(r.json()["items"]) == int(i < 3)
                pages.append(r.json())
            assert pages[0]["items"][0]["id"] != pages[1]["items"][0]["id"]
            invalid = member.get(history + "?page=0")
            assert invalid.status_code == 422
            error = invalid.json()
            assert error.pop("request_id") == invalid.headers["x-request-id"]
            return pages, error

        baseline = visible()
        assert baseline[0] == expected
        checkout(admin, 5, other)
        when = base + timedelta(seconds=delta)
        with stores.begin() as conn:
            conn.execute(
                text("UPDATE asset_registry.loans SET checked_out_at=:t WHERE id=:id"),
                dict(t=when, id=other),
            )
        all_rows = admin.get(history).json()["items"]
        order = sorted([(base, k) for k in keys] + [(when, other)], reverse=True)
        assert [(api_time(row["checked_out_at"]), UUID(row["id"])) for row in all_rows] == order
        account = admin.get("/api/v1/auth/me").json()["user"]
        (active,) = [
            row
            for row in all_rows
            if row["id"] == str(other)
            and row["asset"]["id"] == asset
            and row["borrower"]["id"] == account["id"]
            and row["returned_at"] is None
        ]
        assert active["borrower"]["display_name"] == account["display_name"]
        assert sum(row["returned_at"] is None for row in all_rows) == 1
        detail_response = member.get(url)
        assert detail_response.status_code == 200
        detail = detail_response.json()
        # Even a legitimate asset timestamp can equal the hidden loan timestamp.
        (stored,) = state(stores)[0]
        for field in ("created_at", "updated_at"):
            assert api_time(detail[field]) == getattr(stored, field)
        for field in (
            "name",
            "category",
            "asset_code",
            "manufacturer",
            "model",
            "serial_number",
            "notes",
        ):
            assert detail[field] == getattr(stored, field)
        assert detail["id"] == asset and detail["version"] == 6 and detail["status"] == "ON_LOAN"
        pages, error = visible()
        assert error == baseline[1]
        check_disclosure(detail, pages, expected, active, caplog.text)
        with pytest.raises(AssertionError):
            check_disclosure(
                detail | {"current_loan": {"is_mine": False, "checked_out_at": stamp(when)}},
                pages,
                expected,
                active,
                caplog.text,
            )
        with pytest.raises(AssertionError):
            check_disclosure(
                detail, [pages[0] | {"items": [active]}, *pages[1:]], expected, active, caplog.text
            )
        before = state(stores)
        assert member.post(url + "/return", json={"version": 6}).status_code == 403
        assert admin.post(url + "/return", json={"version": 4}).status_code == 409
        assert state(stores) == before
        assert visible() == baseline
        assert operate(stores, admin, url, "return", 6).status_code == 200
        assert visible() == baseline
        check_disclosure(detail, baseline, (expected, error), active, caplog.text)


def test_edit_across_real_transitions(stores):
    with browser() as (admin, _):
        summary = "/api/v1/dashboard"
        assert admin.get(summary).json()["total"] == 0
        url = create(admin)
        for version, status, op in [
            (1, "AVAILABLE", "checkout"),
            (3, "ON_LOAN", "return"),
            (5, "AVAILABLE", "start-maintenance"),
            (7, "MAINTENANCE", "retire"),
            (9, "RETIRED", None),
        ]:
            counts = admin.get(summary).json()
            assert counts["total"] == counts["by_status"][status] == 1
            before = state(stores)
            assert admin.patch(url, json={"version": version, "status": status}).status_code == 422
            assert state(stores) == before
            patch = {"version": version, "name": f"訂正{version}"}
            changed = admin.patch(url, json=patch)
            assert changed.status_code == 200 and changed.json()["status"] == status
            assert changed.json()["version"] == version + 1
            after = state(stores)
            assert before[1] == after[1] and len(after[2]) == len(before[2]) + 1
            assert admin.get(summary).json() == counts
            assert admin.patch(url, json=patch | {"version": version + 1}).status_code == 200
            assert state(stores) == after
            if op:
                assert operate(stores, admin, url, op, version + 1).status_code == 200
