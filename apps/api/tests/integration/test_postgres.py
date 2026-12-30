import os
from pathlib import Path

import pytest
from sqlalchemy import text

from app.persistence.database import DatabaseSettings, MigrationTimeouts, create_database_engine
from tests.conftest import eventually


def engine(role):
    return create_database_engine(
        DatabaseSettings(
            host="127.0.0.1",
            port=int(os.environ["TEST_DB_PORT"]),
            name="asset_registry_test",
            user="asset_app" if role == "app" else "asset_migrator",
            password_file=Path(os.environ[f"TEST_DB_{role.upper()}_FILE"]),
        ),
        migration_timeouts=MigrationTimeouts() if role == "migration" else None,
    )


@pytest.mark.parametrize(
    ("role", "expected", "create"),
    [("app", (2000, 0), False), ("migration", (300000, 5000), True)],
)
def test_roles_and_timeouts(compose, role, expected, create):
    db = engine(role)
    try:
        with db.connect() as conn:
            assert (
                conn.execute(
                    text("""
                SELECT (SELECT setting::int FROM pg_settings WHERE name='statement_timeout'),
                       (SELECT setting::int FROM pg_settings WHERE name='lock_timeout')
                """)
                ).one()
                == expected
            )
            assert (
                conn.scalar(
                    text("SELECT has_schema_privilege(current_user, 'asset_registry', 'CREATE')")
                )
                is create
            )
            assert (
                conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
                is False
            )
    finally:
        db.dispose()


def test_migration_reapply_and_rollback(compose, api):
    db = engine("migration")
    try:
        assert "0005_user_management (head)" in compose(
            "run", "--rm", "--no-deps", "migrate", "alembic", "current", "--check-heads"
        )
        with db.connect() as conn:
            with conn.begin() as txn:
                conn.execute(text("CREATE TABLE asset_registry.rollback_check (id integer)"))
                txn.rollback()
            assert conn.scalar(text("SELECT to_regclass('asset_registry.rollback_check')")) is None
        compose("run", "--rm", "--no-deps", "migrate", "alembic", "downgrade", "base")
        try:
            assert api.get("/readyz").status_code == 503
        finally:
            compose("run", "--rm", "--no-deps", "migrate", "alembic", "upgrade", "head")
        compose("run", "--rm", "--no-deps", "migrate", "alembic", "upgrade", "head")
        assert api.get("/readyz").status_code == 200
    finally:
        db.dispose()


def test_db_stop_and_recovery(compose, api):
    assert api.get("/readyz").status_code == 200
    compose("stop", "db")
    try:
        assert api.get("/healthz").status_code == 200
        assert api.get("/readyz").status_code == 503
    finally:
        compose("start", "db")
    eventually(lambda: True if api.get("/readyz").status_code == 200 else None)
    # Docker may assign a new loopback port on restart (published: 0).
    # Only this controlled restart can refresh the test process's expected binding.
    from tests.seed_e2e import isolated_port

    host, port = compose("port", "db", "5432").rsplit(":", 1)
    if host != "127.0.0.1":
        raise ValueError("Unexpected database bind address")
    os.environ["TEST_DB_PORT"] = port
    isolated_port()
