from fastapi import FastAPI

from app.api.health import router as health_router
from app.settings import Settings


def create_app() -> FastAPI:
    settings = Settings.from_environment()
    application = FastAPI(
        title="Asset Registry",
        version="0.1.0",
        openapi_url="/openapi.json" if settings.openapi_enabled == "true" else None,
        docs_url=None,
        redoc_url=None,
    )
    application.include_router(health_router)
    return application


app = create_app()
