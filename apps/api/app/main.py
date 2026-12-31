from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import sessionmaker

from app.api.assets import router as asset_router
from app.api.auth import router as auth_router
from app.api.common import LimitJsonBody, api_boundary, validation_error
from app.api.dashboard import router as dashboard_router
from app.api.health import router as health_router
from app.api.loans import router as loan_router
from app.api.user_writes import router as user_write_router
from app.api.users import router as user_router
from app.auth.security import AuthSettings
from app.auth.service import AuthService
from app.persistence.database import DatabaseSettings, create_database_engine
from app.persistence.readiness import ReadinessProbe
from app.settings import Settings


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings = DatabaseSettings.from_environment()
    engine = create_database_engine(settings) if settings else None
    probe = ReadinessProbe() if settings else None
    try:
        application.state.database_engine = engine
        application.state.database_sessions = sessionmaker(engine) if engine else None
        application.state.readiness_probe = probe
        auth_config = AuthSettings.from_environment()
        if auth_config is not None and engine is None:
            raise ValueError("Authentication requires database settings")
        application.state.auth = (
            AuthService(engine, auth_config) if engine and auth_config else None
        )
        yield
    finally:
        try:
            if probe is not None:
                await probe.close()
        finally:
            if engine is not None:
                engine.dispose()


class AssetRegistryAPI(FastAPI):
    def openapi(self):
        schema = super().openapi()
        schema["components"]["securitySchemes"] = {
            "SessionCookie": {
                "type": "apiKey",
                "in": "cookie",
                "name": "__Host-asset_session",
                "description": "Explicit local mode uses asset_session_local.",
            },
            "CsrfHeader": {"type": "apiKey", "in": "header", "name": "X-CSRF-Token"},
        }
        for path, operations in schema["paths"].items():
            business = path.startswith(("/api/v1/assets", "/api/v1/users")) or path in {
                "/api/v1/dashboard",
                "/api/v1/loans",
                "/api/v1/borrowers",
            }
            if not business and not path.startswith("/api/v1/auth/"):
                continue
            for operation in operations.values():
                for status, response in operation.get("responses", {}).items():
                    headers = response.setdefault("headers", {})
                    headers["X-Request-ID"] = {"schema": {"type": "string", "format": "uuid"}}
                    if business:
                        headers["Cache-Control"] = {
                            "schema": {"type": "string", "const": "no-store"}
                        }
                        if status == "201":
                            headers["Location"] = {"schema": {"type": "string"}}
                    if (path.endswith("/login") and status == "200") or status == "204":
                        headers["Set-Cookie"] = {"schema": {"type": "string"}}
        return schema


def create_app() -> FastAPI:
    settings = Settings.from_environment()
    application = AssetRegistryAPI(
        title="Asset Registry",
        version="0.1.0",
        openapi_url="/openapi.json" if settings.openapi_enabled == "true" else None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(asset_router)
    application.include_router(loan_router)
    application.include_router(dashboard_router)
    application.include_router(user_router)
    application.include_router(user_write_router)
    application.middleware("http")(api_boundary)
    application.add_exception_handler(RequestValidationError, validation_error)
    application.add_middleware(LimitJsonBody)
    return application


app = create_app()
