from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.api.health import router as health_router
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
        yield
    finally:
        try:
            if probe is not None:
                await probe.close()
        finally:
            if engine is not None:
                engine.dispose()


def create_app() -> FastAPI:
    settings = Settings.from_environment()
    application = FastAPI(
        title="Asset Registry",
        version="0.1.0",
        openapi_url="/openapi.json" if settings.openapi_enabled == "true" else None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    application.include_router(health_router)
    return application


app = create_app()
