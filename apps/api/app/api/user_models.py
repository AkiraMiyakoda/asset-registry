"""Management boundary. Never expose the authentication snapshot as a response."""

import unicodedata
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    UUID4,
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    WithJsonSchema,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.api.asset_models import Page, PageQuery
from app.api.common import Input, responses
from app.auth.security import normalize_email, normalize_name, validate_password
from app.auth.service import TERMINAL_VERSION as H

UserRole = Literal["ADMIN", "MEMBER"]
Email = Annotated[
    str,
    AfterValidator(normalize_email),
    WithJsonSchema(
        {
            "type": "string",
            "format": "email",
            "maxLength": 254,
            "description": "Trim and lowercase. ASCII conversion also limited to 254 characters.",
        }
    ),
]
Name = Annotated[
    str,
    AfterValidator(normalize_name),
    WithJsonSchema(
        {
            "type": "string",
            "minLength": 1,
            "maxLength": 80,
            "description": "Trimmed length; no control characters.",
        }
    ),
]


class UserQuery(PageQuery):
    q: str | SkipJsonSchema[None] = Field(
        default_factory=lambda: None,
        description="Literal case-insensitive substring of display name or email. Trimmed length 1–254. Omit unused filters; duplicate and unknown keys are rejected.",
    )
    role: UserRole | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    is_active: Literal["true", "false"] | SkipJsonSchema[None] = Field(default_factory=lambda: None)

    @field_validator("q")
    @classmethod
    def search(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 254 or any(unicodedata.category(c) == "Cc" for c in value):
            raise ValueError("Invalid query")
        return value


def management_responses(*statuses: int, conflicts: str = ""):
    """Expose the business codes through the existing ErrorBody and Retry-After headers."""
    forbidden = "FORBIDDEN / PASSWORD_CHANGE_REQUIRED"
    if 415 in statuses:
        forbidden += " / ORIGIN_REJECTED / CSRF_INVALID"
    descriptions = {
        401: "UNAUTHENTICATED",
        403: forbidden,
        404: "NOT_FOUND",
        409: conflicts,
        415: "UNSUPPORTED_MEDIA_TYPE",
        422: "VALIDATION_ERROR",
        429: "RATE_LIMITED",
        500: "INTERNAL_ERROR",
        503: "AUTH_UNAVAILABLE / SERVICE_UNAVAILABLE",
    }
    result = responses(*statuses)
    for code, response in result.items():
        response["description"] = descriptions[code]
    return result


class UserRow(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: UserRole
    is_active: bool


class UserPage(Page[UserRow]):
    """One filtered snapshot, including the total even when the page is empty."""


class UserDetail(UserRow):
    """ADMIN only. Refresh before writing. Never infer authorization from issuance capacity."""

    edit_token: UUID4 = Field(
        description="Supply this value on the next edit or reset. Refetch on conflict."
    )
    created_at: datetime
    updated_at: datetime
    must_change_password: bool
    terminal_on_disable: bool = Field(
        description="Disabling would irreversibly terminate authentication."
    )
    temporary_issue: Literal["available", "last", "blocked"] = Field(
        description="Issuance capacity only. last requires confirm_last_temporary; blocked precludes issuance."
    )
    disable_blocks_reactivation: bool = Field(
        description="Disabling would leave insufficient versions for reactivation."
    )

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


Temporary = Annotated[
    SecretStr,
    AfterValidator(password),
    WithJsonSchema(
        {
            "type": "string",
            "format": "password",
            "writeOnly": True,
            "minLength": 12,
            "maxLength": 128,
            "description": "One-time handover outside the service. No trimming or normalization.",
        }
    ),
]


class UserCreate(Input):
    """Creates an active account with a 24-hour temporary credential. No password is returned."""

    email: Email
    display_name: Name
    role: UserRole
    initial_password: Temporary


class Edited(Input):
    edit_token: UUID4 = Field(
        description="UUIDv4 from the latest detail. Required even on a no-op. Stale values return 409."
    )

    @field_validator("edit_token", mode="before")
    @classmethod
    def parse_token(cls, value: object) -> UUID:
        if not isinstance(value, str):
            raise ValueError("Expected UUID string")
        token = UUID(value)
        if str(token) != value.lower():
            raise ValueError("Expected canonical UUID")
        return token


def reset_schema(schema: dict[str, Any]) -> None:
    schema["properties"]["confirm_last_temporary"] = {
        "type": "boolean",
        "const": True,
        "description": "Required only for the last issue. Omit otherwise.",
    }


class Reset(Edited):
    """Active non-self only. Refetch detail on conflict; never replay automatically."""

    model_config = ConfigDict(json_schema_extra=reset_schema)
    temporary_password: Temporary
    confirm_last_temporary: bool = False

    @model_validator(mode="after")
    def explicit_confirmation(self) -> Self:
        if "confirm_last_temporary" in self.model_fields_set and not self.confirm_last_temporary:
            raise ValueError("Invalid confirmation")
        return self


def patch_schema(schema: dict[str, Any]) -> None:
    """Publish the exact alternatives enforced by exclusive(), including omitted keys."""
    fields = schema.pop("properties")
    schema.pop("required")
    schema.pop("additionalProperties")

    def branch(title: str, *keys: str, active: bool | None = None, confirmation: str | None = None):
        props = {"edit_token": fields["edit_token"]}
        for key in keys:
            # Optional in the shared validator, mandatory and non-null in this variant.
            props[key] = next(option for option in fields[key]["anyOf"] if option["type"] != "null")
        if active is not None:
            props["is_active"] = {"type": "boolean", "const": active}
        required = list(props)
        if confirmation:
            props[confirmation] = {"type": "boolean", "const": True}
        return {
            "title": title,
            "type": "object",
            "properties": props,
            "additionalProperties": False,
            "required": required,
        }

    schema["oneOf"] = [
        branch("Rename", "display_name"),
        branch("Change email", "email"),
        branch("Change profile", "display_name", "email"),
        branch("Change role", "role"),
        branch("Disable", active=False, confirmation="confirm_terminal"),
        branch(
            "Reactivate as MEMBER",
            "temporary_password",
            active=True,
            confirmation="confirm_last_temporary",
        ),
    ]


class UserPatch(Edited):
    """One intent only. Omit unused fields and confirmations. Require true for terminal disable or last temporary issuance only."""

    model_config = ConfigDict(json_schema_extra=patch_schema)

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
