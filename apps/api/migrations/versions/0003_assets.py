"""Assets and paired audit constraints."""

from alembic import op

revision = "0003_assets"
down_revision = "0002_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE asset_registry.audit_logs
    DROP CONSTRAINT audit_logs_action_allowed, DROP CONSTRAINT audit_logs_target_allowed,
    ADD CONSTRAINT audit_logs_operation CHECK (
    (action IN ('auth.login_succeeded','auth.logout','auth.password_changed','auth.password_change_failed')
      AND target_type='user' AND actor_id IS NOT NULL AND target_id IS NOT NULL AND actor_id=target_id)
    OR (action='auth.bootstrap_admin' AND target_type='user' AND actor_id IS NULL AND target_id IS NOT NULL)
    OR (action IN ('auth.login_failed','auth.login_limited') AND target_type='unknown'
      AND actor_id IS NULL AND target_id IS NULL)
    OR (action IN ('asset.created','asset.updated') AND target_type='asset'
      AND actor_id IS NOT NULL AND target_id IS NOT NULL))""")
    op.execute("""CREATE TABLE asset_registry.assets (
      id uuid PRIMARY KEY, asset_code varchar(40) COLLATE "C" NOT NULL,
      name varchar(120) NOT NULL, category varchar(80) NOT NULL,
      manufacturer varchar(120), model varchar(120), serial_number varchar(120),
      status text NOT NULL DEFAULT 'AVAILABLE', notes varchar(2000),
      version bigint NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
      updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
      CONSTRAINT assets_asset_code_unique UNIQUE(asset_code),
      CONSTRAINT assets_code_check CHECK(asset_code ~ '^[A-Z0-9_-]{1,40}$'),
      CONSTRAINT assets_name_check CHECK(btrim(name) <> ''),
      CONSTRAINT assets_category_check CHECK(btrim(category) <> ''),
      CONSTRAINT assets_status_check CHECK(status IN ('AVAILABLE','ON_LOAN','MAINTENANCE','RETIRED')),
      CONSTRAINT assets_version_check CHECK(version BETWEEN 1 AND 9007199254740991)
    )""")
    op.execute(
        "CREATE INDEX assets_category_code ON asset_registry.assets(category, asset_code, id)"
    )
    op.execute("""GRANT SELECT,
      INSERT(id, asset_code, name, category, manufacturer, model, serial_number, notes),
      UPDATE(name, category, manufacturer, model, serial_number, notes, version, updated_at)
      ON asset_registry.assets TO asset_app""")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE asset_registry.assets, asset_registry.audit_logs IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT FROM asset_registry.assets) OR
         EXISTS (SELECT FROM asset_registry.audit_logs WHERE target_type='asset') THEN
        RAISE EXCEPTION 'Asset data exists; use an approved restore or forward migration';
      END IF;
    END $$""")
    op.execute("""ALTER TABLE asset_registry.audit_logs DROP CONSTRAINT audit_logs_operation,
      ADD CONSTRAINT audit_logs_action_allowed CHECK (action IN (
        'auth.login_succeeded', 'auth.login_failed', 'auth.login_limited', 'auth.logout',
        'auth.password_changed', 'auth.password_change_failed', 'auth.bootstrap_admin')),
      ADD CONSTRAINT audit_logs_target_allowed CHECK (target_type IN ('user', 'unknown'))""")
    op.drop_table("assets", schema="asset_registry")
