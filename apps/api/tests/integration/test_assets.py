from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import assets as routes
from app.api.asset_models import MAX_VERSION
from app.main import create_app
from tests.conftest import eventually
from tests.integration.test_auth import OLD, ORIGIN, lock_stores, login
from tests.integration.test_auth import auth_environment as auth_environment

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
def stores(auth_environment, monkeypatch):
    _, db = auth_environment
    generated: set[UUID] = set()

    def tracked():
        key = uuid4()
        generated.add(key)
        return key

    monkeypatch.setattr(routes, "uuid4", tracked)
    second = uuid4()
    with db.begin() as conn:
        tables = lock_stores(conn)
        conn.execute(
            text("""INSERT INTO asset_registry.users
          (id,email,display_name,role,password_hash,is_active,created_at,updated_at)
          SELECT :id,:email,'二人目','ADMIN',password_hash,true,now(),now() FROM asset_registry.users"""),
            {"id": second, "email": OTHER},
        )
    try:
        yield db
    finally:
        with db.begin() as conn:
            ids = (
                set(conn.scalars(text("SELECT id FROM asset_registry.assets")))
                if lock_stores(conn) == tables
                else None
            )
            logs = conn.execute(
                text("SELECT id,target_id FROM asset_registry.audit_logs WHERE target_type='asset'")
            ).all()
            if (
                ids is None
                or not ids <= generated
                or {target for _, target in logs} != ids
                or any(key not in generated for key, _ in logs)
                or not conn.scalar(
                    text("SELECT 1 FROM asset_registry.users WHERE id=:id AND email=:email"),
                    {"id": second, "email": OTHER},
                )
            ):
                raise RuntimeError("Asset fixture ownership lost")
            conn.execute(text("DELETE FROM asset_registry.assets"))
            conn.execute(
                text(
                    "DELETE FROM asset_registry.audit_logs WHERE target_type='asset' OR actor_id=:id"
                ),
                {"id": second},
            )
            conn.execute(
                text("DELETE FROM asset_registry.sessions WHERE user_id=:id"), {"id": second}
            )
            conn.execute(text("DELETE FROM asset_registry.users WHERE id=:id"), {"id": second})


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
                assert release.wait(8)

            monkeypatch.setattr(routes, "audit_asset", hold)
            if operation == "create":
                first = pool.submit(a.post, PATH, json=BODY)
            else:
                first = pool.submit(a.patch, url, json={"version": 1, "name": "first"})
            try:
                assert reached.wait(5)
                if operation == "create":
                    during = b.get(PATH).json()
                    assert during["total"] == len(during["items"]) == 0
                    waiter.clear()
                    other = pool.submit(b.post, PATH, json=BODY | {"asset_code": "PC-01"})
                else:
                    other = pool.submit(b.patch, url, json={"version": 1, "name": "other"})

                def blocked():
                    observer.rollback()
                    return observer.scalar(
                        text("""SELECT 1 FROM pg_stat_activity WHERE datname=current_database()
                    AND usename='asset_app' AND cardinality(pg_blocking_pids(pid))>0""")
                    )

                eventually(blocked, 1.7)
                assert len(waiter) == 1
            finally:
                release.set()
            result = first.result()
            assert result.status_code == (201 if operation == "create" else 200)
            assert other.result().status_code == 409
            assert len(winner) == 3 and len(set(winner)) == 1
            assert len(waiter) == 2 and len(set(waiter)) == 1
            assert winner[0][2] != waiter[0][2]
            if operation == "create":
                url = result.headers["location"]
                after = b.get(PATH).json()
                assert after["total"] == len(after["items"]) == 1
        assert a.get(url).json()["name"] == "first"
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
