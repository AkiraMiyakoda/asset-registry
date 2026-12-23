#!/bin/sh
set -eu

# These values are used only by the bootstrap psql process on a fresh volume.
APP_PASSWORD=$(cat /run/secrets/db_app_password)
MIGRATION_PASSWORD=$(cat /run/secrets/db_migration_password)
test -n "$APP_PASSWORD"
test -n "$MIGRATION_PASSWORD"
export APP_PASSWORD MIGRATION_PASSWORD

psql --no-psqlrc -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
SET log_min_error_statement = 'panic';
\getenv app_password APP_PASSWORD
\getenv migration_password MIGRATION_PASSWORD
\getenv db_name POSTGRES_DB

BEGIN;
CREATE ROLE asset_app LOGIN PASSWORD :'app_password';
CREATE ROLE asset_migrator LOGIN PASSWORD :'migration_password';

REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO asset_app, asset_migrator;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA asset_registry AUTHORIZATION asset_migrator;
CREATE SCHEMA migration AUTHORIZATION asset_migrator;
GRANT USAGE ON SCHEMA asset_registry, migration TO asset_app;

ALTER DEFAULT PRIVILEGES FOR ROLE asset_migrator IN SCHEMA migration
    GRANT SELECT ON TABLES TO asset_app;
ALTER DATABASE :"db_name" SET timezone TO 'UTC';
COMMIT;
SQL
