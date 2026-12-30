"""Management boundary. Never expose the authentication snapshot as a response."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    UUID4,
    AfterValidator,
    BaseModel,
    SecretStr,
    field_validator,
    model_validator,
)

from app.api.asset_models import PageQuery
from app.api.common import Input
from app.auth.security import normalize_email, normalize_name, validate_password
from app.auth.service import TERMINAL_VERSION as H

UserRole = Literal["ADMIN", "MEMBER"]
Email = Annotated[str, AfterValidator(normalize_email)]
Name = Annotated[str, AfterValidator(normalize_name)]


class UserQuery(PageQuery):
    q: str | None = None
    role: UserRole | None = None
    is_active: Literal["true", "false"] | None = None

    @field_validator("q")
    @classmethod
    def search(cls, value: str) -> str:
        import unicodedata

        value = value.strip()
        if not 1 <= len(value) <= 254 or any(unicodedata.category(c) == "Cc" for c in value):
            raise ValueError("Invalid query")
        return value


class UserRow(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: UserRole
    is_active: bool


class UserDetail(UserRow):
    edit_token: UUID4
    created_at: datetime
    updated_at: datetime
    must_change_password: bool
    terminal_on_disable: bool
    temporary_issue: Literal["available", "last", "blocked"]
    disable_blocks_reactivation: bool

    @classmethod
    def project(cls, row) -> Self:
        version = row["auth_version"]
        return cls.model_validate(
            dict(
                row,
                terminal_on_disable=version == H - 1,
                temporary_issue="blocked"
                if version >= H - 2
                else "last"
                if version == H - 3
                else "available",
                disable_blocks_reactivation=version >= H - 3,
            )
        )


def password(value: SecretStr) -> SecretStr:
    raw = value.get_secret_value()
    validate_password(raw)
    raw.encode("utf-8")
    return value


Temporary = Annotated[SecretStr, AfterValidator(password)]


class UserCreate(Input):
    email: Email
    display_name: Name
    role: UserRole
    initial_password: Temporary


class Edited(Input):
    edit_token: UUID4

    @field_validator("edit_token", mode="before")
    @classmethod
    def parse_token(cls, value: object) -> UUID:
        if not isinstance(value, str):
            raise ValueError("Expected UUID string")
        token = UUID(value)
        if str(token) != value.lower():
            raise ValueError("Expected canonical UUID")
        return token


class Reset(Edited):
    temporary_password: Temporary
    confirm_last_temporary: bool = False

    @model_validator(mode="after")
    def explicit_confirmation(self) -> Self:
        if "confirm_last_temporary" in self.model_fields_set and not self.confirm_last_temporary:
            raise ValueError("Invalid confirmation")
        return self


class UserPatch(Edited):
    email: Email | None = None
    display_name: Name | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    temporary_password: Temporary | None = None
    confirm_terminal: bool = False
    confirm_last_temporary: bool = False

    @model_validator(mode="after")
    def exclusive(self) -> Self:
        keys = self.model_fields_set - {"edit_token"}
        if any(getattr(self, key) is None for key in keys):
            raise ValueError("Null field")
        if keys and keys <= {"display_name", "email"} or keys == {"role"}:
            return self
        if self.is_active is False and keys == (
            {"is_active", "confirm_terminal"} if self.confirm_terminal else {"is_active"}
        ):
            return self
        if self.is_active is True and keys == (
            {"is_active", "temporary_password", "confirm_last_temporary"}
            if self.confirm_last_temporary
            else {"is_active", "temporary_password"}
        ):
            return self
        raise ValueError("Invalid change")
