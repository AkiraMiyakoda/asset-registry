from alembic import context

from app.auth.tables import metadata
from app.persistence.assets import assets as assets
from app.persistence.database import (
    VERSION_SCHEMA,
    DatabaseSettings,
    MigrationTimeouts,
    create_database_engine,
)

if context.is_offline_mode():
    raise RuntimeError("Offline SQL generation has not been configured")

settings = DatabaseSettings.from_environment()
if settings is None:
    raise RuntimeError("Database settings are required for migrations")

engine = create_database_engine(settings, migration_timeouts=MigrationTimeouts.from_environment())
try:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=metadata,
            version_table_schema=VERSION_SCHEMA,
        )
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
