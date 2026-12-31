import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from queue import Queue
from threading import Barrier, Event
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from app.api.common import Input, authorized_read, authorized_write
from app.auth.authorization import Permission, authorize, history_owner, lock_users
from app.auth.security import HASH, AuthSettings
from app.auth.service import AuthService, Denied, audit, invalidate_sessions
from app.cli.bootstrap_admin import create_admin
from app.main import create_app
from app.persistence.database import DatabaseSettings, create_database_engine
from tests import auth_receipts, loan_guard
from tests.integration.operation_ledger import AssetFixture as AssetFixture

ORIGIN = "http://127.0.0.1:5173"
EMAIL = "integration@example.com"
OLD = "integration-only password"
NEW = "integration-only replacement"


def lock_stores(conn):
    loan_guard.lock_stores(conn)
    return loan_guard.identity(conn)


def bootstrap_marker(conn, marker):
    return conn.execute(
        text("SELECT target_id,action,target_type FROM asset_registry.audit_logs WHERE id=:marker"),
        {"marker": marker},
    ).one_or_none()


def verify_stores(conn, owner, marker, baseline, assets: AssetFixture | None):
    users = {owner: EMAIL}
    if assets is not None:
        users[assets.second] = assets.email
    actual = dict(conn.execute(text("SELECT id,email FROM asset_registry.users")).tuples().all())
    global_keys = conn.scalars(
        text("SELECT subject_key FROM asset_registry.login_limits WHERE scope='global'")
    ).all()
    # Sessions reference the verified users. Anonymous events and non-global
    # limits belong to this run only under the exclusive empty-DB precondition.
    if (
        actual != users
        or global_keys != [loan_guard.GLOBAL_KEY]
        or baseline["subject_key"] != loan_guard.GLOBAL_KEY
        or bootstrap_marker(conn, marker) != (owner, "auth.bootstrap_admin", "user")
        or conn.scalar(
            text(
                "SELECT EXISTS(SELECT FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin' AND id<>:marker)"
            ),
            {"marker": marker},
        )
    ):
        raise RuntimeError("Authentication fixture ownership lost")
    ids = dict(
        conn.execute(text("SELECT id::text,asset_code FROM asset_registry.assets")).tuples().all()
    )
    loan_guard.verify_operations(
        conn,
        assets.operations if assets else [],
        ids,
        set(map(str, users)),
        assets.loans if assets else {},
        assets.issued if assets else None,
    )
    if assets is not None:
        assets.verify_assets(conn)


@contextmanager
def owned_auth_data(migrator, password_hash, assets: AssetFixture | None = None):
    # One disposable Compose run owns the initially empty stores exclusively.
    with migrator.begin() as conn:
        stores = lock_stores(conn)
        loan_guard.verify_global_limit(conn)
        if conn.scalar(
            text("""SELECT EXISTS(SELECT FROM asset_registry.loans) OR EXISTS(SELECT FROM asset_registry.assets) OR EXISTS(SELECT FROM asset_registry.users)
            OR EXISTS(SELECT FROM asset_registry.sessions)
            OR EXISTS(SELECT FROM asset_registry.audit_logs)
            OR EXISTS(SELECT FROM asset_registry.login_limits WHERE scope <> 'global' OR attempts<>0)
        """)
        ):
            raise RuntimeError("Authentication stores already in use")
        baseline = dict(
            conn.execute(text("SELECT * FROM asset_registry.login_limits WHERE scope='global'"))
            .mappings()
            .one()
        )
        # Keep the bootstrap insert and audit inside this setup transaction.
        bootstrap = MagicMock()
        bootstrap.begin.return_value = nullcontext(conn)
        plan: dict = {"writes": []}
        baseline["identity_plan"] = plan
        with auth_receipts.recording(plan["writes"]):
            owner, issued, marker = auth_receipts.initialize(
                conn, bootstrap, EMAIL, "テスト管理者", password_hash, plan
            )
            tokens = {str(owner): str(issued)}
            plan["initial"] = tokens
            baseline["fixture_tokens"] = tokens
            if assets is not None:
                tokens[str(assets.second)] = str(assets.issue("edit_token"))
                conn.execute(
                    auth_receipts.fixture_sql("""INSERT INTO asset_registry.users
                    (edit_token,id,email,display_name,role,password_hash,is_active,created_at,updated_at)
                    VALUES(:edit,:id,:email,'二人目','ADMIN',:password,true,now(),now())"""),
                    {
                        "id": assets.second,
                        "email": assets.email,
                        "password": password_hash,
                        "edit": tokens[str(assets.second)],
                    },
                )
    # Only a committed initialization reaches this cleanup scope.
    try:
        with auth_receipts.recording(plan["writes"]):
            yield owner
    finally:
        if assets is not None:
            assets.probe.close()
        with migrator.begin() as conn:
            recover_auth(conn, stores, owner, marker, baseline, assets)


def recover_auth(conn, stores, owner, marker, baseline, assets):
    if assets is not None:
        assets.probe.require_idle()
    if lock_stores(conn) != stores:
        raise RuntimeError("Authentication fixture ownership lost")
    verify_stores(conn, owner, marker, baseline, assets)
    plan = baseline["identity_plan"]
    if plan["initial"] != baseline["fixture_tokens"]:
        raise RuntimeError("Authentication fixture ownership lost")
    loan_guard.check_unmanaged(conn, auth_receipts.verify(conn, plan))
    conn.execute(text("DELETE FROM asset_registry.loans"))
    conn.execute(text("DELETE FROM asset_registry.assets"))
    conn.execute(text("DELETE FROM asset_registry.audit_logs"))
    user_ids = [owner] if assets is None else [owner, assets.second]
    conn.execute(
        text("DELETE FROM asset_registry.sessions WHERE user_id=ANY(:ids)"),
        {"ids": user_ids},
    )
    conn.execute(text("DELETE FROM asset_registry.users WHERE id=ANY(:ids)"), {"ids": user_ids})
    conn.execute(text("DELETE FROM asset_registry.login_limits WHERE scope <> 'global'"))
    restored = conn.execute(
        text("""UPDATE asset_registry.login_limits SET attempts=:attempts,
        window_start=:window_start, expires_at=:expires_at
        WHERE scope='global' AND subject_key=:subject_key"""),
        dict(baseline),
    )
    if restored.rowcount != 1:
        raise RuntimeError("Global limit ownership lost")


@pytest.fixture
def auth_environment(compose, monkeypatch, tmp_path):
    with isolated_environment(monkeypatch, tmp_path) as environment:
        yield environment


@contextmanager
def isolated_environment(monkeypatch, tmp_path, assets: AssetFixture | None = None):
    for key, val in {
        "AUTH_MODE": "local",
        "AUTH_ORIGIN": ORIGIN,
        "DB_HOST": "127.0.0.1",
        "DB_PORT": os.environ["TEST_DB_PORT"],
        "DB_NAME": "asset_registry_test",
        "DB_USER": "asset_app",
        "DB_PASSWORD_FILE": os.environ["TEST_DB_APP_FILE"],
    }.items():
        monkeypatch.setenv(key, val)
    for purpose, content in [("LIMIT", b"L"), ("CSRF", b"C"), ("AUDIT", b"A")]:
        key_file = tmp_path / purpose
        key_file.write_bytes(sha256(content).digest())
        monkeypatch.setenv(f"AUTH_{purpose}_KEY_FILE", str(key_file))
    settings = DatabaseSettings.from_environment()
    if settings is None:
        pytest.fail("isolated database settings required")
    app_engine = create_database_engine(settings)
    migrator = create_database_engine(
        settings.model_copy(
            update={
                "user": "asset_migrator",
                "password_file": Path(os.environ["TEST_DB_MIGRATION_FILE"]),
            }
        )
    )
    try:
        with owned_auth_data(migrator, HASH.hash(OLD), assets):
            yield app_engine, migrator
    finally:
        app_engine.dispose()
        migrator.dispose()


def login(client, password=OLD):
    return client.post(
        "/api/v1/auth/login",
        json={"email": EMAIL, "password": password},
        headers={"Origin": ORIGIN},
    )


def test_two_sessions_change_password_and_logout(auth_environment):
    app = create_app()
    with (
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as first,
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10001)) as second,
    ):
        first_login = login(first)
        assert first_login.status_code == 200
        assert first_login.json()["user"]["role"] == "ADMIN"
        assert "HttpOnly" in first_login.headers["set-cookie"]
        second_login = login(second)
        assert second_login.status_code == 200
        assert first_login.json()["session_epoch"] != second_login.json()["session_epoch"]
        assert login(first).status_code == 409
        first_csrf = first.get("/api/v1/auth/csrf").json()["csrf_token"]
        second_csrf = second.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert first_csrf != second_csrf
        assert "csrf_token" not in first_login.json()
        assert (
            first.post(
                "/api/v1/auth/logout",
                json={},
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": second_csrf,
                },
            ).status_code
            == 403
        )
        assert (
            first.post(
                "/api/v1/auth/change-password",
                json={
                    "current_password": OLD,
                    "new_password": NEW,
                },
                headers={"Origin": ORIGIN, "X-CSRF-Token": first_csrf},
            ).status_code
            == 204
        )
        assert first.get("/api/v1/auth/me").status_code == 401
        assert second.get("/api/v1/auth/me").status_code == 401
        assert login(second).status_code == 401
        assert login(second, NEW).status_code == 200
        csrf = second.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert (
            second.post(
                "/api/v1/auth/logout",
                json={},
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": csrf,
                },
            ).status_code
            == 204
        )
        assert second.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("current", "new", "code"),
    [
        (NEW, NEW + " different", "CURRENT_PASSWORD_INVALID"),
        (OLD, OLD, "PASSWORD_UNCHANGED"),
    ],
    ids=["incorrect-current", "unchanged"],
)
def test_rejected_password_change_preserves_account(auth_environment, current, new, code):
    _, db = auth_environment
    app = create_app()
    with (
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as first,
        TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10001)) as other,
    ):
        identity = login(first).json()["user"]
        assert login(other).json()["user"] == identity
        owner = UUID(identity["id"])

        def credentials():
            with db.connect() as conn:
                return conn.execute(
                    text(
                        "SELECT password_hash, auth_version FROM asset_registry.users WHERE id=:id"
                    ),
                    {"id": owner},
                ).one()

        before = credentials()
        result = first.post(
            "/api/v1/auth/change-password",
            headers=headers_for(first),
            json={"current_password": current, "new_password": new},
        )
        assert result.status_code == 422 and result.json()["code"] == code
        assert "set-cookie" not in result.headers
        if credentials() != before:
            pytest.fail("Rejected change modified credentials", pytrace=False)
        for client in (first, other):
            assert client.get("/api/v1/auth/me").json()["user"] == identity
        with db.connect() as conn:
            events = conn.execute(
                text("""SELECT action, actor_id, target_id, request_id FROM asset_registry.audit_logs
                        WHERE action IN ('auth.password_changed', 'auth.password_change_failed')""")
            ).all()
            assert events == [
                ("auth.password_change_failed", owner, owner, UUID(result.headers["x-request-id"]))
            ]


def test_logout_revokes_only_current_session(auth_environment):
    app = create_app()
    with (
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as first,
        TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10001)) as other,
    ):
        identity = login(first).json()["user"]
        assert login(other).json()["user"] == identity
        name = app.state.auth.config.cookie
        original = first.cookies[name]
        cookie = {"Cookie": f"{name}={original}"}
        assert first.get("/api/v1/auth/me", headers=cookie).json()["user"] == identity
        response = first.post("/api/v1/auth/logout", json={}, headers=headers_for(first))
        assert response.status_code == 204
        assert name not in first.cookies
        # Cookie removal alone must not satisfy the server-side revocation check.
        previous = first.get("/api/v1/auth/me", headers=cookie)
        assert previous.status_code == 401 and previous.json()["code"] == "UNAUTHENTICATED"
        assert other.get("/api/v1/auth/me").json()["user"] == identity


def test_absolute_session_expiry(auth_environment):
    _, db = auth_environment

    def times():
        with db.connect() as conn:
            return conn.execute(
                text("SELECT created_at, expires_at FROM asset_registry.sessions")
            ).one()

    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        issued = login(client)
        assert issued.status_code == 200
        created, expires = times()
        assert expires - created == timedelta(hours=12)
        assert datetime.fromisoformat(issued.json()["expires_at"]) == expires
        assert client.get("/api/v1/auth/csrf").status_code == 200
        assert client.get("/api/v1/auth/me").json() == issued.json()
        assert times() == (created, expires)


def test_authentication_and_csrf_required_for_password_change(auth_environment):
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        path = "/api/v1/auth/change-password"
        body = {"current_password": OLD, "new_password": NEW}
        origin = {"Origin": ORIGIN}
        for result in (
            client.get("/api/v1/auth/csrf", headers=origin),
            client.post("/api/v1/auth/logout", headers=origin, json={}),
            client.post(path, headers=origin, json=body),
        ):
            assert result.status_code == 401 and result.json()["code"] == "UNAUTHENTICATED"
        assert login(client).status_code == 200
        denied = client.post(path, headers=origin, json=body)
        assert denied.status_code == 403 and denied.json()["code"] == "CSRF_INVALID"
        assert client.post(path, headers=headers_for(client), json=body).status_code == 204


def test_validation_and_blind_credentials(auth_environment):
    app = create_app()
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        url = "/api/v1/auth/login"
        assert client.post(url, content="not json").status_code == 415
        invalid = client.post(
            url, json={"unknown-field-private": "private-value"}, headers={"Origin": ORIGIN}
        )
        assert invalid.status_code == 422
        assert "private" not in invalid.text
        assert client.post(url, json={"email": "a" * 9000, "password": OLD}).status_code == 422
        assert (
            client.post(
                url,
                json={"email": EMAIL, "password": OLD},
                headers={"Origin": ORIGIN, "Referer": "https://other.example/"},
            ).status_code
            == 403
        )
        unknown = client.post(
            url, json={"email": "unknown@example.com", "password": OLD}, headers={"Origin": ORIGIN}
        )
        wrong = login(client, "incorrect password")
        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json()["code"] == wrong.json()["code"] == "INVALID_CREDENTIALS"
        assert unknown.headers["cache-control"] == "no-store"
        assert "set-cookie" not in wrong.headers


def test_atomic_reservation_and_audit_privileges(auth_environment):
    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    gate = Barrier(20, timeout=10)

    def attempt():
        gate.wait()
        try:
            service._reserve("login", b"same@example.com", b"192.0.2.12", uuid4())
            return True
        except Denied as error:
            assert error.status == 429 and error.retry and error.retry > 0
            return False

    with ThreadPoolExecutor(max_workers=20) as pool:
        assert sum(pool.map(lambda _: attempt(), range(20))) == 10
    assert not create_admin(migrator, "other@example.com", "Other", "placeholder")
    with engine.begin() as conn:
        audit(conn, "login_failed", uuid4())
    for statement in (
        "SELECT * FROM asset_registry.audit_logs",
        "UPDATE asset_registry.audit_logs SET target_id=NULL",
        "DELETE FROM asset_registry.audit_logs",
        "TRUNCATE asset_registry.audit_logs",
    ):
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text(statement))


def test_parallel_capacity_and_expiry(auth_environment):
    from app.auth.security import keyed

    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    peer = b"192.0.2.13"
    with migrator.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO asset_registry.login_limits
            SELECT 'change_account', sha256(n::text::bytea), now(), 1,
                   now() + interval '10 minutes' FROM generate_series(1,19998) AS n
        """)
        )
        conn.execute(
            text("""
            INSERT INTO asset_registry.login_limits
            VALUES ('login_source', :key, now(), 1, now() + interval '5 minutes')
        """),
            {"key": keyed(config.limit_key, "login_source", peer)},
        )
    gate = Barrier(2, timeout=5)

    def reserve(value):
        gate.wait()
        try:
            service._reserve("login", value, peer, uuid4())
            return True
        except Denied as error:
            assert (error.status, error.retry) == (429, 1)
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(reserve, [b"first", b"second"])) == 1
    with migrator.begin() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM asset_registry.login_limits WHERE scope <> 'global'")
            )
            == 20000
        )
        conn.execute(
            text("""
            UPDATE asset_registry.login_limits
            SET window_start=now() - interval '2 minutes', expires_at=now() WHERE scope='change_account'
        """)
        )
    service._reserve("login", b"after-expiry", peer, uuid4())
    with migrator.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM asset_registry.login_limits WHERE scope <> 'global'")
            )
            < 20000
        )


def test_old_login_snapshot_cannot_issue_session_after_password_change(
    auth_environment, monkeypatch
):
    from threading import Event

    engine, _ = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    _, _, token = service.login(EMAIL, OLD, b"192.0.2.4", uuid4(), None)
    with engine.connect() as conn:
        row = service.require(conn, token)
        csrf = config.csrf(row["session_id"].bytes)
    verified, release = Event(), Event()
    verify = service._verify

    def blocked_verify(password, encoded):
        out = verify(password, encoded)
        verified.set()
        assert release.wait(5)
        return out

    # Only the delayed login uses this service; password change has its own connection pool use.
    monkeypatch.setattr(service, "_verify", blocked_verify)
    with ThreadPoolExecutor(1) as pool:
        delayed = pool.submit(service.login, EMAIL, OLD, b"192.0.2.5", uuid4(), None)
        try:
            assert verified.wait(5)
            AuthService(engine, config).change_password(
                token,
                csrf,
                OLD,
                NEW,
                b"192.0.2.4",
                uuid4(),
            )
        finally:
            release.set()
        with pytest.raises(Denied) as caught:
            delayed.result(timeout=5)
        assert (caught.value.status, caught.value.code) == (401, "INVALID_CREDENTIALS")
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM asset_registry.sessions WHERE revoked_at IS NULL")
            )
            == 0
        )


def test_pruning_preserves_current_session(auth_environment, monkeypatch):
    from app.cli import prune_auth

    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    _, _, active = service.login(EMAIL, OLD, b"192.0.2.14", uuid4(), None)
    _, _, expired = service.login(EMAIL, OLD, b"192.0.2.14", uuid4(), None)
    from app.auth.security import digest

    with migrator.begin() as conn:
        conn.execute(
            auth_receipts.fixture_sql("""
            UPDATE asset_registry.sessions SET created_at=now()-interval '2 days',
               expires_at=now()-interval '25 hours' WHERE token_digest=:token
        """),
            {"token": digest(expired)},
        )
    settings = DatabaseSettings.from_environment()
    if settings is None:
        pytest.fail("isolated database settings required")
    monkeypatch.setattr(
        DatabaseSettings,
        "from_environment",
        lambda: settings.model_copy(
            update={
                "user": "asset_migrator",
                "password_file": Path(os.environ["TEST_DB_MIGRATION_FILE"]),
            }
        ),
    )
    assert prune_auth.main() == 0
    with engine.connect() as conn:
        assert service.require(conn, active)
        assert conn.scalar(text("SELECT count(*) FROM asset_registry.sessions")) == 1


def test_simultaneous_password_changes_commit_once(auth_environment, monkeypatch):
    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    _, _, token = service.login(EMAIL, OLD, b"192.0.2.15", uuid4(), None)
    with engine.connect() as conn:
        csrf = config.csrf(service.require(conn, token)["session_id"].bytes)
    both_verified = Barrier(2, timeout=8)
    verify = service._verify

    def synchronized_verify(password, encoded):
        valid = verify(password, encoded)
        both_verified.wait()
        return valid

    monkeypatch.setattr(service, "_verify", synchronized_verify)

    def change(password):
        try:
            service.change_password(token, csrf, OLD, password, b"192.0.2.15", uuid4())
            return 204
        except Denied as error:
            return error.status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(change, [NEW, NEW + " other"])) == [204, 401]
    with migrator.connect() as conn:
        assert conn.scalar(text("SELECT auth_version FROM asset_registry.users")) == 2
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM asset_registry.audit_logs WHERE action='auth.password_changed'"
                )
            )
            == 1
        )


def test_disabled_and_expired_session_behavior(auth_environment):
    _, migrator = auth_environment
    app = create_app()
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        assert login(client).status_code == 200
        with migrator.begin() as conn:
            conn.execute(
                auth_receipts.fixture_sql(
                    "UPDATE asset_registry.users SET is_active=false, auth_version=auth_version+1"
                )
            )
        assert client.get("/api/v1/auth/me").status_code == 401
        denied = login(client)
        assert denied.status_code == 401 and denied.json()["code"] == "INVALID_CREDENTIALS"
        with migrator.begin() as conn:
            conn.execute(
                auth_receipts.fixture_sql("UPDATE asset_registry.users SET is_active=true")
            )
            conn.execute(
                auth_receipts.fixture_sql("""
                UPDATE asset_registry.sessions
                SET created_at=now()-interval '2 hours', expires_at=now()-interval '1 hour'
            """)
            )
        assert login(client).status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1:bad",
        "http://127.0.0.1:",
        ORIGIN + "?",
        ORIGIN + "#",
        ORIGIN + "/",
        "http://name@127.0.0.1:5173",
        "ftp://127.0.0.1:5173",
        "null",
    ],
)
def test_all_auth_writes_reject_bad_origin(auth_environment, bad):
    with TestClient(create_app(), base_url=ORIGIN) as client:
        for route, body in [
            ("login", {"email": EMAIL, "password": OLD}),
            ("logout", {}),
            ("change-password", {"current_password": OLD, "new_password": NEW}),
        ]:
            result = client.post(f"/api/v1/auth/{route}", json=body, headers={"Origin": bad})
            assert result.status_code == 403
            assert result.json()["code"] == "ORIGIN_REJECTED"


@pytest.mark.parametrize("blocked", [(2,), (0, 2), (0, 1, 2)])
def test_retry_after_tracks_latest_active_window(auth_environment, blocked):
    from app.auth.security import keyed
    from app.auth.service import GLOBAL_KEY

    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    peer, account = b"192.0.2.17", b"test@example.com"
    axes = [
        ("global", GLOBAL_KEY, 300, 10),
        ("login_source", keyed(config.limit_key, "login_source", peer), 100, 40),
        ("login_account", keyed(config.limit_key, "login_account", account), 10, 90),
    ]

    def set_windows(omit=None):
        with migrator.begin() as conn:
            for n, (scope, key, cap, window) in enumerate(axes):
                conn.execute(
                    text("""
                    INSERT INTO asset_registry.login_limits VALUES
                    (:scope, :key, now()-interval '1 second', :attempts,
                     now()+ make_interval(secs => :seconds))
                    ON CONFLICT (scope,subject_key) DO UPDATE SET attempts=excluded.attempts,
                      expires_at=excluded.expires_at, window_start=excluded.window_start
                """),
                    {
                        "scope": scope,
                        "key": key,
                        "attempts": cap if n in blocked else 0,
                        "seconds": 0 if n == omit else window,
                    },
                )

    set_windows()
    with pytest.raises(Denied) as err:
        service._reserve("login", account, peer, uuid4())
    assert err.value.status == 429 and err.value.retry in {89, 90}
    if len(blocked) == 3:
        set_windows(omit=2)
        with pytest.raises(Denied) as err:
            service._reserve("login", account, peer, uuid4())
        assert err.value.retry in {39, 40}


def test_container_auth_errors_have_safe_correlated_logs(compose, api, auth_environment):
    import json

    prefix = "/api/v1/auth"
    headers = {"Origin": ORIGIN}
    responses = [
        api.get(prefix + "/me"),
        api.post(
            prefix + "/login", json={"email": EMAIL, "password": OLD}, headers={"Origin": "null"}
        ),
        api.post(
            prefix + "/login",
            content=b'{"bad":"\xff"}',
            headers={**headers, "Content-Type": "application/json"},
        ),
        api.post(
            prefix + "/login",
            content=b'{"email":',
            headers={**headers, "Content-Type": "application/json"},
        ),
        login(api),
    ]
    raw_headers = {**headers, "Content-Type": "application/json"}
    valid_body = json.dumps({"email": EMAIL, "password": OLD}).encode()
    boundary = valid_body.ljust(8192)
    accepted_boundary = api.post(prefix + "/login", content=boundary, headers=raw_headers)
    auth_receipts.in_container()
    assert accepted_boundary.status_code == 409
    responses.append(accepted_boundary)
    invalid = [
        (b'{"n":' + b"7" * 5000 + b"}", raw_headers, 422),
        (b"[" * 1200 + b"0" + b"]" * 1200, raw_headers, 422),
        (boundary + b" ", raw_headers, 422),
        (b"{}", {**headers, "Content-Type": "text/plain"}, 415),
    ]
    assert [r.status_code for r in responses] == [401, 403, 422, 422, 200, 409]
    for payload, content_headers, status in invalid:
        result = api.post(prefix + "/login", content=payload, headers=content_headers)
        assert result.status_code == status
        assert result.headers["cache-control"] == "no-store"
        assert result.headers["x-request-id"] == result.json()["request_id"]
        assert result.json()["code"] == (
            "VALIDATION_ERROR" if status == 422 else "UNSUPPORTED_MEDIA_TYPE"
        )
        if "7777777777" in result.text:
            pytest.fail("Numeric input reflected", pytrace=False)
        responses.append(result)

    for result in responses[2:4]:
        assert set(result.json()) == {"code", "message", "request_id"}
        assert result.json()["code"] == "VALIDATION_ERROR"
        assert result.headers["cache-control"] == "no-store"
        assert result.headers["x-request-id"] == result.json()["request_id"]

    _, migrator = auth_environment
    with migrator.begin() as conn:
        conn.execute(
            text(
                "UPDATE asset_registry.login_limits SET attempts=300, expires_at=now()+interval '30 seconds' WHERE scope='global'"
            )
        )
    api.cookies.clear()
    limited = login(api)
    assert limited.status_code == 429
    responses.append(limited)
    # A real lock timeout exercises the container's 503 mapping without
    # restarting PostgreSQL and changing its dynamically assigned host port.
    with migrator.begin() as conn:
        conn.execute(
            text("SELECT scope FROM asset_registry.login_limits WHERE scope='global' FOR UPDATE")
        ).one()
        unavailable = login(api)
        assert unavailable.status_code == 503
        responses.append(unavailable)

    log = compose("logs", "--no-color", "api")
    records = {}
    for line in log.splitlines():
        if '{"event": "auth_request"' in line:
            entry = json.loads(line[line.index('{"event":') :])
            records[entry["request_id"]] = entry
    for result in responses:
        entry = records[result.headers["x-request-id"]]
        assert entry["status"] == result.status_code and entry["elapsed_ms"] >= 0
        assert set(entry) == {"event", "request_id", "method", "route", "status", "elapsed_ms"}
    if OLD in log or EMAIL in log or "Set-Cookie" in log or "X" * 43 in log:
        pytest.fail("Sensitive value found in the API log", pytrace=False)


def test_origin_duplicate_and_referer_fallback(auth_environment):
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
        for route, body in [
            ("login", {"email": EMAIL, "password": OLD}),
            ("logout", {}),
            ("change-password", {"current_password": OLD, "new_password": NEW}),
        ]:
            url = f"/api/v1/auth/{route}"
            for field in ("Origin", "Referer"):
                result = client.post(url, json=body, headers=[(field, ORIGIN), (field, ORIGIN)])
                assert result.status_code == 403
        result = client.post(
            "/api/v1/auth/login",
            json={"email": EMAIL, "password": OLD},
            headers={"Referer": ORIGIN + "/login?continue=1"},
        )
        assert result.status_code == 200


@pytest.mark.parametrize(
    ("count", "expired", "parallel"),
    [
        (20000, True, False),
        (19999, False, False),
        (20000, False, False),
        (20000, True, True),
    ],
)
def test_capacity_rechecks_reclaimed_target(auth_environment, count, expired, parallel):
    from app.auth.security import keyed

    engine, migrator = auth_environment
    config = AuthSettings.from_environment()
    assert config is not None
    service = AuthService(engine, config)
    peer, account = b"192.0.2.41", b"capacity-fixture"
    account_key = keyed(config.limit_key, "login_account", account)
    source_key = keyed(config.limit_key, "login_source", peer)
    with migrator.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO asset_registry.login_limits
            SELECT 'change_source', sha256(n::text::bytea), now(), 1,
              now() + interval '10 minutes' FROM generate_series(1,:n) AS n
        """),
            {"n": count - int(expired)},
        )
        if expired:
            conn.execute(
                text("""
                INSERT INTO asset_registry.login_limits VALUES
                ('login_account', :key, now()-interval '2 minutes', 10, now()-interval '1 minute')
            """),
                {"key": account_key},
            )

    gate = Barrier(2, timeout=5)

    def reserve(_=None):
        if parallel:
            gate.wait()
        with pytest.raises(Denied) as outcome:
            service._reserve("login", account, peer, uuid4())
        assert (outcome.value.status, outcome.value.retry) == (429, 1)

    if parallel:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(reserve, range(2)))
    else:
        reserve()
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM asset_registry.login_limits WHERE scope <> 'global'")
            )
            == 20000
        )
        assert (
            conn.scalar(
                text(
                    "SELECT attempts FROM asset_registry.login_limits WHERE scope='login_account' AND subject_key=:key"
                ),
                {"key": account_key},
            )
            is None
        )
        assert conn.scalar(
            text(
                "SELECT attempts FROM asset_registry.login_limits WHERE scope='login_source' AND subject_key=:key"
            ),
            {"key": source_key},
        ) == (None if count == 20000 and not expired else 2 if parallel else 1)

    # Create spare capacity by expiring a filler row, then repeat a reclaim and reservation.
    for run in range(2):
        with migrator.begin() as conn:
            conn.execute(
                text("""
                UPDATE asset_registry.login_limits SET window_start=now()-interval '2 minutes',
                  expires_at=now()-interval '1 minute' WHERE ctid=(
                    SELECT ctid FROM asset_registry.login_limits WHERE scope='change_source'
                    AND expires_at>now() LIMIT 1)
            """)
            )
        # A new source was denied at an already full table; permit both missing rows in that case.
        if run == 0:
            with migrator.begin() as conn:
                conn.execute(
                    text("""
                    DELETE FROM asset_registry.login_limits WHERE ctid=(
                      SELECT ctid FROM asset_registry.login_limits WHERE scope='change_source'
                      AND expires_at>now() LIMIT 1)
                """)
                )
        service._reserve("login", account, f"192.0.2.{42 + run}".encode(), uuid4())
        with engine.connect() as conn:
            assert (
                conn.scalar(
                    text("SELECT count(*) FROM asset_registry.login_limits WHERE scope <> 'global'")
                )
                <= 20000
            )


@pytest.fixture
def protected_app(auth_environment):
    """Routes and objects exist only in this disposable test environment."""
    _, migrator = auth_environment
    app = create_app()

    @app.patch("/api/v1/probe")
    def write(request: Request, body: Input, fail: bool = False):
        with authorized_write(request, Permission.ASSET_CREATE) as (conn, actor):
            conn.execute(
                text("INSERT INTO asset_registry.test_records(owner_id) VALUES (:id)"),
                {"id": actor.user_id},
            )
            if fail:
                raise RuntimeError("private test detail")
        return {}

    @app.get("/api/v1/probe")
    def page(request: Request, page: int = 1):
        with authorized_read(request, Permission.HISTORY) as (conn, actor):
            owner = history_owner(actor)
            clause = "" if owner is None else " WHERE owner_id=:owner"
            params = {"owner": owner, "offset": page - 1}
            records = conn.execute(
                text(
                    "WITH visible AS (SELECT id FROM asset_registry.test_records"
                    + clause
                    + ") SELECT count(*), ARRAY(SELECT id FROM visible ORDER BY id LIMIT 1 OFFSET :offset) FROM visible"
                ),
                params,
            ).one()
            return {"items": records[1], "total": records[0]}

    @app.get("/api/v1/probe/{record_id}")
    def detail(request: Request, record_id: int):
        with authorized_read(request, Permission.HISTORY_DETAIL) as (conn, actor):
            owner = conn.scalar(
                text("SELECT owner_id FROM asset_registry.test_records WHERE id=:id"),
                {"id": record_id},
            )
            if owner is None:
                raise Denied(404, "NOT_FOUND")
            authorize(actor, Permission.HISTORY_DETAIL, owner_id=owner)
            return {"id": record_id}

    with migrator.begin() as conn:
        conn.execute(text("CREATE TABLE asset_registry.test_records (id serial, owner_id uuid)"))
        conn.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE (owner_id) ON asset_registry.test_records TO asset_app"
            )
        )
        conn.execute(
            text("GRANT USAGE ON SEQUENCE asset_registry.test_records_id_seq TO asset_app")
        )
        table_oid = conn.scalar(text("SELECT 'asset_registry.test_records'::regclass::oid"))
    try:
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 10000)) as client:
            yield client, migrator
    finally:
        with migrator.begin() as conn:
            conn.execute(text("LOCK TABLE asset_registry.test_records IN ACCESS EXCLUSIVE MODE"))
            if (
                conn.scalar(text("SELECT 'asset_registry.test_records'::regclass::oid"))
                != table_oid
            ):
                raise RuntimeError("Test table ownership lost")
            conn.execute(text("DROP TABLE asset_registry.test_records"))


def change_role(conn, user_id, role):
    # M3 will own the role mutation and ADMIN-set constraint.
    lock_users(conn, {user_id})
    conn.execute(
        auth_receipts.fixture_sql("UPDATE asset_registry.users SET role=:role WHERE id=:id"),
        {"id": user_id, "role": role},
    )
    invalidate_sessions(conn.execution_options(t5_setup=True), user_id)


def headers_for(client):
    return {"Origin": ORIGIN, "X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"]}


def test_protected_http_boundary(protected_app, caplog):
    client, db = protected_app
    path = "/api/v1/probe"
    assert client.get(path).status_code == 401
    user_id = UUID(login(client).json()["user"]["id"])
    headers = headers_for(client)
    assert client.patch(path, json={}, headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.patch(
            path, json={}, headers={**headers, "Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.patch(path, json={"role": "ADMIN", "id": str(user_id)}, headers=headers).status_code
        == 422
    )
    assert (
        client.patch(
            path, content=b"{", headers={**headers, "Content-Type": "application/json"}
        ).status_code
        == 422
    )
    assert client.patch(path, content=b"{}", headers=headers).status_code == 415
    with caplog.at_level("INFO", logger="uvicorn.error"):
        error = client.patch(path + "?fail=true", json={}, headers=headers)
    assert error.status_code == 500
    assert error.json()["request_id"] == error.headers["X-Request-ID"]
    assert error.headers["X-Request-ID"] in caplog.text
    assert "private test detail" not in caplog.text
    assert client.get(path).json()["total"] == 0
    assert client.patch(path, json={}, headers=headers).status_code == 200
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO asset_registry.test_records(owner_id) VALUES (:id)"), {"id": uuid4()}
        )
        conn.execute(
            text("INSERT INTO asset_registry.test_records(owner_id) VALUES (:id)"), {"id": user_id}
        )
    assert client.get(path).json()["total"] == 3
    with db.begin() as conn:
        change_role(conn, user_id, "MEMBER")
    assert client.patch(path, json={}, headers=headers).status_code == 401
    assert login(client).json()["user"]["role"] == "MEMBER"
    assert client.patch(path, json={}, headers=headers_for(client)).status_code == 403
    service = client.app.state.auth
    token = client.cookies[service.config.cookie]
    csrf = headers_for(client)["X-CSRF-Token"]

    def load_owner(record_id):
        return lambda conn: conn.scalar(
            text("SELECT owner_id FROM asset_registry.test_records WHERE id=:id FOR UPDATE"),
            {"id": record_id},
        )

    with service.authorized_write(
        token, csrf, Permission.RETURN, owner_under_lock=load_owner(2)
    ) as (_, actor):
        assert actor.user_id == user_id
    with pytest.raises(Denied) as rejected:
        with service.authorized_write(
            token, csrf, Permission.RETURN, owner_under_lock=load_owner(3)
        ):
            pytest.fail("foreign record was allowed")
    assert rejected.value.status == 403
    assert client.get(path).json() == {"items": [2], "total": 2}
    assert client.get(path + "?page=2").json() == {"items": [4], "total": 2}
    assert client.get(path + "?page=3").json() == {"items": [], "total": 2}
    assert client.get(path + "/2").json() == {"id": 2}
    hidden, missing = client.get(path + "/3"), client.get(path + "/999")
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() | {"request_id": None} == missing.json() | {"request_id": None}
    with db.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM asset_registry.test_records")) == 3
        change_role(conn, user_id, "ADMIN")
    assert client.get(path).status_code == 401
    assert login(client).json()["user"]["role"] == "ADMIN"
    assert client.patch(path, json={}, headers=headers_for(client)).status_code == 200


_observer: ContextVar[Queue[int] | None] = ContextVar("lock_observer", default=None)


@pytest.fixture(autouse=True)
def observe_user_locks():
    from sqlalchemy import Engine

    def capture(conn, cursor, statement, *_):
        target = _observer.get()
        if (
            target is not None
            and "FOR " in statement
            and ("asset_registry.users" in statement or "asset_registry.test_records" in statement)
        ):
            target.put(conn.connection.driver_connection.info.backend_pid)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def submit_observed(pool, operation, *args, **kwargs):
    target: Queue[int] = Queue()

    def run():
        context = _observer.set(target)
        try:
            return operation(*args, **kwargs)
        finally:
            _observer.reset(context)

    return target, pool.submit(run)


def wait_for_blocked_writer(conn, target):
    # target is the exact backend PID captured before its blocking statement.

    pid = target.get(timeout=1.5)
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        conn.execute(text("SELECT pg_stat_clear_snapshot()"))
        if conn.scalar(text("SELECT pg_backend_pid() = ANY(pg_blocking_pids(:pid))"), {"pid": pid}):
            return pid
        time.sleep(0.01)
    pytest.fail("writer never waited on the expected lock")


@pytest.mark.parametrize("mutation", ["role", "disable", "expire", "version", "logout"])
def test_mutation_wins_before_authorization(protected_app, mutation):
    client, db = protected_app
    user_id = UUID(login(client).json()["user"]["id"])
    headers = headers_for(client)
    assert client.get("/api/v1/probe").status_code == 200
    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.begin() as conn:
            lock_users(conn, {user_id})
            if mutation == "role":
                change_role(conn, user_id, "MEMBER")
            elif mutation == "disable":
                conn.execute(
                    auth_receipts.fixture_sql("UPDATE asset_registry.users SET is_active=false")
                )
            elif mutation == "version":
                conn.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.users SET auth_version=auth_version+1"
                    )
                )
            elif mutation == "expire":
                conn.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.sessions SET expires_at=created_at+interval '1 microsecond'"
                    )
                )
            else:
                conn.execute(
                    auth_receipts.fixture_sql(
                        "UPDATE asset_registry.sessions SET revoked_at=clock_timestamp()"
                    )
                )
            target, future = submit_observed(
                pool, client.patch, "/api/v1/probe", json={}, headers=headers
            )
            wait_for_blocked_writer(conn, target)
        assert future.result(timeout=5).status_code == 401
    with db.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM asset_registry.test_records")) == 0


def test_authorized_write_wins_then_all_devices_revoked(protected_app):
    client, db = protected_app
    user_id = UUID(login(client).json()["user"]["id"])
    service = client.app.state.auth
    _, _, other = service.login(EMAIL, OLD, b"192.0.2.20", uuid4(), None)
    token = client.cookies[service.config.cookie]
    csrf = headers_for(client)["X-CSRF-Token"]

    def demote():
        with db.begin() as conn:
            change_role(conn, user_id, "MEMBER")

    with ThreadPoolExecutor(max_workers=1) as pool:
        with service.authorized_write(token, csrf, Permission.ASSET_EDIT) as (conn, actor):
            assert actor.user_id == user_id
            target, future = submit_observed(pool, demote)
            wait_for_blocked_writer(conn, target)
            conn.execute(
                text("INSERT INTO asset_registry.test_records(owner_id) VALUES (:id)"),
                {"id": user_id},
            )
        future.result(timeout=5)
    with db.connect() as conn:
        assert conn.scalar(text("SELECT auth_version FROM asset_registry.users")) == 2
        assert conn.scalar(text("SELECT count(*) FROM asset_registry.test_records")) == 1
        assert (
            conn.scalar(
                text("SELECT count(*) FROM asset_registry.sessions WHERE revoked_at IS NOT NULL")
            )
            == 2
        )
        for secret in (token, other):
            with pytest.raises(Denied) as caught:
                service.require(conn, secret)
            assert caught.value.status == 401


@pytest.mark.parametrize("mutation", ["role", "disable", "logout", "password"])
@pytest.mark.parametrize("read_first", [True, False])
def test_protected_read_order(protected_app, mutation, read_first):
    client, db = protected_app
    uid = UUID(login(client).json()["user"]["id"])
    service = client.app.state.auth
    token = client.cookies[service.config.cookie]
    csrf = headers_for(client)["X-CSRF-Token"]

    def mutate(conn):
        lock_users(conn, {uid})
        if mutation == "role":
            change_role(conn, uid, "MEMBER")
        elif mutation == "disable":
            conn.execute(
                auth_receipts.fixture_sql("UPDATE asset_registry.users SET is_active=false")
            )

    def writer():
        if mutation in ("password", "logout"):
            if mutation == "logout":
                service.logout(token, csrf, uuid4())
            else:
                service.change_password(token, csrf, OLD, NEW, b"192.0.2.50", uuid4())
        else:
            with db.begin() as conn:
                mutate(conn)

    def read():
        with service.authorized_read(token, Permission.HISTORY) as (conn, actor):
            return conn.scalar(
                text("SELECT count(*) FROM asset_registry.test_records")
            ), actor.user_id

    with ThreadPoolExecutor(max_workers=1) as pool:
        if read_first:
            with service.authorized_read(token, Permission.HISTORY) as (conn, actor):
                target, future = submit_observed(pool, writer)
                wait_for_blocked_writer(conn, target)
                assert conn.scalar(text("SELECT count(*) FROM asset_registry.test_records")) == 0
            future.result(timeout=5)
        else:
            with db.begin() as conn:
                lock_users(conn, {uid})
                target, future = submit_observed(pool, read)
                wait_for_blocked_writer(conn, target)
                if mutation == "logout":
                    conn.execute(
                        auth_receipts.fixture_sql(
                            "UPDATE asset_registry.sessions SET revoked_at=clock_timestamp()"
                        )
                    )
                elif mutation == "password":
                    invalidate_sessions(conn.execution_options(t5_setup=True), uid)
                else:
                    mutate(conn)
            with pytest.raises(Denied) as denied:
                future.result(timeout=5)
            assert denied.value.status == 401
    assert client.get("/api/v1/probe").status_code == 401


def test_parallel_readers_and_release(protected_app):
    client, db = protected_app
    uid = UUID(login(client).json()["user"]["id"])
    service = client.app.state.auth
    token = client.cookies[service.config.cookie]

    def second():
        with service.authorized_read(token, Permission.HISTORY) as (conn, actor):
            return conn.scalar(text("SELECT pg_backend_pid()"))

    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(RuntimeError):
            with service.authorized_read(token, Permission.HISTORY) as (conn, actor):
                assert pool.submit(second).result(timeout=1.5) != conn.scalar(
                    text("SELECT pg_backend_pid()")
                )
                raise RuntimeError("rollback")
    with db.begin() as conn:
        conn.execute(
            text("SELECT id FROM asset_registry.users WHERE id=:id FOR UPDATE NOWAIT"), {"id": uid}
        )
    assert service.engine.pool.checkedout() == 0


def test_expiry_during_resource_wait(protected_app, monkeypatch):
    from app.api import common
    from app.auth.security import digest

    client, db = protected_app
    uid = UUID(login(client).json()["user"]["id"])
    service = client.app.state.auth
    reached: Queue[int] = Queue()
    expected = uuid4()
    fetched: list[UUID | None] = []
    rejected: list[Denied] = []
    rendered: list[Denied] = []
    original_require = service.require
    original_response = common.error_response
    token = client.cookies[service.config.cookie]

    def observe_exit(conn, supplied_token):
        # Verify that expiry alone excludes this exact session from the real lookup.
        assert fetched == [expected]
        assert supplied_token == token
        assert conn.scalar(text("SELECT pg_backend_pid()")) == pid
        assert (
            conn.scalar(
                text("""
            SELECT s.expires_at <= clock_timestamp()
            FROM asset_registry.sessions s JOIN asset_registry.users u ON s.user_id=u.id
            WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND u.is_active
              AND u.id=:uid AND s.auth_version=u.auth_version AND u.role='ADMIN'
        """),
                {"digest": digest(token), "uid": uid},
            )
            is True
        )
        try:
            return original_require(conn, supplied_token)
        except Denied as error:
            rejected.append(error)
            raise

    def observe_response(request, error):
        rendered.append(error)
        return original_response(request, error)

    monkeypatch.setattr(service, "require", observe_exit)
    monkeypatch.setattr(common, "error_response", observe_response)

    @client.app.get("/api/v1/resource")
    def resource(request: Request):
        with authorized_read(request, Permission.HISTORY) as (conn, actor):
            if actor.user_id != uid:
                raise RuntimeError("Unexpected reader")
            reached.put(conn.scalar(text("SELECT pg_backend_pid()")))
            value = conn.scalar(
                text("SELECT owner_id FROM asset_registry.test_records WHERE id=1 FOR SHARE")
            )
            fetched.append(value)
            return {"private": str(value)}

    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO asset_registry.test_records(owner_id) VALUES (:id)"), {"id": expected}
        )
        conn.execute(
            auth_receipts.fixture_sql(
                "UPDATE asset_registry.sessions SET expires_at=clock_timestamp()+interval '1 second'"
            )
        )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.begin() as blocker:
            blocker.execute(
                text("SELECT id FROM asset_registry.test_records WHERE id=1 FOR UPDATE")
            )
            future = pool.submit(client.get, "/api/v1/resource")
            pid = reached.get(timeout=1.5)

            def state():
                return blocker.execute(
                    text("""SELECT clock_timestamp()<expires_at,
                    pg_backend_pid()=ANY(pg_blocking_pids(:pid)) FROM asset_registry.sessions"""),
                    {"pid": pid},
                ).one()

            deadline = time.monotonic() + 1.8
            while True:
                valid, waiting = state()
                if not valid or time.monotonic() > deadline:
                    pytest.fail("No lock wait with a valid session")
                if waiting:
                    break
                time.sleep(0.01)
            while True:
                valid, waiting = state()
                if not waiting or time.monotonic() > deadline:
                    pytest.fail("Reader left the lock before expiry")
                if not valid:
                    break
                time.sleep(0.01)
            assert not future.done() and not fetched and not rejected
        response = future.result(timeout=5)
        assert fetched == [expected]
        assert len(rejected) == 1
        assert rejected[0].status == 401 and rejected[0].code == "UNAUTHENTICATED"
        assert len(rendered) == 1 and rendered[0] is rejected[0]
        assert response.status_code == 401 and response.json()["code"] == "UNAUTHENTICATED"
        assert "private" not in response.text and str(uid) not in response.text
        assert str(expected) not in response.text and all(
            str(expected) not in v for v in response.headers.values()
        )
    assert service.engine.pool.checkedout() == 0
    with db.begin() as conn:
        conn.execute(text("SELECT id FROM asset_registry.users FOR UPDATE NOWAIT"))
        conn.execute(text("SELECT id FROM asset_registry.test_records FOR UPDATE NOWAIT"))


@pytest.mark.parametrize("reuse", [False, True])
def test_late_backend_and_unrelated_waiter(protected_app, reuse):
    client, db = protected_app
    uid = UUID(login(client).json()["user"]["id"])
    engine = client.app.state.auth.engine
    engine.dispose()
    ready = Event()
    proceed = Event()

    def writer():
        with engine.begin() as conn:
            ready.set()
            if not proceed.wait(3):
                raise RuntimeError("Writer synchronization failed")
            lock_users(conn, {uid})

    def unrelated():
        with engine.begin() as conn:
            conn.execute(text("SELECT id FROM asset_registry.test_records FOR SHARE"))

    with ThreadPoolExecutor(max_workers=2) as pool:
        with db.begin() as blocker:
            lock_users(blocker, {uid})
            blocker.execute(text("LOCK TABLE asset_registry.test_records IN ACCESS EXCLUSIVE MODE"))
            blocker.execute(text("SELECT pid FROM pg_stat_activity")).all()
            if reuse:
                with engine.connect() as conn:
                    cached = conn.scalar(text("SELECT pg_backend_pid()"))
                target, second = submit_observed(pool, writer)
                assert ready.wait(2)
            other, first = submit_observed(pool, unrelated)
            other_pid = wait_for_blocked_writer(blocker, other)
            if not reuse:
                target, second = submit_observed(pool, writer)
                assert ready.wait(2)
            assert target.empty()
            proceed.set()
            pid = wait_for_blocked_writer(blocker, target)
            assert pid != other_pid
            if reuse:
                assert pid == cached
            assert not second.done()
        first.result(timeout=5)
        second.result(timeout=5)


AUDIT_MISMATCHES = {
    "lost": "target_id=NULL",
    "action": "action='auth.login_succeeded'",
    "type": "target_type='unknown'",
    "both": "action='auth.login_succeeded', target_type='unknown'",
    "missing": None,
}


@pytest.mark.parametrize(
    "phase", ["before", "during", "existing", "body", "cleanup", *AUDIT_MISMATCHES, "normal"]
)
def test_owned_lifecycle(compose, phase, monkeypatch):
    from tests.integration.test_postgres import engine

    db = engine("migration")
    # All cases, including the intentional cleanup failure, run inside an outer rollback.
    try:
        with db.connect() as conn:
            outer = conn.begin()

            @contextmanager
            def transaction():
                with conn.begin_nested():
                    yield conn

            fixture_db = MagicMock()
            fixture_db.begin.side_effect = transaction
            entered = False

            def fail():
                raise RuntimeError("injected " + phase)

            if phase == "before":
                fixture_db.begin.side_effect = fail
            if phase == "during":
                monkeypatch.setattr("app.cli.bootstrap_admin.audit", lambda *args, **kwargs: fail())
            if phase == "existing":
                if not create_admin(fixture_db, "existing@example.com", "既存", "fixture"):
                    pytest.fail("cannot seed existing data")

            def snapshot():
                return [
                    conn.execute(
                        text("SELECT * FROM asset_registry." + table + " ORDER BY 1")
                    ).all()
                    for table in ("users", "audit_logs", "sessions", "login_limits")
                ]

            baseline = snapshot()
            if phase == "cleanup":

                def inject(conn, cursor, statement, *args):
                    if statement.startswith("DELETE FROM asset_registry.sessions"):
                        fail()

                event.listen(conn, "before_cursor_execute", inject)
            try:
                with owned_auth_data(fixture_db, "fixture"):
                    entered = True
                    if phase == "body":
                        fail()
                    if phase in AUDIT_MISMATCHES:
                        mutation = AUDIT_MISMATCHES[phase]
                        if mutation is None:
                            conn.execute(text("DELETE FROM asset_registry.audit_logs"))
                        else:
                            # The database now rejects malformed markers. Check that independently,
                            # then present the same mismatch to the cleanup ownership check.
                            with pytest.raises(DBAPIError) as rejected, conn.begin_nested():
                                conn.execute(
                                    text("UPDATE asset_registry.audit_logs SET " + mutation)
                                )
                            assert getattr(rejected.value.orig, "sqlstate", None) == "23514"
                            original = bootstrap_marker

                            def mismatched(connection, marker):
                                owner, action, kind = original(connection, marker)
                                return (
                                    None if phase == "lost" else owner,
                                    "auth.login_succeeded"
                                    if phase in {"action", "both"}
                                    else action,
                                    "unknown" if phase in {"type", "both"} else kind,
                                )

                            monkeypatch.setattr(__name__ + ".bootstrap_marker", mismatched)
                    after_setup = snapshot()
            except RuntimeError as exc:
                expected = {
                    "existing": "Authentication stores already in use",
                    **dict.fromkeys(AUDIT_MISMATCHES, "Authentication fixture ownership lost"),
                }.get(phase, "injected " + phase)
                if str(exc) != expected or phase == "normal":
                    raise
            else:
                if phase != "normal":
                    pytest.fail("expected lifecycle failure")
            if entered != (phase in {"normal", "body", "cleanup", *AUDIT_MISMATCHES}):
                pytest.fail("unexpected initialization state")
            expected_data = after_setup if phase in {"cleanup", *AUDIT_MISMATCHES} else baseline
            if snapshot() != expected_data:
                pytest.fail("fixture altered unowned data or committed partial cleanup")
            outer.rollback()
    finally:
        db.dispose()
