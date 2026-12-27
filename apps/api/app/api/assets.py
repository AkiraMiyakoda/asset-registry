from typing import Annotated
from urllib.parse import unquote_plus
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import Connection, func, select, true, update
from sqlalchemy.dialects.postgresql import insert

from app.api.asset_models import (
    MAX_VERSION,
    AssetCreate,
    AssetFilter,
    AssetListItem,
    AssetPage,
    AssetPatch,
    AssetQuery,
    AssetResponse,
)
from app.api.common import (
    COOKIE_SECURITY,
    WRITE_SECURITY,
    authorized_read,
    check_origin,
    cookie_token,
    csrf_header,
    get_service,
    responses,
)
from app.auth.authorization import Permission
from app.auth.service import Denied
from app.auth.tables import audit_logs
from app.persistence.assets import assets

PREFIX = "/api/v1/assets"
router = APIRouter(prefix=PREFIX, tags=["assets"])
c = assets.c


def predicates(filters: AssetFilter):
    if filters.q:
        literal = filters.q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        pattern = f"%{literal}%"
        yield c.asset_code.ilike(pattern, escape="!") | c.name.ilike(pattern, escape="!")
    if filters.category:
        yield c.category == filters.category
    if filters.status:
        yield c.status == filters.status


def page_statement(query: AssetQuery):
    filtered = (
        select(c.id, c.asset_code, c.name, c.category, c.status, c.updated_at)
        .where(*predicates(query))
        .cte("filtered")
    )
    totals = select(func.count().label("total")).select_from(filtered).cte("totals")
    rows = (
        select(filtered)
        .order_by(filtered.c.asset_code, filtered.c.id)
        .limit(query.page_size)
        .offset((query.page - 1) * query.page_size)
        .cte("page_rows")
    )
    return (
        select(totals.c.total, rows)
        .select_from(totals.outerjoin(rows, true()))
        .order_by(rows.c.asset_code, rows.c.id)
    )


@router.get(
    "",
    operation_id="listAssets",
    responses=responses(401, 403, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def list_assets(request: Request, query: Annotated[AssetQuery, Query()]) -> AssetPage:
    try:
        unquote_plus(request.scope["query_string"].decode("ascii"), errors="strict")
    except UnicodeError:
        raise Denied(422, "VALIDATION_ERROR") from None
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise Denied(422, "VALIDATION_ERROR")
    with authorized_read(request, Permission.ASSET_LIST) as (conn, _):
        rows = conn.execute(page_statement(query)).mappings().all()
        return AssetPage(
            total=rows[0]["total"],
            items=[AssetListItem.model_validate(row) for row in rows if row["id"] is not None],
            page=query.page,
            page_size=query.page_size,
        )


@router.get(
    "/{id}",
    operation_id="getAsset",
    responses=responses(401, 403, 404, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def get_asset(request: Request, id: UUID) -> AssetResponse:
    with authorized_read(request, Permission.ASSET_DETAIL) as (conn, _):
        row = conn.execute(select(assets).where(c.id == id)).mappings().one_or_none()
        if row is None:
            raise Denied(404, "NOT_FOUND")
        return AssetResponse.model_validate(row)


def write_scope(request: Request, permission: Permission):
    service = get_service(request)
    check_origin(request, service)
    return service.authorized_asset_write(
        cookie_token(request, service), csrf_header(request), permission
    )


def audit_asset(
    conn: Connection,
    request: Request,
    actor: UUID,
    asset: AssetResponse,
    changes: list[str] | None = None,
) -> None:
    details: dict[str, object]
    if changes is None:
        action = "asset.created"
        details = {"status": asset.status, "version": asset.version}
    else:
        action = "asset.updated"
        details = {
            "changed_fields": sorted(changes),
            "previous_version": asset.version - 1,
            "new_version": asset.version,
        }
    conn.execute(
        audit_logs.insert()
        .inline()
        .values(
            id=uuid4(),
            actor_id=actor,
            action=action,
            target_type="asset",
            target_id=asset.id,
            details=details,
            request_id=request.state.request_id,
            occurred_at=func.clock_timestamp(),
        )
    )


@router.post(
    "",
    operation_id="createAsset",
    status_code=201,
    responses=responses(401, 403, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def create_asset(request: Request, response: Response, body: AssetCreate) -> AssetResponse:
    with write_scope(request, Permission.ASSET_CREATE) as (conn, actor, recheck):
        statement = (
            insert(assets)
            .values(id=uuid4(), **body.model_dump())
            .on_conflict_do_nothing(constraint="assets_asset_code_unique")
            .returning(assets)
        )
        row = conn.execute(statement).mappings().one_or_none()
        recheck()
        if row is None:
            raise Denied(409, "ASSET_CODE_EXISTS")
        asset = AssetResponse.model_validate(row)
        audit_asset(conn, request, actor.user_id, asset)
        response.headers["Location"] = f"{PREFIX}/{asset.id}"
        return asset


@router.patch(
    "/{id}",
    operation_id="updateAsset",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def update_asset(request: Request, id: UUID, body: AssetPatch) -> AssetResponse:
    with write_scope(request, Permission.ASSET_EDIT) as (conn, actor, recheck):
        row = (
            conn.execute(select(assets).where(c.id == id).with_for_update())
            .mappings()
            .one_or_none()
        )
        recheck()
        if row is None:
            raise Denied(404, "NOT_FOUND")
        if row["version"] != body.version:
            raise Denied(409, "ASSET_VERSION_CONFLICT")
        changes = {
            k: v
            for k, v in body.model_dump(exclude_unset=True, exclude={"version"}).items()
            if row[k] != v
        }
        if not changes:
            return AssetResponse.model_validate(row)
        if body.version == MAX_VERSION:
            raise Denied(409, "ASSET_VERSION_LIMIT")
        stmt = (
            update(assets)
            .where(c.id == id, c.version == body.version)
            .values(**changes, version=c.version + 1, updated_at=func.clock_timestamp())
            .returning(assets)
        )
        updated = conn.execute(stmt).mappings().one_or_none()
        if updated is None:
            raise Denied(409, "ASSET_VERSION_CONFLICT")
        asset = AssetResponse.model_validate(updated)
        audit_asset(conn, request, actor.user_id, asset, list(changes))
        return asset
