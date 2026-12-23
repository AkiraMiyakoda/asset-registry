from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/healthz", operation_id="getHealth")
def get_health() -> HealthResponse:
    return HealthResponse()
