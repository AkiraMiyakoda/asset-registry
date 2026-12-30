"""Derive one management change from the protected target, before issuing DML."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from app.api.user_models import Reset, UserPatch
from app.auth.errors import Denied
from app.auth.service import TERMINAL_VERSION as H


@dataclass(frozen=True)
class Change:
    action: str
    values: dict[str, Any]
    details: dict[str, Any]
    revoke: bool = True


def next_token(previous: UUID) -> UUID:
    for _ in range(3):
        candidate = uuid4()
        if candidate != previous:
            return candidate
    raise RuntimeError("Unable to rotate edit token")


def check_issue(version: int, confirmed: bool) -> None:
    if version > H - 3:
        raise Denied(409, "AUTH_VERSION_LIMIT")
    if version == H - 3 and not confirmed:
        raise Denied(409, "CONFLICT")
    if version < H - 3 and confirmed:
        raise Denied(422, "VALIDATION_ERROR")


def plan(row, body: UserPatch | Reset, actor: UUID) -> Change | None:
    if row["edit_token"] != body.edit_token:
        raise Denied(409, "EDIT_TOKEN_CONFLICT")
    if row["id"] == actor and body.model_fields_set != {"edit_token", "display_name"}:
        raise Denied(403, "FORBIDDEN")
    version = row["auth_version"]
    active = row["is_active"]
    role = row["role"]
    if not 1 <= version <= H - (2 if row["must_change_password"] else 1):
        raise Denied(409, "AUTH_VERSION_LIMIT")
    if isinstance(body, Reset):
        if not active:
            raise Denied(409, "CONFLICT")
        check_issue(version, body.confirm_last_temporary)
        return Change("user.password_reset", {}, {})
    if body.is_active is not None:
        if active == body.is_active:
            raise Denied(409, "CONFLICT")
        flags = {"active_before": active, "active_after": not active}
        if body.is_active:
            check_issue(version, body.confirm_last_temporary)
            return Change(
                "user.reactivated",
                {"is_active": True, "role": "MEMBER"},
                dict(flags, role_before=role, role_after="MEMBER"),
            )
        terminal = version == H - 1
        if terminal and not body.confirm_terminal:
            raise Denied(409, "CONFLICT")
        if not terminal and body.confirm_terminal:
            raise Denied(422, "VALIDATION_ERROR")
        return Change(
            "user.disabled",
            {"is_active": False, "must_change_password": False, "temporary_expires_at": None},
            dict(flags, entered_terminal=terminal),
        )
    if not active:
        raise Denied(409, "CONFLICT")
    if body.role:
        if role == body.role:
            return None
        if row["must_change_password"] and body.role == "ADMIN":
            raise Denied(409, "CONFLICT")
        change = Change(
            "user.promoted" if body.role == "ADMIN" else "user.demoted",
            {"role": body.role},
            {"role_before": role, "role_after": body.role},
        )
    else:
        fields = {
            key: value
            for key, value in body.model_dump(exclude_unset=True, exclude={"edit_token"}).items()
            if value != row[key]
        }
        if not fields:
            return None
        change = Change(
            "user.updated", fields, {"changed_fields": sorted(fields)}, "email" in fields
        )
    if change.revoke and version > H - (3 if row["must_change_password"] else 2):
        raise Denied(409, "AUTH_VERSION_LIMIT")
    return change
