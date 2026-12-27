"""Fail closed before any integration fixture can mutate data."""

import os
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.pool import Pool

from tests.seed_e2e import isolated_port


def verify_connection(raw, compose, port):
    info = raw.info
    if (info.host, info.port, info.dbname, info.user) not in {
        ("127.0.0.1", port, "asset_registry_test", role) for role in ("asset_app", "asset_migrator")
    }:
        raise ValueError("Unexpected integration connection")
    with raw.transaction(), raw.cursor() as cursor:
        cursor.execute("""SELECT current_database(), current_user,inet_server_port(),
        pg_backend_pid(),extract(epoch from backend_start)::text
        FROM pg_stat_activity WHERE pid=pg_backend_pid()""")
        db, user, server_port, pid, started = cursor.fetchone()
        if (db, user, server_port) != (
            "asset_registry_test",
            info.user,
            5432,
        ) or pid != info.backend_pid:
            raise ValueError("Unexpected integration server")
        # Verify this very backend from inside the labelled container, including start time.
        observed = compose(
            "exec",
            "-T",
            "-u",
            "postgres",
            "db",
            "psql",
            "-XAt",
            "-U",
            "postgres",
            "-d",
            "asset_registry_test",
            "-c",
            f"SELECT extract(epoch from backend_start)::text FROM pg_stat_activity WHERE pid={int(pid)} AND datname=current_database() AND usename='{user}'",
        )
        if not started or observed != started:
            raise ValueError("Backend outside isolated Compose database")


@pytest.fixture(autouse=True)
def isolated_integration(compose):
    port = isolated_port()
    app = Path(os.environ["TEST_DB_APP_FILE"])
    migration = Path(os.environ["TEST_DB_MIGRATION_FILE"])
    if (
        app.name != "app"
        or migration != app.with_name("migration")
        or "asset-m104-" + app.parent.name.split(".")[-1].lower()
        != os.environ["TEST_COMPOSE_PROJECT"]
        or not app.is_file()
        or not migration.is_file()
    ):
        raise ValueError("Unexpected isolated credential paths")

    def guard(raw, record):
        verify_connection(raw, compose, port)

    event.listen(Pool, "connect", guard)
    try:
        yield
    finally:
        event.remove(Pool, "connect", guard)
