from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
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
