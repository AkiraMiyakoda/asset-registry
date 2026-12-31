"""SQLAlchemy metadata for the authentication migration and schema evolution."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.persistence.database import Base

metadata = Base.metadata
SCHEMA = "asset_registry"


def timestamp(name: str, *, nullable: bool = False):
    return Column(name, DateTime(timezone=True), nullable=nullable)


users = Table(
    "users",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("email", String(254, collation="C"), unique=True, nullable=False),
    Column("display_name", String(80), nullable=False),
    Column("role", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("is_active", Boolean, nullable=False),
    Column("auth_version", BigInteger, nullable=False, server_default="1"),
    Column("edit_token", Uuid, nullable=False),
    Column("must_change_password", Boolean, nullable=False, server_default=text("false")),
    timestamp("temporary_expires_at", nullable=True),
    CheckConstraint(
        "must_change_password = (temporary_expires_at IS NOT NULL)", name="users_temporary_pair"
    ),
    CheckConstraint(
        "uuid_extract_version(edit_token) IS NOT DISTINCT FROM 4", name="users_token_v4"
    ),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint(
        "email = lower(email) AND email ~ '^[^[:space:]@]+@[^[:space:]@]+$' "
        "AND octet_length(email) = char_length(email)",
        name="users_email_format",
    ),
    CheckConstraint("display_name ~ '[^[:space:]]'", name="users_name_not_blank"),
    CheckConstraint("role IN ('ADMIN','MEMBER')", name="users_role_allowed"),
    CheckConstraint("length(password_hash) > 0", name="users_hash_not_empty"),
    CheckConstraint("auth_version > 0", name="users_version_positive"),
    schema=SCHEMA,
)
sessions = Table(
    "sessions",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("user_id", Uuid, ForeignKey(users.c.id, ondelete="RESTRICT"), nullable=False),
    Column("token_digest", LargeBinary, unique=True, nullable=False),
    Column("auth_version", BigInteger, nullable=False),
    timestamp("created_at"),
    timestamp("expires_at"),
    timestamp("revoked_at", nullable=True),
    CheckConstraint("length(token_digest) = 32", name="sessions_digest_length"),
    CheckConstraint("auth_version > 0", name="sessions_version_positive"),
    CheckConstraint(
        "expires_at > created_at AND (revoked_at IS NULL OR revoked_at >= created_at)",
        name="sessions_time_order",
    ),
    schema=SCHEMA,
)
Index("sessions_active_user", sessions.c.user_id, postgresql_where=sessions.c.revoked_at.is_(None))
Index("sessions_expiry", sessions.c.expires_at)
Index(
    "sessions_revocation",
    sessions.c.revoked_at,
    postgresql_where=sessions.c.revoked_at.is_not(None),
)

login_limits = Table(
    "login_limits",
    metadata,
    Column("scope", Text, primary_key=True),
    Column("subject_key", LargeBinary, primary_key=True),
    timestamp("window_start"),
    Column("attempts", Integer, nullable=False),
    timestamp("expires_at"),
    CheckConstraint(
        "scope IN ('login_account','login_source','change_account','change_source','global','management_account','management_source')",
        name="login_limits_scope_allowed",
    ),
    CheckConstraint("length(subject_key) = 32", name="login_limits_key_length"),
    CheckConstraint("attempts >= 0", name="login_limits_attempts_nonnegative"),
    CheckConstraint("expires_at > window_start", name="login_limits_time_order"),
    schema=SCHEMA,
)
Index("login_limits_expiry", login_limits.c.expires_at)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("actor_id", Uuid, ForeignKey(users.c.id, ondelete="RESTRICT")),
    Column("action", Text, nullable=False),
    Column("target_type", Text, nullable=False),
    Column("target_id", Uuid),
    Column("details", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("request_id", Uuid, nullable=False),
    timestamp("occurred_at"),
    CheckConstraint(
        """(action IN ('auth.login_succeeded','auth.logout','auth.password_changed','auth.password_change_failed')
      AND target_type='user' AND actor_id IS NOT NULL AND target_id IS NOT NULL AND actor_id=target_id)
    OR (action='auth.bootstrap_admin' AND target_type='user' AND actor_id IS NULL AND target_id IS NOT NULL)
    OR (action IN ('auth.login_failed','auth.login_limited') AND target_type='unknown'
      AND actor_id IS NULL AND target_id IS NULL)
    OR (action IN ('asset.created','asset.updated','asset.checked_out','asset.returned','asset.maintenance_started','asset.maintenance_ended','asset.retired') AND target_type='asset'
      AND actor_id IS NOT NULL AND target_id IS NOT NULL)
    OR (action IN ('user.created','user.updated','user.promoted','user.demoted','user.disabled','user.reactivated','user.password_reset')
      AND target_type='user' AND actor_id IS NOT NULL AND target_id IS NOT NULL)""",
        name="audit_logs_operation",
    ),
    CheckConstraint("jsonb_typeof(details) = 'object'", name="audit_logs_details_object"),
    schema=SCHEMA,
)
Index("audit_logs_time", audit_logs.c.occurred_at.desc(), audit_logs.c.id.desc())
Index("audit_logs_actor", audit_logs.c.actor_id, audit_logs.c.occurred_at.desc())
Index("audit_logs_request", audit_logs.c.request_id)
