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
from tests.conftest import eventually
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
    monkeypatch.setattr(routes, "uuid4", assets.issue)
    with isolated_environment(monkeypatch, tmp_path, assets) as (_, db):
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
        yield client, r.json()["session_epoch"]


def records(db):
    with db.connect() as conn:
        return (
            conn.execute(
                text(
                    "SELECT * FROM asset_registry.audit_logs WHERE target_type='asset' ORDER BY occurred_at"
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
        assert changed.json()["version"] == 2 and changed.json()["updated_at"] != obj["updated_at"]
        assert (
            a.patch(url, json={"version": 1, "notes": None}).json()["code"]
            == "ASSET_VERSION_CONFLICT"
        )
        edit = records(stores)[1]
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
            with stores.begin() as conn:
                conn.execute(
                    text("UPDATE asset_registry.assets SET status=:status,version=:v WHERE id=:id"),
                    dict(status=status, v=MAX_VERSION - 1, id=obj["id"]),
                )
            assert (
                a.patch(url, json={"name": status, "version": MAX_VERSION - 1}).json()["version"]
                == MAX_VERSION
            )
            assert (
                a.patch(url, json={"name": status, "version": MAX_VERSION}).json()["status"]
                == status
            )
            assert (
                a.patch(url, json={"name": "change", "version": MAX_VERSION}).json()["code"]
                == "ASSET_VERSION_LIMIT"
            )
        assert a.post(PATH, json=BODY).json()["code"] == "ASSET_CODE_EXISTS"
        with stores.begin() as conn:
            conn.execute(
                text("UPDATE asset_registry.users SET role='MEMBER' WHERE email=:e"), {"e": OTHER}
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
                assert len(winner) == 2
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
            assert len(winner) == 3 and len(set(winner)) == 1
            assert len(waiter) == 2 and len(set(waiter)) == 1
            assert winner[0][2] != waiter[0][2]
            if operation == "create":
                url = result.headers["location"]
                after = b.get(PATH).json()
                assert after["total"] == len(after["items"]) == 1
        final = a.get(url).json()
        assert final["name"] == "first" and final["version"] == 2
        assert a.get(PATH).json()["total"] == 1
        assert [r["action"] for r in records(stores)] == ["asset.created", "asset.updated"]


def test_final_recheck_and_audit_rollback(stores, monkeypatch):
    with browser() as (client, _):
        url = client.post(PATH, json=BODY).headers["location"]
        before = client.get(url).json()
        service = client.app.state.auth
        real = service.require
        for step, noop in [(2, False), (3, False), (3, True)]:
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
