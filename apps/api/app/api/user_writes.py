"""Administrator writes: preflight, release connection, then C -> U -> S."""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import UUID4, SecretStr
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.api.auth import source
from app.api.common import (
    WRITE_SECURITY,
    check_origin,
    cookie_token,
    csrf_header,
    get_service,
)
from app.api.user_changes import Change, next_token, plan
from app.api.user_models import Reset, UserCreate, UserDetail, UserPatch, management_responses
from app.auth.authorization import Permission as P
from app.auth.authorization import authorize
from app.auth.errors import Denied
from app.auth.service import TERMINAL_VERSION, business_actor, now
from app.auth.tables import audit_logs, sessions, users
from app.cli.bootstrap_admin import BOOTSTRAP_LOCK
from app.persistence.assets import loans

router = APIRouter(prefix="/api/v1/users", tags=["users"])
u = users.c
# Never include the encoded password in a result projection.
projection = [c for c in users.c if c.name != "password_hash"]
write_codes = (401, 403, 409, 415, 422, 429)
edit_conflicts = "EDIT_TOKEN_CONFLICT / AUTH_VERSION_LIMIT / LAST_ADMIN / CONFLICT"


def check_admin_count(conn, row, change: Change) -> None:
    if row["role"] != "ADMIN" or row["must_change_password"] or not row["is_active"]:
        return
    if change.action not in {"user.demoted", "user.disabled", "user.password_reset"}:
        return
    other = select(u.id).where(
        u.id != row["id"],
        u.role == "ADMIN",
        u.is_active,
        ~u.must_change_password,
        u.auth_version < TERMINAL_VERSION,
    )
    if not conn.scalar(other.exists().select()):
        raise Denied(409, "LAST_ADMIN")


def persist(conn, row, change: Change, encoded: str | None):
    values = change.values.copy()
    values["updated_at"] = func.clock_timestamp()
    if encoded is not None:
        values.update(
            password_hash=encoded,
            must_change_password=True,
            temporary_expires_at=now(conn) + timedelta(hours=24),
        )
    if row is None:
        values.update(
            id=uuid4(), edit_token=uuid4(), created_at=values["updated_at"], is_active=True
        )
        creation = (
            insert(users)
            .values(**values)
            .on_conflict_do_nothing(index_elements=[u.email])
            .returning(*projection)
        )
        result = conn.execute(creation).mappings().one_or_none()
    else:
        check_admin_count(conn, row, change)
        if change.action == "user.disabled":
            active = select(loans.c.id).where(
                loans.c.borrower_id == row["id"], loans.c.returned_at.is_(None)
            )
            if conn.scalar(active.exists().select()):
                raise Denied(409, "ACTIVE_LOANS")
        values["edit_token"] = next_token(row["edit_token"])
        edit = update(users).where(u.id == row["id"], u.edit_token == row["edit_token"])
        if change.revoke:
            ceiling = TERMINAL_VERSION - (
                1
                if change.action == "user.disabled"
                else 3
                if encoded is not None or row["must_change_password"]
                else 2
            )
            edit = edit.where(u.auth_version.between(1, ceiling))
            values["auth_version"] = u.auth_version + 1
        result = conn.execute(edit.values(**values).returning(*projection)).mappings().one_or_none()
    if result is None:
        if row is None:
            raise Denied(409, "EMAIL_EXISTS")
        raise Denied(409, "EDIT_TOKEN_CONFLICT")
    if row is not None and change.revoke:
        conn.execute(
            update(sessions)
            .where(sessions.c.user_id == row["id"], sessions.c.revoked_at.is_(None))
            .values(revoked_at=func.clock_timestamp())
        )
    return result


def write(
    request: Request, body: UserCreate | Reset | UserPatch, target: UUID | None = None
) -> UserDetail:
    if request.query_params or (target and target.version != 4):
        raise Denied(422, "VALIDATION_ERROR")
    service = get_service(request)
    check_origin(request, service)
    token = cookie_token(request, service)
    csrf = csrf_header(request)
    request_id = request.state.request_id
    permissions: set[P] = set()
    temporary: SecretStr | None
    if isinstance(body, UserCreate):
        permissions.add(P.USER_CREATE)
        temporary = body.initial_password
    elif isinstance(body, Reset):
        permissions.add(P.PASSWORD_RESET)
        temporary = body.temporary_password
    else:
        permissions.add(P.USER_EDIT)
        if body.is_active is not None:
            permissions.add(P.USER_DISABLE)
        if body.is_active:
            permissions.add(P.PASSWORD_RESET)
        temporary = body.temporary_password

    def identify(conn):
        row = service.require(conn, token, csrf, verify_csrf=True)
        actor = business_actor(row)
        for permission in permissions:
            authorize(actor, permission)
        return actor, row["session_id"], row["auth_version"]

    def inspect_target(conn, actor):
        if isinstance(body, UserCreate):
            return None, Change(
                "user.created",
                body.model_dump(exclude={"initial_password"}),
                {"role": body.role},
                False,
            )
        columns = [*projection, u.password_hash] if temporary is not None else projection
        row = conn.execute(select(*columns).where(u.id == target)).mappings().one_or_none()
        if row is None:
            raise Denied(404, "NOT_FOUND")
        return row, plan(row, body, actor.user_id)

    with service.engine.begin() as conn:
        original = identify(conn)
        actor = original[0]
        before, _ = inspect_target(conn, actor)

    encoded = None
    if temporary is not None:
        encoded = service.hash_temporary(
            actor.user_id,
            source(request),
            request_id,
            temporary.get_secret_value(),
            before["password_hash"] if before is not None else None,
        )

    def recheck(conn):
        if identify(conn) != original:
            raise Denied(401, "UNAUTHENTICATED")

    try:
        with service.engine.begin() as conn:
            # No user row lock until the bootstrap/management lock has been acquired.
            recheck(conn)
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BOOTSTRAP_LOCK})
            recheck(conn)
            participants = {actor.user_id}
            if target is not None:
                participants.add(target)
            for uid in sorted(participants):
                found = conn.scalar(select(u.id).where(u.id == uid).with_for_update())
                recheck(conn)
                if found is None:
                    raise Denied(404, "NOT_FOUND")
            row, change = inspect_target(conn, actor)
            if before is not None and row != before:
                raise Denied(409, "EDIT_TOKEN_CONFLICT")
            if change is None:
                response = UserDetail.project(row)
            else:
                result = persist(conn, row, change, encoded)
                details = dict(change.details, edit_token_after=str(result["edit_token"]))
                if row is not None:
                    details["edit_token_before"] = str(row["edit_token"])
                conn.execute(
                    audit_logs.insert()
                    .inline()
                    .values(
                        id=uuid4(),
                        actor_id=actor.user_id,
                        action=change.action,
                        target_type="user",
                        target_id=result["id"],
                        details=details,
                        request_id=request_id,
                        occurred_at=func.clock_timestamp(),
                    )
                )
                response = UserDetail.project(result)
            recheck(conn)
        return response
    except IntegrityError as error:
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "users_email_key":
            raise Denied(409, "EMAIL_EXISTS") from None
        raise


@router.post(
    "",
    operation_id="createUser",
    status_code=201,
    responses=management_responses(*write_codes, conflicts="EMAIL_EXISTS"),
    openapi_extra={"security": WRITE_SECURITY},
)
def create_user(request: Request, response: Response, body: UserCreate) -> UserDetail:
    """ADMIN only. Hand over the initial password separately after confirmed creation."""
    result = write(request, body)
    response.headers["Location"] = f"{router.prefix}/{result.id}"
    return result


@router.patch(
    "/{id}",
    operation_id="updateUser",
    responses=management_responses(
        *write_codes, 404, conflicts=edit_conflicts + " / EMAIL_EXISTS / ACTIVE_LOANS"
    ),
    openapi_extra={"security": WRITE_SECURITY},
)
def update_user(request: Request, id: UUID4, body: UserPatch) -> UserDetail:
    """ADMIN only. A no-op keeps the edit token. Never retry an uncertain write automatically."""
    return write(request, body, id)


@router.post(
    "/{id}/reset-password",
    operation_id="resetUserPassword",
    responses=management_responses(*write_codes, 404, conflicts=edit_conflicts),
    openapi_extra={"security": WRITE_SECURITY},
)
def reset_user_password(request: Request, id: UUID4, body: Reset) -> UserDetail:
    """ADMIN only. Requires an active non-self target; successful issuance revokes all target sessions."""
    return write(request, body, id)
