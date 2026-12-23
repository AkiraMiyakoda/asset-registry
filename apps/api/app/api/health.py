from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.persistence.readiness import ReadinessProbe

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]


class UnavailableResponse(BaseModel):
    status: Literal["unavailable"]


@router.get("/healthz", operation_id="getHealth")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/readyz",
    operation_id="getReadiness",
    response_model=HealthResponse,
    responses={503: {"model": UnavailableResponse, "description": "Not ready"}},
)
async def get_readiness(request: Request) -> HealthResponse | JSONResponse:
    probe: ReadinessProbe | None = request.app.state.readiness_probe
    if probe is not None and await probe.check():
        return HealthResponse(status="ok")
    return JSONResponse(
        status_code=503,
        content=UnavailableResponse(status="unavailable").model_dump(),
    )
