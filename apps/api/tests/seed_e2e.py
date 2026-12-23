"""Seed a synthetic administrator only in the isolated Playwright database."""

import os
import re
from pathlib import Path

from sqlalchemy import text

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
        with engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE asset_registry.audit_logs, asset_registry.sessions, asset_registry.users"
                )
            )
            conn.execute(text("DELETE FROM asset_registry.login_limits WHERE scope <> 'global'"))
            conn.execute(
                text("UPDATE asset_registry.login_limits SET attempts=0 WHERE scope='global'")
            )
        if secret := os.environ.get("TEST_AUTH_PASSWORD"):
            assert create_admin(engine, "browser@example.com", "検証管理者", HASH.hash(secret))
            with engine.begin() as conn:
                conn.execute(
                    text("""
                    INSERT INTO asset_registry.users (id,email,display_name,role,password_hash,is_active,created_at,updated_at)
                    VALUES (gen_random_uuid(),'other@example.com','別の検証利用者','MEMBER',:hash,true,now(),now())
                """),
                    {"hash": HASH.hash(os.environ["TEST_AUTH_OTHER_PASSWORD"])},
                )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
