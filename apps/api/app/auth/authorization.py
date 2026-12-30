"""Static policy for authenticated use cases. Never accept an actor from request data."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto
from types import MappingProxyType
from uuid import UUID

from sqlalchemy import Connection, text

from app.auth.errors import Denied


class Role(Enum):
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class Permission(Enum):
    DASHBOARD = auto()
    ASSET_LIST = auto()
    ASSET_DETAIL = auto()
    ASSET_CREATE = auto()
    ASSET_EDIT = auto()
    MAINTENANCE_START = auto()
    MAINTENANCE_END = auto()
    RETIRE = auto()
    CHECKOUT = auto()
    RETURN = auto()
    HISTORY = auto()
    HISTORY_DETAIL = auto()
    USER_LIST = auto()
    USER_DETAIL = auto()
    USER_CREATE = auto()
    USER_EDIT = auto()
    USER_DISABLE = auto()
    PASSWORD_RESET = auto()
    PASSWORD_CHANGE = auto()
    AUDIT_READ = auto()
    CSV_IMPORT = auto()
    CSV_EXPORT = auto()


class Scope(Enum):
    ALL = auto()
    OWN = auto()
    DENY = auto()


# Columns: ADMIN, MEMBER. A new permission has no implicit ADMIN grant.
P = Permission
ALL, OWN, DENY = Scope.ALL, Scope.OWN, Scope.DENY
MATRIX = MappingProxyType(
    {
        P.DASHBOARD: (ALL, ALL),
        P.ASSET_LIST: (ALL, ALL),
        P.ASSET_DETAIL: (ALL, ALL),
        P.ASSET_CREATE: (ALL, DENY),
        P.ASSET_EDIT: (ALL, DENY),
        P.MAINTENANCE_START: (ALL, DENY),
        P.MAINTENANCE_END: (ALL, DENY),
        P.RETIRE: (ALL, DENY),
        P.CHECKOUT: (ALL, OWN),
        P.RETURN: (ALL, OWN),
        P.HISTORY: (ALL, OWN),
        P.HISTORY_DETAIL: (ALL, OWN),
        P.USER_LIST: (ALL, DENY),
        P.USER_DETAIL: (ALL, DENY),
        P.USER_CREATE: (ALL, DENY),
        P.USER_EDIT: (ALL, DENY),
        P.USER_DISABLE: (ALL, DENY),
        P.PASSWORD_RESET: (ALL, DENY),
        P.PASSWORD_CHANGE: (OWN, OWN),
        P.AUDIT_READ: (ALL, DENY),
        P.CSV_IMPORT: (ALL, DENY),
        P.CSV_EXPORT: (ALL, DENY),
    }
)


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    role: Role


def principal_from(row) -> Principal:
    if (
        not isinstance(row, Mapping)
        or row.get("is_active") is not True
        or not isinstance(row.get("id"), UUID)
    ):
        raise Denied(401, "UNAUTHENTICATED")
    try:
        role = Role(row.get("role"))
    except ValueError:
        raise Denied(403, "FORBIDDEN") from None
    return Principal(row["id"], role)


def scope_for(actor: Principal, permission: Permission) -> Scope:
    if not isinstance(actor, Principal) or not isinstance(actor.user_id, UUID):
        return Scope.DENY
    if not isinstance(permission, Permission) or permission not in MATRIX:
        return Scope.DENY
    admin, member = MATRIX[permission]
    if actor.role is Role.ADMIN:
        return admin
    if actor.role is Role.MEMBER:
        return member
    return Scope.DENY


def authorize(actor: Principal, permission: Permission, *, owner_id: UUID | None = None) -> None:
    """For individual objects pass the persisted owner, or the requested checkout recipient."""
    scope = scope_for(actor, permission)
    if scope is Scope.ALL:
        return
    if scope is Scope.OWN:
        if isinstance(owner_id, UUID) and actor.user_id == owner_id:
            return
        if permission is Permission.HISTORY_DETAIL:
            raise Denied(404, "NOT_FOUND")
    raise Denied(403, "FORBIDDEN")


def history_owner(actor: Principal) -> UUID | None:
    """Mandatory predicate for both items and count. Only ALL may omit it."""
    scope = scope_for(actor, Permission.HISTORY)
    if scope is Scope.ALL:
        return None
    if scope is Scope.OWN:
        return actor.user_id
    raise Denied(403, "FORBIDDEN")


def lock_users(conn: Connection, user_ids: set[UUID]) -> set[UUID]:
    """Lock the complete set before require(write=True) in multi-user transactions."""
    return set(
        conn.scalars(
            text("""
        SELECT id FROM asset_registry.users WHERE id = ANY(:ids) ORDER BY id FOR UPDATE
    """),
            {"ids": list(user_ids)},
        )
    )
