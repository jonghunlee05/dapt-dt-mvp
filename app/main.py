from fastapi import FastAPI

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestIdMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="DAPT DT MVP API",
        version=settings.service_version,
        description="Core backend skeleton for the DAPT digital-twin MVP.",
    )
    app.state.settings = settings
    app.add_middleware(RequestIdMiddleware, header_name=settings.request_id_header)
    install_exception_handlers(app)
    app.include_router(router)
    return app


app = create_app()
