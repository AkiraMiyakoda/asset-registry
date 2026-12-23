from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.api.health import HealthResponse, UnavailableResponse
from app.persistence.database import DatabaseSettings, MigrationTimeouts


def test_no_database(monkeypatch):
    monkeypatch.delenv("DB_HOST", raising=False)
    with TestClient(main.create_app()) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/healthz").json() == {"status": "ok"}
        response = client.get("/readyz")
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable"}


@pytest.mark.parametrize(("ready", "expected"), [(True, 200), (False, 503)])
def test_configured_probe(ready, expected):
    api = main.create_app()

    @asynccontextmanager
    async def lifespan(app):
        app.state.readiness_probe = AsyncMock()
        app.state.readiness_probe.check.return_value = ready
        yield

    api.router.lifespan_context = lifespan
    with TestClient(api) as client:
        response = client.get("/readyz")
        assert response.status_code == expected
        assert response.json()["status"] == ("ok" if ready else "unavailable")


@pytest.mark.parametrize("model", [HealthResponse, UnavailableResponse])
def test_required_status(model):
    assert model.model_json_schema()["required"] == ["status"]
    with pytest.raises(ValidationError):
        model.model_validate({})
    with pytest.raises(ValidationError):
        model.model_validate({"status": "wrong"})


@pytest.mark.parametrize("bad", ["0", "-1", "bad", "2147483648"])
def test_migration_timeout_validation(monkeypatch, bad):
    monkeypatch.setenv("MIGRATION_STATEMENT_TIMEOUT_MS", bad)
    with pytest.raises(ValidationError):
        MigrationTimeouts.from_environment()


def test_database_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_HOST", "db")
    with pytest.raises(ValidationError):
        DatabaseSettings.from_environment()
    monkeypatch.setenv("DB_USER", "app")
    monkeypatch.setenv("DB_NAME", "test")
    monkeypatch.setenv("DB_PASSWORD_FILE", str(tmp_path / "password"))
    monkeypatch.setenv("DB_PORT", "5433")
    settings = DatabaseSettings.from_environment()
    assert settings is not None and settings.port == 5433
    monkeypatch.setenv("DB_PORT", "invalid")
    with pytest.raises(ValidationError):
        DatabaseSettings.from_environment()


@pytest.mark.asyncio
async def test_shutdown_disposes_engine_even_if_both_cleanups_fail(monkeypatch):
    engine = Mock()
    engine.dispose.side_effect = ValueError("dispose")
    probe = Mock(close=AsyncMock(side_effect=RuntimeError("probe close")))
    monkeypatch.setattr(DatabaseSettings, "from_environment", lambda: Mock())
    monkeypatch.setattr(main, "create_database_engine", lambda settings: engine)
    monkeypatch.setattr(main, "ReadinessProbe", lambda: probe)
    with pytest.raises(ValueError, match="dispose") as captured:
        async with main.lifespan(main.create_app()):
            pass
    assert isinstance(captured.value.__context__, RuntimeError)
    probe.close.assert_awaited_once()
    engine.dispose.assert_called_once()
