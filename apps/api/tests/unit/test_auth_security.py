from hashlib import sha256
from unittest.mock import Mock

import pytest
from fastapi import Response
from pydantic import ValidationError

from app.api.auth import ChangePassword, Login, cookie
from app.auth.security import AuthSettings, Busy, HashSlots, keyed, normalize_email, normalize_name
from app.cli import bootstrap_admin


def test_email_and_display_name():
    assert normalize_email("  USER+TAG@bücher.de ") == "user+tag@xn--bcher-kva.de"
    for value in ("User <user@example.com>", "a\nx@example.com", "é@example.com", "x" * 255):
        with pytest.raises(ValueError):
            normalize_email(value)
    assert normalize_name("  有効な名前  ") == "有効な名前"
    for name in ("  ", "A\x00B", "x" * 81):
        with pytest.raises(ValueError, match="Invalid name"):
            normalize_name(name)


@pytest.mark.parametrize("length", [11, 12, 128, 129])
def test_password_lengths_in_unicode_code_points(length):
    value = "🔑" * length
    if length in (12, 128):
        Login(email="test@example.com", password=value)
        ChangePassword(current_password=value, new_password=value)
    else:
        with pytest.raises(ValidationError) as login_error:
            Login(email="test@example.com", password=value)
        with pytest.raises(ValidationError) as change_error:
            ChangePassword(current_password=value, new_password=value)
        assert [e["loc"] for e in login_error.value.errors()] == [("password",)]
        assert {e["loc"] for e in change_error.value.errors()} == {
            ("current_password",),
            ("new_password",),
        }


def test_key_files_and_production_cookie(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "production")
    monkeypatch.setenv("AUTH_ORIGIN", "http://example.com")
    with pytest.raises(ValueError, match="invalid|Invalid"):
        AuthSettings.from_environment()
    monkeypatch.setenv("AUTH_ORIGIN", "https://example.com")
    with pytest.raises(ValueError, match="unavailable"):
        AuthSettings.from_environment()
    for index, key in enumerate(("LIMIT", "CSRF", "AUDIT")):
        file = tmp_path / key
        file.write_bytes(sha256(str(index).encode()).digest())
        monkeypatch.setenv(f"AUTH_{key}_KEY_FILE", str(file))
    config = AuthSettings.from_environment()
    assert config is not None and config.secure
    assert keyed(config.limit_key, "source", b"same") != keyed(config.limit_key, "account", b"same")
    response = Response()
    cookie(response, Mock(config=config), "p" * 43)
    header = response.headers["set-cookie"]
    assert header.startswith("__Host-asset_session=")
    assert "HttpOnly" in header and "Secure" in header and "SameSite=lax" in header
    assert "Domain" not in header and "Path=/" in header
    response = Response()
    cookie(response, Mock(config=config))
    assert "Max-Age=0" in response.headers["set-cookie"]
    (tmp_path / "AUDIT").write_bytes(sha256(b"1").digest())
    with pytest.raises(ValueError, match="distinct"):
        AuthSettings.from_environment()
    (tmp_path / "AUDIT").write_bytes(b"short")
    with pytest.raises(ValueError, match="32 bytes"):
        AuthSettings.from_environment()


def test_hash_releases_capacity_after_error():
    slots = HashSlots()
    operation = Mock(side_effect=RuntimeError("deliberate test failure"))
    with pytest.raises(RuntimeError):
        slots.run(operation)
    assert slots.run(lambda: True)
    for _ in range(10):
        assert slots.admission.acquire(blocking=False)
    with pytest.raises(Busy):
        slots.run(operation)


def test_bootstrap_cli_requires_terminal(monkeypatch):
    monkeypatch.setattr(bootstrap_admin.sys.stdin, "isatty", lambda: False)
    assert bootstrap_admin.main() == 1


def test_bootstrap_cli_confirms_password_before_db_use(monkeypatch):
    from app.persistence.database import DatabaseSettings

    monkeypatch.setattr(bootstrap_admin.sys, "argv", ["bootstrap_admin"])
    monkeypatch.setattr(bootstrap_admin.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(bootstrap_admin.sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(DatabaseSettings, "from_environment", lambda: Mock())
    monkeypatch.setattr("builtins.input", Mock(side_effect=["test@example.com", "Fixture"]))
    monkeypatch.setattr(
        bootstrap_admin.getpass,
        "getpass",
        Mock(side_effect=["fixture passphrase", "different fixture"]),
    )
    make_engine = Mock()
    monkeypatch.setattr(bootstrap_admin, "create_database_engine", make_engine)
    assert bootstrap_admin.main() == 1
    make_engine.assert_not_called()


@pytest.mark.parametrize(
    "value",
    [
        "http://127.0.0.1:0",
        "http://127.0.0.1:bad",
        "http://[::1]extra:5173",
        "http://127.0.0.1:5173?",
        "http://127.0.0.1:5173#",
        "http://name@127.0.0.1:5173",
        "http://127.0.0.1:5173/",
        "ftp://127.0.0.1:5173",
        "null",
    ],
)
def test_invalid_origin_configuration_precedes_key_loading(monkeypatch, value):
    monkeypatch.setenv("AUTH_MODE", "local")
    monkeypatch.setenv("AUTH_ORIGIN", value)
    with pytest.raises(ValueError, match="(Invalid|Port)"):
        AuthSettings.from_environment()


def test_referer_can_include_path_and_query():
    from app.auth.security import origin

    assert origin("https://example.com/page?k=v", referer=True) == ("https", "example.com", 443)


def test_unexpected_json_parser_failure_stays_correlated_500(monkeypatch, caplog):
    import json
    from socket import socket
    from threading import Event, Thread
    from types import SimpleNamespace

    import httpx
    import uvicorn

    from app.api import common
    from app.main import create_app

    monkeypatch.setattr(
        common,
        "json",
        SimpleNamespace(
            loads=Mock(side_effect=RuntimeError("synthetic internal error")), dumps=json.dumps
        ),
    )
    listening = Event()

    class ObservedServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            listening.set()

    with socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = ObservedServer(uvicorn.Config(create_app(), log_config=None, access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with caplog.at_level("INFO", logger="uvicorn.error"):
            thread.start()
            try:
                assert listening.wait(5) and server.started
                response = httpx.post(
                    f"http://127.0.0.1:{port}/api/v1/auth/login", json={}, timeout=5
                )
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                assert not thread.is_alive()
    assert response.status_code == 500 and response.json()["code"] == "INTERNAL_ERROR"
    assert response.headers["cache-control"] == "no-store"
    request_id = response.headers["x-request-id"]
    assert request_id == response.json()["request_id"]
    assert any(request_id in message for message in caplog.messages)
    assert "synthetic internal error" not in caplog.text
