"""Remove a bounded batch of expired authentication state using the ops role."""

from sqlalchemy import text

from app.persistence.database import DatabaseSettings, MigrationTimeouts, create_database_engine


def main() -> int:
    settings = DatabaseSettings.from_environment()
    if settings is None:
        return 1
    engine = create_database_engine(settings, migration_timeouts=MigrationTimeouts())
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                SELECT scope FROM asset_registry.login_limits
                WHERE scope='global' AND subject_key=decode(repeat('00',32),'hex') FOR UPDATE
            """)
            ).one()
            conn.execute(
                text("""
                DELETE FROM asset_registry.login_limits WHERE (scope,subject_key) IN (
                    SELECT scope,subject_key FROM asset_registry.login_limits
                    WHERE scope <> 'global' AND expires_at <= clock_timestamp()
                    ORDER BY expires_at LIMIT 500)
            """)
            )
        with engine.begin() as conn:
            conn.execute(
                text("""
                DELETE FROM asset_registry.sessions WHERE id IN (
                    SELECT id FROM asset_registry.sessions
                    WHERE LEAST(expires_at,revoked_at) < clock_timestamp() - interval '24 hours'
                    ORDER BY LEAST(expires_at,revoked_at) LIMIT 500 FOR UPDATE SKIP LOCKED)
            """)
            )
    except Exception:
        print("Authentication state cleanup failed.")
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
