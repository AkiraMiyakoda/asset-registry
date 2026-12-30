"""Exercise both fixture transactions on a disposable PostgreSQL connection."""

import json
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from sqlalchemy import event, text

from tests import seed_e2e
from tests.integration.test_postgres import engine


@pytest.fixture
def isolated(compose, monkeypatch):
    db = engine("migration")
    try:
        with db.connect() as conn, conn.begin() as outer:

            @contextmanager
            def transaction():
                with conn.begin_nested():
                    yield conn

            # Keep even successful fixture work inside an outer test rollback.
            adapter = MagicMock()
            adapter.begin.side_effect = transaction
            monkeypatch.setattr(seed_e2e, "isolated_port", lambda: 5432)
            monkeypatch.setattr(seed_e2e, "create_database_engine", lambda _: adapter)
            monkeypatch.setenv("TEST_AUTH_PASSWORD", "synthetic admin fixture")
            monkeypatch.setenv("TEST_AUTH_OTHER_PASSWORD", "synthetic member fixture")
            yield conn
            outer.rollback()
    finally:
        db.dispose()


def prepare_cleanup(conn, monkeypatch):
    seed_e2e.main()
    monkeypatch.delenv("TEST_AUTH_PASSWORD")
    monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(seed_e2e.ownership(conn)))
    monkeypatch.setenv("TEST_E2E_OPERATIONS", "[]")
    monkeypatch.setenv("TEST_E2E_LOANS", "{}")
    monkeypatch.setenv("TEST_E2E_ASSETS", "{}")
    conn.execute(text("UPDATE asset_registry.login_limits SET attempts=2 WHERE scope='global'"))


def snapshot(conn):
    return [
        conn.execute(text(f"SELECT * FROM asset_registry.{table} ORDER BY 1,2")).all()
        for table in ("users", "audit_logs", "sessions", "assets", "loans", "login_limits")
    ]


@pytest.mark.parametrize("phase", ["initialize", "cleanup"])
@pytest.mark.parametrize("condition", ["missing", "wrong", "multiple"])
def test_global_limit_before_mutation(isolated, monkeypatch, phase, condition):
    conn = isolated
    if phase == "cleanup":
        prepare_cleanup(conn, monkeypatch)
    conn.execute(
        text(
            {
                "missing": "DELETE FROM asset_registry.login_limits WHERE scope='global'",
                "wrong": "UPDATE asset_registry.login_limits SET subject_key=decode(repeat('01',32),'hex') WHERE scope='global'",
                "multiple": """INSERT INTO asset_registry.login_limits
            SELECT scope,decode(repeat('01',32),'hex'),window_start,attempts,expires_at
            FROM asset_registry.login_limits WHERE scope='global'""",
            }[condition]
        )
    )
    before = snapshot(conn)
    writes = []

    @event.listens_for(conn, "before_cursor_execute")
    def observe(conn, cursor, statement, parameters, context, executemany):
        verb = statement.strip().split()[0].upper()
        if verb in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            writes.append(verb)

    with pytest.raises(RuntimeError, match="Unexpected global limit"):
        seed_e2e.main()
    assert writes == []
    assert snapshot(conn) == before


def test_cleanup_rollback_and_retry(isolated, monkeypatch):
    conn = isolated
    prepare_cleanup(conn, monkeypatch)
    before = snapshot(conn)

    @event.listens_for(conn, "after_cursor_execute")
    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM asset_registry.users"):
            raise RuntimeError("Interrupted cleanup")

    with pytest.raises(RuntimeError, match="Interrupted cleanup"):
        seed_e2e.main()
    event.remove(conn, "after_cursor_execute", interrupt)
    assert snapshot(conn) == before
    seed_e2e.main()
    users, audit, sessions, assets, loans, limits = snapshot(conn)
    assert not (users or audit or sessions or assets or loans)
    assert len(limits) == 1 and limits[0].subject_key == bytes(32) and limits[0].attempts == 0
