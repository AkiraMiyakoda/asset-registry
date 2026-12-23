from __future__ import annotations

from os import environ
from pathlib import Path

from alembic.config import Config
from pydantic import BaseModel, Field
from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

VERSION_SCHEMA = "migration"
ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


class Base(DeclarativeBase):
    pass


class DatabaseSettings(BaseModel):
    host: str
    password_file: Path
    user: str
    name: str
    port: int = 5432

    @classmethod
    def from_environment(cls) -> DatabaseSettings | None:
        if "DB_HOST" not in environ:
            return None
        return cls.model_validate(
            {
                "host": environ["DB_HOST"],
                "password_file": environ.get("DB_PASSWORD_FILE"),
                "user": environ.get("DB_USER"),
                "name": environ.get("DB_NAME"),
                "port": environ.get("DB_PORT", "5432"),
            }
        )


class MigrationTimeouts(BaseModel):
    statement_timeout_ms: int = Field(default=300_000, gt=0, le=2_147_483_647)
    lock_timeout_ms: int = Field(default=5_000, gt=0, le=2_147_483_647)

    @classmethod
    def from_environment(cls) -> MigrationTimeouts:
        return cls.model_validate(
            {
                field: environ[key]
                for field, key in (
                    ("statement_timeout_ms", "MIGRATION_STATEMENT_TIMEOUT_MS"),
                    ("lock_timeout_ms", "MIGRATION_LOCK_TIMEOUT_MS"),
                )
                if key in environ
            }
        )


def create_database_engine(
    settings: DatabaseSettings,
    *,
    migration_timeouts: MigrationTimeouts | None = None,
    readiness: bool = False,
) -> Engine:
    password = settings.password_file.read_text(encoding="utf-8").rstrip("\r\n")
    if not password:
        raise ValueError("Database password file is empty")
    url = URL.create(
        "postgresql+psycopg",
        username=settings.user,
        password=password,
        host=settings.host,
        port=settings.port,
        database=settings.name,
    )
    options = "-c timezone=UTC -c search_path=asset_registry"
    if migration_timeouts is None:
        options += " -c statement_timeout=2000"
    else:
        options += f" -c statement_timeout={migration_timeouts.statement_timeout_ms}"
        options += f" -c lock_timeout={migration_timeouts.lock_timeout_ms}"

    connect_args = {"connect_timeout": 2, "options": options}
    if readiness:
        connect_args["application_name"] = "asset_registry_readiness"
        return create_engine(
            url, connect_args=connect_args, poolclass=NullPool, hide_parameters=True
        )
    return create_engine(
        url, connect_args=connect_args, pool_pre_ping=True, pool_timeout=2, hide_parameters=True
    )


def alembic_config() -> Config:
    return Config(ALEMBIC_INI)
