from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse
from app.schemas.version import VersionResponse
from app.services.health import HealthService


router = APIRouter()


def get_health_service(settings: Annotated[Settings, Depends(get_settings)]) -> HealthService:
    return HealthService(settings)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def get_health(
    health_service: Annotated[HealthService, Depends(get_health_service)],
) -> HealthResponse:
    return health_service.check()


@router.get("/version", response_model=VersionResponse, tags=["system"])
def get_version(request: Request) -> VersionResponse:
    settings: Settings = request.app.state.settings
    return VersionResponse(
        service=settings.service_name,
        version=settings.service_version,
        environment=settings.environment,
        api_version=settings.api_version,
    )
