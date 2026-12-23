from __future__ import annotations

from os import environ
from typing import Literal

from pydantic import BaseModel


class Settings(BaseModel):
    openapi_enabled: Literal["true", "false"] = "true"

    @classmethod
    def from_environment(cls) -> Settings:
        return cls.model_validate(
            {"openapi_enabled": environ.get("ASSET_REGISTRY_OPENAPI_ENABLED", "true")}
        )
