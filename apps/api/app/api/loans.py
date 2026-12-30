"""Loan operations. U (all participants), A (asset), L (active loan)."""

from typing import Annotated
from urllib.parse import unquote_plus
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select, true, update
from sqlalchemy.dialects.postgresql import insert

from app.api.asset_models import (
    MAX_VERSION,
    AdminHistory,
    AdminLoan,
    AssetDetail,
    Borrower,
    BorrowerQuery,
    CheckoutInput,
    HistoryAsset,
    MemberHistory,
    MemberLoan,
    Page,
    PageQuery,
    StateInput,
    StateResult,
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
from app.auth.authorization import Permission as P
from app.auth.authorization import Role, authorize, history_owner, lock_users
from app.auth.errors import Denied
from app.auth.tables import audit_logs, users
from app.persistence.assets import assets, loans

router = APIRouter(prefix="/api/v1", tags=["loans"])
a, loan_col, u = assets.c, loans.c, users.c
TRANSITIONS = {
    P.CHECKOUT: ({"AVAILABLE"}, "ON_LOAN", "asset.checked_out"),
    P.RETURN: ({"ON_LOAN"}, "AVAILABLE", "asset.returned"),
    P.MAINTENANCE_START: ({"AVAILABLE"}, "MAINTENANCE", "asset.maintenance_started"),
    P.MAINTENANCE_END: ({"MAINTENANCE"}, "AVAILABLE", "asset.maintenance_ended"),
    P.RETIRE: ({"AVAILABLE", "MAINTENANCE"}, "RETIRED", "asset.retired"),
}


def reserve(version: int, status: str) -> None:
    if version >= MAX_VERSION - int(status in {"ON_LOAN", "MAINTENANCE"}):
        raise Denied(409, "ASSET_VERSION_LIMIT")


def active(asset_id):
    return select(loan_col.id, loan_col.borrower_id).where(
        loan_col.asset_id == asset_id, loan_col.returned_at.is_(None)
    )


def consistent(status, has_loan):
    if (status == "ON_LOAN") != has_loan:
        raise Denied(500, "INTERNAL_ERROR")


def change(request: Request, id: UUID, body: StateInput, permission: P) -> StateResult:
    service = get_service(request)
    check_origin(request, service)
    allowed, status, action = TRANSITIONS[permission]
    with service.state_transaction(
        cookie_token(request, service), csrf_header(request), permission
    ) as (conn, actor, recheck):
        uid = actor.user_id
        ids = {uid}
        recipient = uid
        prior = None
        if permission is P.CHECKOUT:
            if isinstance(body, CheckoutInput) and body.borrower_id is not None:
                authorize(actor, permission, owner_id=body.borrower_id)
                if actor.role is Role.ADMIN:
                    recipient = body.borrower_id
            ids.add(recipient)
        elif permission is P.RETURN:
            prior = conn.execute(active(id)).one_or_none()
            if prior:
                ids.add(prior.borrower_id)
        locked = lock_users(conn, ids)
        recheck()
        if uid not in locked:
            raise Denied(401, "UNAUTHENTICATED")
        enabled = set(conn.scalars(select(u.id).where(u.id.in_(locked), u.is_active)))
        if permission is P.CHECKOUT:
            authorize(actor, permission, owner_id=recipient)
            if recipient not in enabled:
                raise Denied(409, "CONFLICT")
        asset = conn.execute(
            select(a.status, a.version).where(a.id == id).with_for_update()
        ).one_or_none()
        recheck()
        if asset is None:
            raise Denied(404, "NOT_FOUND")
        current = conn.execute(active(id).with_for_update()).one_or_none()
        recheck()
        consistent(asset.status, current is not None)
        if permission is P.RETURN:
            if current is None:
                raise Denied(409, "CONFLICT")
            authorize(actor, permission, owner_id=current.borrower_id)
            if current != prior:
                raise Denied(409, "CONFLICT")
            if current.borrower_id not in enabled:
                raise Denied(500, "INTERNAL_ERROR")
        if asset.version != body.version:
            raise Denied(409, "ASSET_VERSION_CONFLICT")
        if asset.status not in allowed:
            raise Denied(409, "CONFLICT")
        reserve(body.version, status)
        details = {
            "previous_status": asset.status,
            "new_status": status,
            "previous_version": body.version,
            "new_version": body.version + 1,
        }
        if permission is P.CHECKOUT:
            key = conn.scalar(
                insert(loans)
                .values(
                    id=uuid4(),
                    asset_id=id,
                    borrower_id=recipient,
                    checked_out_by=uid,
                    checked_out_at=func.clock_timestamp(),
                )
                .on_conflict_do_nothing(
                    index_elements=[loan_col.asset_id], index_where=loan_col.returned_at.is_(None)
                )
                .returning(loan_col.id)
            )
            recheck()
            if key is None:
                raise Denied(409, "CONFLICT")
            details["loan_id"] = str(key)
        elif permission is P.RETURN and current is not None:
            key = conn.scalar(
                update(loans)
                .where(loan_col.id == current.id, loan_col.returned_at.is_(None))
                .values(returned_by=uid, returned_at=func.clock_timestamp())
                .returning(loan_col.id)
            )
            recheck()
            if key is None:
                raise Denied(409, "CONFLICT")
            details["loan_id"] = str(key)
        row = (
            conn.execute(
                update(assets)
                .where(a.id == id, a.version == body.version, a.status == asset.status)
                .values(status=status, version=a.version + 1, updated_at=func.clock_timestamp())
                .returning(a.id, a.status, a.version, a.updated_at)
            )
            .mappings()
            .one_or_none()
        )
        recheck()
        if row is None:
            raise Denied(409, "ASSET_VERSION_CONFLICT")
        conn.execute(
            audit_logs.insert()
            .inline()
            .values(
                id=uuid4(),
                actor_id=uid,
                action=action,
                target_type="asset",
                target_id=id,
                details=details,
                request_id=request.state.request_id,
                occurred_at=func.clock_timestamp(),
            )
        )
        return StateResult.model_validate(row)


@router.post(
    "/assets/{id}/checkout",
    operation_id="checkoutAsset",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def checkout_asset(request: Request, id: UUID, body: CheckoutInput) -> StateResult:
    return change(request, id, body, P.CHECKOUT)


@router.post(
    "/assets/{id}/return",
    operation_id="returnAsset",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def return_asset(request: Request, id: UUID, body: StateInput) -> StateResult:
    return change(request, id, body, P.RETURN)


@router.post(
    "/assets/{id}/start-maintenance",
    operation_id="startMaintenance",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def start_maintenance_asset(request: Request, id: UUID, body: StateInput) -> StateResult:
    return change(request, id, body, P.MAINTENANCE_START)


@router.post(
    "/assets/{id}/end-maintenance",
    operation_id="endMaintenance",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def end_maintenance_asset(request: Request, id: UUID, body: StateInput) -> StateResult:
    return change(request, id, body, P.MAINTENANCE_END)


@router.post(
    "/assets/{id}/retire",
    operation_id="retireAsset",
    responses=responses(401, 403, 404, 409, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def retire_asset(request: Request, id: UUID, body: StateInput) -> StateResult:
    return change(request, id, body, P.RETIRE)


def detail(conn, actor, id) -> AssetDetail:
    admin = actor.role is Role.ADMIN
    source = assets.outerjoin(loans, (loan_col.asset_id == a.id) & loan_col.returned_at.is_(None))
    if admin:
        stmt = select(
            assets, loan_col.borrower_id, u.display_name, loan_col.checked_out_at
        ).select_from(source.outerjoin(users, u.id == loan_col.borrower_id))
    else:
        stmt = select(assets, (loan_col.borrower_id == actor.user_id).label("mine")).select_from(
            source
        )
    row = conn.execute(stmt.where(a.id == id)).mappings().one_or_none()
    if row is None:
        raise Denied(404, "NOT_FOUND")
    consistent(row["status"], row["borrower_id" if admin else "mine"] is not None)
    loan = None
    if row["status"] == "ON_LOAN":
        loan = (
            AdminLoan(
                borrower=Borrower(id=row["borrower_id"], display_name=row["display_name"]),
                checked_out_at=row["checked_out_at"],
            )
            if admin
            else MemberLoan(is_mine=row["mine"])
        )
    return AssetDetail.model_validate(dict(row, current_loan=loan))


def page_rows(conn, stmt, query, order):
    filtered = stmt.cte("filtered")
    totals = select(func.count().label("total")).select_from(filtered).cte("totals")
    page = (
        select(filtered)
        .order_by(*order(filtered.c))
        .limit(query.page_size)
        .offset((query.page - 1) * query.page_size)
        .cte("page_rows")
    )
    return (
        conn.execute(
            select(totals.c.total, page)
            .select_from(totals.outerjoin(page, true()))
            .order_by(*order(page.c))
        )
        .mappings()
        .all()
    )


def validate_query(request: Request) -> None:
    try:
        unquote_plus(request.scope["query_string"].decode("ascii"), errors="strict")
    except UnicodeError:
        raise Denied(422, "VALIDATION_ERROR") from None
    if len(request.query_params.multi_items()) != len(request.query_params):
        raise Denied(422, "VALIDATION_ERROR")


@router.get(
    "/borrowers",
    operation_id="listBorrowers",
    responses=responses(401, 403, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def borrowers(request: Request, query: Annotated[BorrowerQuery, Query()]) -> Page[Borrower]:
    validate_query(request)
    with authorized_read(request, P.USER_LIST) as (conn, _):
        stmt = select(u.id, u.display_name).where(u.is_active)
        if query.q:
            stmt = stmt.where(u.display_name.contains(query.q, autoescape=True))
        rows = page_rows(conn, stmt, query, lambda c: (c.display_name, c.id))
        return Page[Borrower](
            items=[Borrower.model_validate(r) for r in rows if r["id"]],
            total=rows[0]["total"],
            page=query.page,
            page_size=query.page_size,
        )


@router.get(
    "/loans",
    operation_id="listLoans",
    responses=responses(401, 403, 422),
    openapi_extra={"security": COOKIE_SECURITY},
)
def history(
    request: Request, query: Annotated[PageQuery, Query()]
) -> Page[AdminHistory] | Page[MemberHistory]:
    validate_query(request)
    with authorized_read(request, P.HISTORY) as (conn, actor):
        owner = history_owner(actor)
        stmt = select(
            loan_col.id,
            loan_col.asset_id,
            a.name,
            a.asset_code,
            loan_col.checked_out_at,
            loan_col.returned_at,
        ).select_from(loans.join(assets, a.id == loan_col.asset_id))
        if owner is None:
            stmt = stmt.add_columns(loan_col.borrower_id, u.display_name).join(
                users, u.id == loan_col.borrower_id
            )
        else:
            stmt = stmt.where(loan_col.borrower_id == owner)
        rows = page_rows(conn, stmt, query, lambda c: (c.checked_out_at.desc(), c.id.desc()))
        items = []
        for r in rows:
            if r["id"] is None:
                continue
            borrower = (
                Borrower(id=r["borrower_id"], display_name=r["display_name"])
                if owner is None
                else "SELF"
            )
            items.append(
                dict(
                    id=r["id"],
                    asset=HistoryAsset(
                        id=r["asset_id"], asset_code=r["asset_code"], name=r["name"]
                    ),
                    borrower=borrower,
                    checked_out_at=r["checked_out_at"],
                    returned_at=r["returned_at"],
                )
            )
        model = Page[AdminHistory] if owner is None else Page[MemberHistory]
        return model.model_validate(
            dict(items=items, total=rows[0]["total"], page=query.page, page_size=query.page_size)
        )
