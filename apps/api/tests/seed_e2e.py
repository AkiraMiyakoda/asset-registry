"""Seed a synthetic administrator only in the isolated Playwright database."""

import os
import re
from pathlib import Path

from app.auth.security import HASH
from app.cli.bootstrap_admin import create_admin
from app.persistence.database import DatabaseSettings, create_database_engine


def main():
    assert re.fullmatch(r"asset-m104-[a-z0-9]+", os.environ["TEST_COMPOSE_PROJECT"])
    assert os.environ["POSTGRES_DB"] == "asset_registry_test"
    engine = create_database_engine(
        DatabaseSettings(
            host="127.0.0.1",
            port=int(os.environ["TEST_DB_PORT"]),
            name="asset_registry_test",
            user="asset_migrator",
            password_file=Path(os.environ["TEST_DB_MIGRATION_FILE"]),
        )
    )
    try:
        assert create_admin(
            engine, "browser@example.com", "検証管理者", HASH.hash(os.environ["TEST_AUTH_PASSWORD"])
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
