from typing import Annotated, Self

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from app.api.common import COOKIE_SECURITY, authorized_read, responses
from app.auth.authorization import Permission
from app.persistence.assets import assets

router = APIRouter(tags=["dashboard"])
Count = Annotated[int, Field(strict=True, ge=0)]


class StatusCounts(BaseModel, extra="forbid"):
    AVAILABLE: Count
    ON_LOAN: Count
    MAINTENANCE: Count
    RETIRED: Count


class DashboardResponse(BaseModel):
    total: Count
    by_status: StatusCounts

    @model_validator(mode="after")
    def check_total(self) -> Self:
        if sum(self.by_status.model_dump().values()) != self.total:
            raise ValueError("Inconsistent asset counts")
        return self


def dashboard_statement():
    return select(
        func.count().label("total"),
        *(
            func.count().filter(assets.c.status == status).label(status)
            for status in StatusCounts.model_fields
        ),
    ).select_from(assets)


@router.get(
    "/api/v1/dashboard",
    operation_id="getDashboard",
    responses=responses(401, 403),
    openapi_extra={"security": COOKIE_SECURITY},
)
def get_dashboard(request: Request) -> DashboardResponse:
    with authorized_read(request, Permission.DASHBOARD) as (conn, _):
        counts = dict(conn.execute(dashboard_statement()).mappings().one())
        return DashboardResponse(
            total=counts.pop("total"), by_status=StatusCounts.model_validate(counts)
        )
