from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)

from app.persistence.database import Base

assets = Table(
    "assets",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column("asset_code", String(40, collation="C"), nullable=False),
    Column("name", String(120), nullable=False),
    Column("category", String(80), nullable=False),
    Column("manufacturer", String(120)),
    Column("model", String(120)),
    Column("serial_number", String(120)),
    Column("status", Text, nullable=False, server_default="AVAILABLE"),
    Column("notes", String(2000)),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("statement_timestamp()"),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("statement_timestamp()"),
    ),
    UniqueConstraint("asset_code", name="assets_asset_code_unique"),
    CheckConstraint("asset_code ~ '^[A-Z0-9_-]{1,40}$'", name="assets_code_check"),
    CheckConstraint("btrim(name) <> ''", name="assets_name_check"),
    CheckConstraint("btrim(category) <> ''", name="assets_category_check"),
    CheckConstraint(
        "status IN ('AVAILABLE','ON_LOAN','MAINTENANCE','RETIRED')", name="assets_status_check"
    ),
    CheckConstraint("version BETWEEN 1 AND 9007199254740991", name="assets_version_check"),
    Index("assets_category_code", "category", "asset_code", "id"),
    schema="asset_registry",
)

loans = Table(
    "loans",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "asset_id",
        Uuid,
        ForeignKey("asset_registry.assets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "borrower_id",
        Uuid,
        ForeignKey("asset_registry.users.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "checked_out_by",
        Uuid,
        ForeignKey("asset_registry.users.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("checked_out_at", DateTime(timezone=True), nullable=False),
    Column("returned_by", Uuid, ForeignKey("asset_registry.users.id", ondelete="RESTRICT")),
    Column("returned_at", DateTime(timezone=True)),
    CheckConstraint("uuid_extract_version(id) IS NOT DISTINCT FROM 4"),
    CheckConstraint("(returned_by IS NULL) = (returned_at IS NULL)"),
    CheckConstraint("returned_at >= checked_out_at"),
    Index("loans_active", "asset_id", unique=True, postgresql_where=text("returned_at IS NULL")),
    schema="asset_registry",
)
Index("loans_history", loans.c.checked_out_at.desc(), loans.c.id.desc())
Index("loans_owner", loans.c.borrower_id, loans.c.checked_out_at.desc(), loans.c.id.desc())
