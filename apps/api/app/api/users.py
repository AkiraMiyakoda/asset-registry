"""Administrator operations. Materialize projections within the authorization scope."""

from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import UUID4
from sqlalchemy import select

from app.api.common import COOKIE_SECURITY, authorized_read
from app.api.loans import page_rows, validate_query
from app.api.user_models import UserDetail, UserPage, UserQuery, UserRow, management_responses
from app.auth.authorization import Permission as P
from app.auth.errors import Denied
from app.auth.tables import users

router = APIRouter(prefix="/api/v1/users", tags=["users"])
u = users.c
summary = select(u.id, u.email, u.display_name, u.role, u.is_active)
detail = summary.add_columns(
    u.auth_version, u.edit_token, u.must_change_password, u.created_at, u.updated_at
)


@router.get(
    "",
    operation_id="listUsers",
    responses=management_responses(401, 403, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def list_users(request: Request, query: Annotated[UserQuery, Query()]) -> UserPage:
    """ADMIN only. Order by display name (C collation), then ID. Pages are separate snapshots."""
    validate_query(request)
    with authorized_read(request, P.USER_LIST) as (conn, _):
        stmt = summary
        if query.q:
            stmt = stmt.where(
                u.display_name.icontains(query.q, autoescape=True)
                | u.email.icontains(query.q, autoescape=True)
            )
        if query.role:
            stmt = stmt.where(u.role == query.role)
        if query.is_active is not None:
            stmt = stmt.where(u.is_active.is_(query.is_active == "true"))
        rows = page_rows(conn, stmt, query, lambda c: (c.display_name.collate("C"), c.id))
        return UserPage(
            items=[UserRow.model_validate(r) for r in rows if r["id"]],
            total=rows[0]["total"],
            page=query.page,
            page_size=query.page_size,
        )


@router.get(
    "/{id}",
    operation_id="getUser",
    responses=management_responses(401, 403, 404, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def get_user(request: Request, id: UUID4) -> UserDetail:
    """ADMIN only. No query keys. Retrieve a fresh edit token before editing or resetting."""
    if request.query_params or id.version != 4:
        raise Denied(422, "VALIDATION_ERROR")
    with authorized_read(request, P.USER_DETAIL) as (conn, _):
        row = conn.execute(detail.where(u.id == id)).mappings().one_or_none()
        if row is None:
            raise Denied(404, "NOT_FOUND")
        return UserDetail.project(row)
