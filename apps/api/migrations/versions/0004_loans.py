"""Loan history and operation-specific permissions."""

from alembic import op

revision = "0004_loans"
down_revision = "0003_assets"
branch_labels = None
depends_on = None

OLD = """ CHECK (
    (action IN ('auth.login_succeeded','auth.logout','auth.password_changed','auth.password_change_failed')
      AND target_type='user' AND actor_id IS NOT NULL AND target_id IS NOT NULL AND actor_id=target_id)
    OR (action='auth.bootstrap_admin' AND target_type='user' AND actor_id IS NULL AND target_id IS NOT NULL)
    OR (action IN ('auth.login_failed','auth.login_limited') AND target_type='unknown'
      AND actor_id IS NULL AND target_id IS NULL)
    OR (action IN ('asset.created','asset.updated') AND target_type='asset'
      AND actor_id IS NOT NULL AND target_id IS NOT NULL))"""
NEW = OLD.replace(
    "'asset.created','asset.updated'",
    "'asset.created','asset.updated','asset.checked_out','asset.returned','asset.maintenance_started','asset.maintenance_ended','asset.retired'",
)


def audit_constraint(check: str) -> None:
    op.execute(
        "ALTER TABLE asset_registry.audit_logs DROP CONSTRAINT audit_logs_operation, ADD CONSTRAINT audit_logs_operation"
        + check
    )


def upgrade() -> None:
    op.execute(
        "LOCK TABLE asset_registry.assets,asset_registry.audit_logs IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""DO $$ BEGIN
    IF EXISTS (SELECT FROM asset_registry.assets WHERE status='ON_LOAN'
       OR (status='MAINTENANCE' AND version=9007199254740991)) THEN
       RAISE EXCEPTION 'Incompatible asset state';
    END IF; END $$""")
    audit_constraint(OLD)
    audit_constraint(NEW)
    op.execute("""CREATE TABLE asset_registry.loans (
    id uuid PRIMARY KEY CHECK(uuid_extract_version(id) IS NOT DISTINCT FROM 4),
    asset_id uuid NOT NULL REFERENCES asset_registry.assets(id) ON DELETE RESTRICT,
    borrower_id uuid NOT NULL REFERENCES asset_registry.users(id) ON DELETE RESTRICT,
    checked_out_by uuid NOT NULL REFERENCES asset_registry.users(id) ON DELETE RESTRICT,
    checked_out_at timestamptz NOT NULL,
    returned_by uuid REFERENCES asset_registry.users(id) ON DELETE RESTRICT,
    returned_at timestamptz,
    CHECK ((returned_by IS NULL) = (returned_at IS NULL)),
    CHECK (returned_at >= checked_out_at))""")
    op.execute(
        "CREATE UNIQUE INDEX loans_active ON asset_registry.loans(asset_id) WHERE returned_at IS NULL"
    )
    op.execute("CREATE INDEX loans_history ON asset_registry.loans(checked_out_at DESC,id DESC)")
    op.execute(
        "CREATE INDEX loans_owner ON asset_registry.loans(borrower_id,checked_out_at DESC,id DESC)"
    )
    op.execute("GRANT UPDATE(status) ON asset_registry.assets TO asset_app")
    op.execute("""GRANT SELECT, INSERT(id,asset_id,borrower_id,checked_out_by,checked_out_at),
        UPDATE(returned_by,returned_at) ON asset_registry.loans TO asset_app""")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE asset_registry.assets,asset_registry.audit_logs,asset_registry.loans IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""DO $$ BEGIN
    IF EXISTS (SELECT FROM asset_registry.loans) OR EXISTS (
        SELECT FROM asset_registry.assets WHERE status='ON_LOAN') THEN
       RAISE EXCEPTION 'Loan data exists';
    END IF; END $$""")
    audit_constraint(OLD)
    op.execute("REVOKE UPDATE(status) ON asset_registry.assets FROM asset_app")
    op.drop_table("loans", schema="asset_registry")
