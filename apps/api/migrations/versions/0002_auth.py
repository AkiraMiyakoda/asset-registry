"""Create the authentication stores and restrict the runtime role."""

from alembic import op

revision = "0002_auth"
down_revision = "0001"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE asset_registry.users (
      id uuid PRIMARY KEY, email varchar(254) COLLATE "C" NOT NULL UNIQUE,
      display_name varchar(80) NOT NULL, role text NOT NULL, password_hash text NOT NULL,
      is_active boolean NOT NULL, auth_version bigint NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
      CONSTRAINT users_email_format CHECK (
        email = lower(email) AND email ~ '^[^[:space:]@]+@[^[:space:]@]+$'
        AND octet_length(email) = char_length(email)),
      CONSTRAINT users_name_not_blank CHECK (display_name ~ '[^[:space:]]'),
      CONSTRAINT users_role_allowed CHECK (role IN ('ADMIN', 'MEMBER')),
      CONSTRAINT users_hash_not_empty CHECK (length(password_hash) > 0),
      CONSTRAINT users_version_positive CHECK (auth_version > 0)
    )""",
    """CREATE TABLE asset_registry.sessions (
      id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES asset_registry.users(id) ON DELETE RESTRICT,
      token_digest bytea NOT NULL UNIQUE, auth_version bigint NOT NULL,
      created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL, revoked_at timestamptz,
      CONSTRAINT sessions_digest_length CHECK (length(token_digest) = 32),
      CONSTRAINT sessions_version_positive CHECK (auth_version > 0),
      CONSTRAINT sessions_time_order CHECK (
        expires_at > created_at AND (revoked_at IS NULL OR revoked_at >= created_at))
    )""",
    "CREATE INDEX sessions_active_user ON asset_registry.sessions (user_id) WHERE revoked_at IS NULL",
    "CREATE INDEX sessions_expiry ON asset_registry.sessions (expires_at)",
    "CREATE INDEX sessions_revocation ON asset_registry.sessions (revoked_at) WHERE revoked_at IS NOT NULL",
    """CREATE TABLE asset_registry.login_limits (
      scope text NOT NULL, subject_key bytea NOT NULL, window_start timestamptz NOT NULL,
      attempts integer NOT NULL, expires_at timestamptz NOT NULL, PRIMARY KEY (scope, subject_key),
      CONSTRAINT login_limits_scope_allowed CHECK (
        scope IN ('login_account', 'login_source', 'change_account', 'change_source', 'global')),
      CONSTRAINT login_limits_key_length CHECK (length(subject_key) = 32),
      CONSTRAINT login_limits_attempts_nonnegative CHECK (attempts >= 0),
      CONSTRAINT login_limits_time_order CHECK (expires_at > window_start)
    )""",
    "CREATE INDEX login_limits_expiry ON asset_registry.login_limits (expires_at)",
    """INSERT INTO asset_registry.login_limits VALUES
       ('global', decode(repeat('00', 32), 'hex'), CURRENT_TIMESTAMP, 0,
       CURRENT_TIMESTAMP + interval '1 minute')""",
    """CREATE TABLE asset_registry.audit_logs (
      id uuid PRIMARY KEY, actor_id uuid REFERENCES asset_registry.users(id) ON DELETE RESTRICT,
      action text NOT NULL, target_type text NOT NULL, target_id uuid,
      details jsonb NOT NULL DEFAULT '{}', request_id uuid NOT NULL, occurred_at timestamptz NOT NULL,
      CONSTRAINT audit_logs_action_allowed CHECK (action IN (
        'auth.login_succeeded', 'auth.login_failed', 'auth.login_limited', 'auth.logout',
        'auth.password_changed', 'auth.password_change_failed', 'auth.bootstrap_admin')),
      CONSTRAINT audit_logs_target_allowed CHECK (target_type IN ('user', 'unknown')),
      CONSTRAINT audit_logs_details_object CHECK (jsonb_typeof(details) = 'object')
    )""",
    "CREATE INDEX audit_logs_time ON asset_registry.audit_logs (occurred_at DESC, id DESC)",
    "CREATE INDEX audit_logs_actor ON asset_registry.audit_logs (actor_id, occurred_at DESC)",
    "CREATE INDEX audit_logs_request ON asset_registry.audit_logs (request_id)",
    "GRANT SELECT ON asset_registry.users TO asset_app",
    "GRANT UPDATE (password_hash, auth_version, updated_at) ON asset_registry.users TO asset_app",
    "GRANT SELECT, INSERT ON asset_registry.sessions TO asset_app",
    "GRANT UPDATE (revoked_at) ON asset_registry.sessions TO asset_app",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON asset_registry.login_limits TO asset_app",
    "GRANT INSERT ON asset_registry.audit_logs TO asset_app",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM asset_registry.users) OR
           EXISTS (SELECT 1 FROM asset_registry.audit_logs) THEN
            RAISE EXCEPTION 'Authentication data exists; use an approved restore or forward migration';
        END IF;
    END $$""")
    for name in ("audit_logs", "login_limits", "sessions", "users"):
        op.drop_table(name, schema="asset_registry")
