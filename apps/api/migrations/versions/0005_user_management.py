"""Preserve historical identities and grant only the user-management columns."""

from hashlib import sha256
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
            text("""SELECT count(*)=2 AND bool_and(convalidated AND conenforced)
                   AND count(DISTINCT pg_get_constraintdef(oid))=1
                   FROM pg_constraint WHERE conrelid=to_regclass(:relation)
                   AND conname IN (:name,'m305_expected') AND contype='c'"""),
            dict(relation="asset_registry." + table, name=name),
        ):
            raise RuntimeError("Unexpected source constraint: " + name)
        op.execute(
            prefix
            + " DROP CONSTRAINT m305_expected, DROP CONSTRAINT "
            + name
            + ", ADD CONSTRAINT "
            + name
            + " "
            + dest
        )


# 0002–0004 runtime matrix. "*" means table-level access, not a union
# of current column grants (future columns must not inherit that access).
ACCESS = {
    "users": ("*", "", "password_hash auth_version updated_at", False),
    "sessions": ("*", "*", "revoked_at", False),
    "assets": (
        "*",
        "id asset_code name category manufacturer model serial_number notes",
        "name category manufacturer model serial_number notes version updated_at status",
        False,
    ),
    "loans": (
        "*",
        "id asset_id borrower_id checked_out_by checked_out_at",
        "returned_by returned_at",
        False,
    ),
    "audit_logs": ("", "*", "", False),
    "login_limits": ("*", "*", "*", True),
}


def verify(up: bool) -> None:
    db = op.get_bind()
    if db.scalar(
        text("""SELECT NOT has_schema_privilege('asset_app','asset_registry','USAGE')
       OR has_schema_privilege('asset_app','asset_registry','CREATE')
       OR pg_has_role('asset_app','asset_migrator','MEMBER')""")
    ):
        raise RuntimeError("Unexpected runtime schema or owner privileges")
    for table, (read, create, change, delete) in ACCESS.items():
        relation = "asset_registry." + table
        if not db.scalar(
            text("""SELECT relowner='asset_migrator'::regrole AND relkind='r'
            FROM pg_class WHERE oid=to_regclass(:rel)"""),
            dict(rel=relation),
        ):
            raise RuntimeError("Unexpected relation owner: " + table)
        for privilege, spec in (
            ("SELECT", read),
            ("INSERT", create),
            ("UPDATE", change),
            ("DELETE", "*" if delete else ""),
            ("TRUNCATE", ""),
            ("TRIGGER", ""),
            ("REFERENCES", ""),
            ("MAINTAIN", ""),
        ):
            params = dict(rel=relation, priv=privilege)
            whole, grantable = db.execute(
                text("""SELECT
                has_table_privilege('asset_app',to_regclass(:rel),:priv),
                has_table_privilege('asset_app',to_regclass(:rel),:priv || ' WITH GRANT OPTION')"""),
                params,
            ).one()
            if whole != (spec == "*") or grantable:
                raise RuntimeError(f"Unexpected {table} table privilege: {privilege}")
            if privilege not in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
                continue
            expected = set(spec.split())
            if table == "users" and up:
                if privilege == "INSERT":
                    expected.update(INSERT.split(","))
                if privilege == "UPDATE":
                    expected.update(UPDATE.split(","))
            for column, permitted, delegate in db.execute(
                text("""SELECT attname,
                has_column_privilege('asset_app',attrelid,attnum,:priv),
                has_column_privilege('asset_app',attrelid,attnum,:priv || ' WITH GRANT OPTION')
                FROM pg_attribute WHERE attrelid=to_regclass(:rel) AND attnum>0 AND NOT attisdropped"""),
                params,
            ):
                if permitted != (whole or column in expected) or delegate:
                    raise RuntimeError(f"Unexpected {table} column privilege: {privilege}")
                expected.discard(column)
            if expected - {"*"}:
                raise RuntimeError("Missing required column: " + table)


def history():
    # Binary COPY preserves field boundaries, nulls, timestamp precision and bytea.
    # Keep only a fixed-size digest and count per ordered stream in this process.
    db = op.get_bind()
    evidence: dict[str, object] = {}
    for table in ACCESS:
        projection = (
            "*"
            if table != "users"
            else "id,email,display_name,role,password_hash,is_active,auth_version,created_at,updated_at"
        )
        order = "scope,subject_key" if table == "login_limits" else "id"
        query = f"COPY (SELECT {projection} FROM asset_registry.{table} ORDER BY {order}) TO STDOUT (FORMAT BINARY)"
        digest = sha256()
        driver = db.connection.driver_connection
        if driver is None:
            raise RuntimeError("Missing migration connection")
        with driver.cursor() as cur, cur.copy(query) as stream:
            for chunk in stream:
                digest.update(chunk)
        evidence[table] = (
            db.scalar(text("SELECT count(*) FROM asset_registry." + table)),
            digest.digest(),
        )
    evidence["revision"] = tuple(
        db.scalars(text("SELECT version_num FROM migration.alembic_version ORDER BY version_num"))
    )
    evidence["references"] = tuple(
        db.execute(
            text("""SELECT oid,convalidated,pg_get_constraintdef(oid) FROM pg_constraint
        WHERE connamespace='asset_registry'::regnamespace AND contype='f' ORDER BY oid""")
        ).all()
    )
    return evidence


def verify_version():
    db = op.get_bind()
    if db.scalar(
        text("""SELECT EXISTS(SELECT FROM asset_registry.users
       WHERE auth_version IS NULL OR auth_version<=0 OR auth_version>=9223372036854775807)""")
    ):
        raise RuntimeError("Invalid historical authentication version")
    if not db.scalar(
        text("""SELECT convalidated AND conenforced AND contype='c'
        AND pg_get_expr(conbin,conrelid)='(auth_version > 0)'
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid=conrelid AND attname='auth_version'
           AND attnotnull AND atttypid='bigint'::regtype)
        FROM pg_constraint WHERE conrelid='asset_registry.users'::regclass
        AND conname='users_version_positive'""")
    ):
        raise RuntimeError("Unexpected users_version_positive definition or validation state")


def protect() -> None:
    op.execute(LOCK)
    verify_version()
    op.execute("""DO $$ BEGIN
    IF (EXISTS (SELECT FROM asset_registry.users) AND NOT EXISTS(
        SELECT FROM asset_registry.users WHERE role='ADMIN' AND is_active)) THEN
        RAISE EXCEPTION 'Administrator maintenance required';
    END IF; END $$""")


def upgrade() -> None:
    protect()
    verify(False)
    before = history()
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
    verify_version()
    after = history()
    for name, value in before.items():
        if after[name] != value:
            raise RuntimeError("Historical data mismatch: " + name)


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
