from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from queue import Queue
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.api import assets as routes
from app.api.asset_models import MAX_VERSION
from app.main import create_app
from tests import auth_receipts
from tests.conftest import eventually
from tests.inspect_e2e import api_time
from tests.integration.test_auth import OLD, ORIGIN, AssetFixture, isolated_environment, login

PATH = "/api/v1/assets"
BODY = {
    "asset_code": " pc-01 ",
    "name": "端末!%_",
    "category": "Pc",
    "serial_number": "same",
    "notes": " private ",
}
OTHER = "second@example.com"


@pytest.fixture
def stores(compose, monkeypatch, tmp_path):
    assets = AssetFixture(OTHER)
    assets.install(monkeypatch)
    with isolated_environment(monkeypatch, tmp_path, assets) as (_, db):
        db.ledger = assets
        yield db


@contextmanager
def browser(second=False):
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        client.headers["Origin"] = ORIGIN
        r = (
            client.post("/api/v1/auth/login", json={"email": OTHER, "password": OLD})
            if second
            else login(client)
        )
        assert r.status_code == 200
        client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        for _ in range(2):
            assert client.get("/api/v1/auth/me").json() == r.json()
        setattr(client, "fixture_actor", r.json()["user"]["id"])
        yield client, r.json()["session_epoch"]


def records(db):
    with db.connect() as conn:
        return (
            conn.execute(
                text(
                    "SELECT * FROM asset_registry.audit_logs WHERE target_type='asset' ORDER BY id"
                )
            )
            .mappings()
            .all()
        )


def test_assets(stores):
    with browser() as (a, epoch):
        with stores.connect() as conn:
            sid = conn.scalar(text("SELECT id FROM asset_registry.sessions"))
            assert epoch == sha256(b"asset-registry/session-epoch/v1\0" + sid.bytes).hexdigest()
        assert a.get(PATH).json() == dict(items=[], page=1, page_size=20, total=0)
        assert a.post(PATH, json=BODY, headers={"Origin": "https://example.com"}).status_code == 403
        assert a.post(PATH, json=BODY, headers={"X-CSRF-Token": epoch}).status_code == 403
        assert a.get(PATH + "/" + str(uuid4())).status_code == 404
        assert (
            a.patch(PATH + "/" + str(uuid4()), json={"version": 1, "name": "test"}).status_code
            == 404
        )
        created = a.post(PATH, json=BODY)
        assert created.status_code == 201
        obj = created.json()
        url = created.headers["location"]
        assert url == PATH + "/" + obj["id"] and UUID(obj["id"]).version == 4
        assert obj["asset_code"] == "PC-01" and obj["version"] == 1 and obj["status"] == "AVAILABLE"
        assert obj["created_at"] == obj["updated_at"] and obj["created_at"].endswith("Z")
        assert created.headers["cache-control"] == "no-store"
        (audit,) = records(stores)
        assert audit["request_id"] == UUID(created.headers["x-request-id"]) and audit[
            "target_id"
        ] == UUID(obj["id"])
        assert audit["action"] == "asset.created" and audit["details"] == {
            "version": 1,
            "status": "AVAILABLE",
        }
        assert str(audit["actor_id"]) == a.get("/api/v1/auth/me").json()["user"]["id"]
        assert a.patch(url, json={"version": 1, "name": " " + obj["name"]}).json() == obj
        assert len(records(stores)) == 1
        changed = a.patch(url, json={"version": 1, "model": "x", "notes": None})
        assert changed.json()["notes"] is None and changed.json()["serial_number"] == "same"
        assert changed.json()["version"] == 2
        with stores.connect() as conn:
            assert api_time(changed.json()["updated_at"]) == conn.scalar(
                text("SELECT updated_at FROM asset_registry.assets WHERE id=:id"), {"id": obj["id"]}
            )
        assert (
            a.patch(url, json={"version": 1, "notes": None}).json()["code"]
            == "ASSET_VERSION_CONFLICT"
        )
        (edit,) = [
            row
            for row in records(stores)
            if row["request_id"] == UUID(changed.headers["x-request-id"])
            and row["target_id"] == UUID(obj["id"])
        ]
        assert edit["request_id"] == UUID(changed.headers["x-request-id"])
        assert edit["action"] == "asset.updated" and edit["details"] == {
            "changed_fields": ["model", "notes"],
            "previous_version": 1,
            "new_version": 2,
        }
        assert a.post(PATH, json=BODY | {"asset_code": "aa", "name": "Test"}).status_code == 201
        for q in ("!%_", "%", "_", "!", "pc-0", "端末"):
            page = a.get(PATH, params=dict(q=q, status="AVAILABLE", category="Pc")).json()
            assert page["total"] == 1 and page["items"][0]["id"] == obj["id"]
        assert a.get(PATH + "?category=pc").json()["total"] == 0
        assert a.get(PATH + "?page_size=1").json()["items"][0]["asset_code"] == "AA"
        assert a.get(PATH + "?page_size=1&page=2").json()["items"][0]["asset_code"] == "PC-01"
        assert a.get(PATH + "?page_size=100&page=2147483647").json() == dict(
            total=2, page=2147483647, page_size=100, items=[]
        )
        for status in ("ON_LOAN", "MAINTENANCE", "RETIRED"):
            if status == "ON_LOAN":
                assert operate(stores, a, url, "checkout", 2).status_code == 200
            limit = MAX_VERSION - int(status != "RETIRED")
            with stores.begin() as conn:
                conn.execute(
                    text("UPDATE asset_registry.assets SET status=:status,version=:v WHERE id=:id"),
                    dict(status=status, v=limit - 1, id=obj["id"]),
                )
            stores.ledger.rows[obj["id"]].update(status=status, version=limit - 1)
            assert (
                a.patch(url, json={"name": status, "version": limit - 1}).json()["version"] == limit
            )
            assert a.patch(url, json={"name": status, "version": limit}).json()["status"] == status
            assert (
                a.patch(url, json={"name": "change", "version": limit}).json()["code"]
                == "ASSET_VERSION_LIMIT"
            )
            if status == "ON_LOAN":
                assert operate(stores, a, url, "return", limit).status_code == 200
        assert a.post(PATH, json=BODY).json()["code"] == "ASSET_CODE_EXISTS"
        with stores.begin() as conn:
            conn.execute(
                auth_receipts.fixture_sql(
                    "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e"
                ),
                {"e": OTHER},
            )
        with browser(True) as (b, other_epoch):
            assert other_epoch != epoch
            assert b.get(PATH).json()["total"] == 2
            assert b.get(url).json() == a.get(url).json()
            assert b.post(PATH, json=BODY).status_code == 403
            for path in [url, PATH + "/" + str(uuid4())]:
                assert b.patch(path, json={"name": "no", "version": 1}).status_code == 403
        token = a.cookies.get("asset_session_local")
        assert a.post("/api/v1/auth/logout", json={}).status_code == 204
        for cookie in [None, token, epoch]:
            if cookie:
                a.cookies.set("asset_session_local", cookie)
            for r in (
                a.get(PATH),
                a.get(url),
                a.post(PATH, json=BODY),
                a.patch(url, json={"version": 1, "name": "n"}),
                a.get("/api/v1/auth/me"),
            ):
                assert r.status_code == 401 and epoch not in r.text
    with browser() as (_, new):
        assert new != epoch


@contextmanager
def asset_statement(client, operation):
    engine = client.app.state.auth.engine
    target: Queue[int] = Queue()
    finished = Event()

    def matches(statement):
        if operation == "create":
            return (
                statement.startswith("INSERT INTO asset_registry.assets ")
                and "ON CONFLICT ON CONSTRAINT assets_asset_code_unique" in statement
            )
        return (
            statement.startswith("SELECT ")
            and "FROM asset_registry.assets" in statement
            and statement.endswith("FOR UPDATE")
        )

    def capture(conn, cursor, statement, *_):
        if matches(statement):
            target.put(conn.connection.driver_connection.info.backend_pid)

    def complete(conn, cursor, statement, *_):
        if matches(statement):
            finished.set()

    event.listen(engine, "before_cursor_execute", capture)
    event.listen(engine, "after_cursor_execute", complete)
    try:
        yield target, finished
    finally:
        event.remove(engine, "before_cursor_execute", capture)
        event.remove(engine, "after_cursor_execute", complete)


def blocked_by(observer, waiting, blocking):
    return observer.scalar(
        text("SELECT :blocking = ANY(pg_blocking_pids(:waiting))"),
        {"blocking": blocking, "waiting": waiting},
    )


def test_concurrency(stores, monkeypatch):
    with (
        browser() as (a, _),
        browser(True) as (b, _),
        stores.connect() as observer,
        ThreadPoolExecutor(2) as pool,
    ):

        def observe(client):
            service = client.app.state.auth
            original_require = service.require
            checks = []

            def checked(conn, *args, **kwargs):
                row = original_require(conn, *args, **kwargs)
                checks.append(
                    (id(conn), row["session_id"], row["id"], row["auth_version"], row["role"])
                )
                return row

            monkeypatch.setattr(service, "require", checked)
            return checks

        winner, waiter = observe(a), observe(b)
        url = ""
        original = routes.audit_asset
        for operation in ["create", "edit"]:
            winner.clear()
            waiter.clear()
            reached, release = Event(), Event()

            def hold(*args):
                original(*args)
                assert len(winner) == (2 if operation == "create" else 3)
                reached.set()
                if not release.wait(8):
                    pytest.fail("Wait observation timed out")

            monkeypatch.setattr(routes, "audit_asset", hold)
            with (
                asset_statement(a, operation) as (leading, executed),
                asset_statement(b, operation) as (following, returned),
            ):
                if operation == "create":
                    first = pool.submit(a.post, PATH, json=BODY)
                else:
                    first = pool.submit(a.patch, url, json={"version": 1, "name": "first"})
                try:
                    if not reached.wait(5):
                        pytest.fail("First audit was not reached")
                    leader = leading.get(timeout=1)
                    assert executed.is_set()
                    if operation == "create":
                        during = b.get(PATH).json()
                        assert during["total"] == len(during["items"]) == 0
                        waiter.clear()
                        other = pool.submit(b.post, PATH, json=BODY | {"asset_code": "PC-01"})
                    else:
                        other = pool.submit(b.patch, url, json={"version": 1, "name": "other"})

                    follower = following.get(timeout=1.5)
                    assert leader != follower
                    eventually(lambda: blocked_by(observer, follower, leader) or None, 1.5)
                    # A real wait must not satisfy a different backend pair.
                    unrelated = observer.scalar(text("SELECT pg_backend_pid()"))
                    assert not blocked_by(observer, unrelated, leader)
                    assert not blocked_by(observer, follower, unrelated)
                    assert len(waiter) == 1 and not returned.is_set()
                finally:
                    release.set()
                result = first.result()
                conflict = other.result()
                assert returned.is_set()
            assert result.status_code == (201 if operation == "create" else 200)
            assert conflict.status_code == 409
            assert conflict.json()["code"] == (
                "ASSET_CODE_EXISTS" if operation == "create" else "ASSET_VERSION_CONFLICT"
            )
            assert len(winner) == (3 if operation == "create" else 4) and len(set(winner)) == 1
            assert len(waiter) == 2 and len(set(waiter)) == 1
            assert winner[0][2] != waiter[0][2]
            if operation == "create":
                url = result.headers["location"]
                after = b.get(PATH).json()
                assert after["total"] == len(after["items"]) == 1
        final = a.get(url).json()
        assert final["name"] == "first" and final["version"] == 2
        assert a.get(PATH).json()["total"] == 1
        assert sorted(r["action"] for r in records(stores)) == ["asset.created", "asset.updated"]


def test_final_recheck_and_audit_rollback(stores, monkeypatch):
    with browser() as (client, _):
        url = client.post(PATH, json=BODY).headers["location"]
        before = client.get(url).json()
        service = client.app.state.auth
        real = service.require
        for step, noop in [(2, False), (3, False), (4, False), (3, True)]:
            calls = []

            def changed(*args, **kwargs):
                row = real(*args, **kwargs)
                calls.append(row["session_id"])
                return dict(row, session_id=uuid4()) if len(calls) == step else row

            with monkeypatch.context() as patch:
                patch.setattr(service, "require", changed)
                assert (
                    client.patch(
                        url, json={"version": 1, "name": before["name"] if noop else "new"}
                    ).status_code
                    == 401
                )
            assert len(calls) == step and len(set(calls)) == 1
            assert client.get(url).json() == before and len(records(stores)) == 1

        def reject(conn, *args):
            conn.execute(text("SELECT 1 FROM asset_registry.audit_logs"))

        monkeypatch.setattr(routes, "audit_asset", reject)
        assert client.post(PATH, json=BODY | {"asset_code": "new"}).status_code == 503
        assert client.patch(url, json={"version": 1, "name": "new"}).status_code == 503
        assert client.get(url).json() == before and client.get(PATH).json()["total"] == 1
        assert len(records(stores)) == 1 and service.engine.pool.checkedout() == 0


def test_zero_row_update(stores):
    from sqlalchemy import Update, false

    with browser() as (client, _):
        url = client.post(PATH, json=BODY).headers["location"]
        before = client.get(url).json()
        audits = records(stores)
        engine = client.app.state.auth.engine
        observed = []

        def force_empty(conn, stmt, multi, params, options):
            if isinstance(stmt, Update) and stmt.table is routes.assets:
                observed.append("update")
                return stmt.where(false()), multi, params
            return stmt, multi, params

        def rollback(conn):
            observed.append("rollback")

        event.listen(engine, "before_execute", force_empty, retval=True)
        event.listen(engine, "rollback", rollback)
        try:
            response = client.patch(url, json={"version": before["version"], "name": "changed"})
        finally:
            event.remove(engine, "before_execute", force_empty)
            event.remove(engine, "rollback", rollback)
        assert observed == ["update", "rollback"]
        assert response.status_code == 409 and response.json()["code"] == "ASSET_VERSION_CONFLICT"
        assert client.get(url).json() == before and records(stores) == audits


DASHBOARD = "/api/v1/dashboard"


def test_dashboard_snapshot(stores, caplog):
    import json
    import logging

    counts = dict(AVAILABLE=0, ON_LOAN=0, MAINTENANCE=0, RETIRED=0)

    def check(client):
        statements = []
        engine = client.app.state.auth.engine

        def record(conn, cursor, sql, *_):
            if "asset_registry.assets" in sql:
                statements.append(sql.lower())

        event.listen(engine, "before_cursor_execute", record)
        try:
            response = client.get(DASHBOARD)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert UUID(response.headers["x-request-id"])
        assert len(statements) == 1
        assert statements[0].count("count(") == 5 and statements[0].count("filter (where") == 4
        total = sum(counts.values())
        assert response.json() == dict(total=total, by_status=counts)
        assert client.get(PATH).json()["total"] == total
        for status, expected in counts.items():
            assert client.get(PATH, params={"status": status}).json()["total"] == expected
        return response.headers["x-request-id"]

    with browser() as (admin, epoch):
        check(admin)
        for i, status in enumerate([*counts, "RETIRED"]):
            result = admin.post(PATH, json=BODY | {"asset_code": f"TEST-{i}"})
            assert result.status_code == 201
            asset = result.json()
            if status == "ON_LOAN":
                assert (
                    operate(stores, admin, result.headers["location"], "checkout", 1).status_code
                    == 200
                )
            elif status != "AVAILABLE":
                with stores.begin() as conn:
                    conn.execute(
                        text("UPDATE asset_registry.assets SET status=:status WHERE id=:id"),
                        {"status": status, "id": asset["id"]},
                    )
            stores.ledger.rows[asset["id"]]["status"] = status
            counts[status] += 1
            check(admin)
        with caplog.at_level(logging.INFO, logger="uvicorn.error"):
            request_id = check(admin)
        logs = [
            json.loads(r.getMessage())
            for r in caplog.records
            if r.name == "uvicorn.error" and request_id in r.getMessage()
        ]
        assert len(logs) == 1 and logs[0]["route"] == DASHBOARD and logs[0]["status"] == 200
        assert set(logs[0]) == {"event", "request_id", "method", "route", "status", "elapsed_ms"}
        assert epoch not in str(logs) and "TEST-" not in str(logs)
        assert (
            admin.patch(PATH + "/" + asset["id"], json={"version": 1, "name": "訂正"}).status_code
            == 200
        )
        check(admin)
        with stores.begin() as conn:
            conn.execute(
                auth_receipts.fixture_sql(
                    "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e"
                ),
                {"e": OTHER},
            )
        with browser(True) as (member, _):
            check(member)
        assert sorted(r["action"] for r in records(stores)) == [
            "asset.checked_out",
            *(["asset.created"] * 5),
            "asset.updated",
        ]


def test_dashboard_rejects_missing_and_revoked_sessions(stores):
    with browser() as (client, epoch):
        cookie = client.cookies.get("asset_session_local")
        assert client.post("/api/v1/auth/logout", json={}).status_code == 204
        for token in [None, cookie]:
            if token:
                client.cookies.set("asset_session_local", token)
            r = client.get(DASHBOARD)
            assert r.status_code == 401 and "by_status" not in r.json()
            assert r.json()["request_id"] == r.headers["x-request-id"]
            assert r.headers["cache-control"] == "no-store" and epoch not in r.text


def operate(db, client, url, op, version, **extra):
    actor = client.get("/api/v1/auth/me").json()["user"]["id"]
    result = client.post(url + "/" + op, json={"version": version, **extra})
    if result.status_code == 200:
        remember(db, client, url, op, actor, result, extra.get("borrower_id", actor))
    return result


def remember(db, client, url, op, actor, result, borrower):
    asset = url.rsplit("/", 1)[1]
    request = result.headers["x-request-id"]
    ledger = db.ledger.loans
    if op == "checkout":
        history = client.get("/api/v1/loans?page_size=100").json()["items"]
        (key,) = [
            h["id"] for h in history if h["asset"]["id"] == asset and h["returned_at"] is None
        ]
        assert key in db.ledger.issued["loan"] and key not in ledger
        ledger[key] = dict(
            asset=asset,
            borrower=borrower,
            actor=actor,
            returned=None,
            checkout_request=request,
            return_request=None,
        )
    elif op == "return":
        (entry,) = [r for r in ledger.values() if r["asset"] == asset and r["returned"] is None]
        entry.update(returned=actor, return_request=request)
