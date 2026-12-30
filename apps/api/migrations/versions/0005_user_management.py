"""Preserve historical identities and grant only the user-management columns."""

from importlib import import_module

from alembic import op
from sqlalchemy import text

revision = "0005_user_management"
down_revision = "0004_loans"
branch_labels = None
depends_on = None

LOCK = """LOCK TABLE asset_registry.assets, asset_registry.audit_logs,
asset_registry.login_limits, asset_registry.loans, asset_registry.sessions,
asset_registry.users IN ACCESS EXCLUSIVE MODE"""
OLD_LOG = import_module("migrations.versions.0004_loans").NEW
NEW_LOG = (
    OLD_LOG[:-1]
    + """ OR (action IN (
'user.created','user.updated','user.promoted','user.demoted','user.disabled',
'user.reactivated','user.password_reset') AND target_type='user'
AND actor_id IS NOT NULL AND target_id IS NOT NULL))"""
)
OLD_SCOPE = (
    "CHECK (scope IN ('login_account','login_source','change_account','change_source','global'))"
)
NEW_SCOPE = OLD_SCOPE[:-2] + ",'management_account','management_source'))"
INSERT = "id,email,display_name,role,password_hash,is_active,created_at,updated_at,edit_token,must_change_password,temporary_expires_at"
UPDATE = "email,display_name,role,is_active,edit_token,must_change_password,temporary_expires_at"


def constraints(up: bool) -> None:
    conn = op.get_bind()
    for table, name, old, new in (
        ("audit_logs", "audit_logs_operation", OLD_LOG, NEW_LOG),
        ("login_limits", "login_limits_scope_allowed", OLD_SCOPE, NEW_SCOPE),
    ):
        # Compare PostgreSQL's normalized expressions without guessing the spelling of casts.
        source, dest = (old, new) if up else (new, old)
        prefix = "ALTER TABLE asset_registry." + table
        op.execute(prefix + " ADD CONSTRAINT m305_expected " + source)
        if not conn.scalar(
            text("""SELECT count(*)=2 AND bool_and(convalidated)
                   AND count(DISTINCT pg_get_constraintdef(oid))=1
                   FROM pg_constraint WHERE conrelid=to_regclass(:relation)
                   AND conname IN (:name,'m305_expected') AND contype='c'"""),
            dict(relation="asset_registry." + table, name=name),
        ):
            raise RuntimeError("Unexpected source constraint")
        op.execute(
            prefix
            + " DROP CONSTRAINT m305_expected, DROP CONSTRAINT "
            + name
            + ", ADD CONSTRAINT "
            + name
            + " "
            + dest
        )


def verify(up: bool) -> None:
    conn = op.get_bind()
    previous = {"password_hash", "auth_version", "updated_at"}
    for privilege, columns in (
        ("INSERT", set(INSERT.split(","))),
        ("UPDATE", set(UPDATE.split(","))),
    ):
        allowed = (columns if up else set()) | (previous if privilege == "UPDATE" else set())
        actual = set(
            conn.scalars(
                text("""SELECT attname FROM pg_attribute
        WHERE attrelid='asset_registry.users'::regclass AND attnum>0 AND NOT attisdropped
        AND has_column_privilege('asset_app',attrelid,attnum,:op)"""),
                {"op": privilege},
            )
        )
        if allowed != actual:
            raise RuntimeError("Unexpected user column privileges")


def protect() -> None:
    op.execute(LOCK)
    op.execute("""DO $$ BEGIN
    IF EXISTS (SELECT FROM asset_registry.users WHERE auth_version=9223372036854775807)
    OR (EXISTS (SELECT FROM asset_registry.users) AND NOT EXISTS(
        SELECT FROM asset_registry.users WHERE role='ADMIN' AND is_active)) THEN
        RAISE EXCEPTION 'Administrator maintenance required';
    END IF; END $$""")


def upgrade() -> None:
    protect()
    verify(False)
    constraints(True)
    op.execute("""ALTER TABLE asset_registry.users
        ADD COLUMN edit_token uuid,
        ADD COLUMN must_change_password boolean NOT NULL DEFAULT false,
        ADD COLUMN temporary_expires_at timestamptz,
        ADD CONSTRAINT users_temporary_pair CHECK
        (must_change_password = (temporary_expires_at IS NOT NULL))""")
    op.execute("UPDATE asset_registry.users SET edit_token=gen_random_uuid()")
    op.execute("""ALTER TABLE asset_registry.users ALTER COLUMN edit_token SET NOT NULL,
      ADD CONSTRAINT users_token_v4 CHECK(uuid_extract_version(edit_token) IS NOT DISTINCT FROM 4)""")
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT FROM asset_registry.users GROUP BY edit_token HAVING count(*)>1)
      THEN RAISE EXCEPTION 'Duplicate initial tokens'; END IF; END $$""")
    op.execute(f"GRANT INSERT({INSERT}),UPDATE({UPDATE}) ON asset_registry.users TO asset_app")
    verify(True)


def downgrade() -> None:
    protect()
    verify(True)
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT FROM asset_registry.users WHERE must_change_password OR temporary_expires_at IS NOT NULL)
      OR EXISTS (SELECT FROM asset_registry.audit_logs WHERE action IN
          ('auth.password_changed','auth.bootstrap_admin') AND details ?| ARRAY['edit_token_before','edit_token_after'])
      THEN RAISE EXCEPTION 'Preserve management evidence'; END IF;
    END $$""")
    # Revalidation against both old CHECKs rejects incompatible actions and scopes.
    constraints(False)
    op.execute(f"REVOKE INSERT({INSERT}),UPDATE({UPDATE}) ON asset_registry.users FROM asset_app")
    op.execute("""ALTER TABLE asset_registry.users
        DROP COLUMN temporary_expires_at, DROP COLUMN must_change_password, DROP COLUMN edit_token""")
    verify(False)
