from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.schemas.health import HealthResponse
from app.schemas.papers import PaperUploadResponse
from app.schemas.version import VersionResponse
from app.services.health import HealthService
from app.services.papers import PaperUploadService


router = APIRouter()


def get_health_service(settings: Annotated[Settings, Depends(get_settings)]) -> HealthService:
    return HealthService(settings)


def get_paper_upload_service(
    settings: Annotated[Settings, Depends(get_settings)],
    db_session: Annotated[Session, Depends(get_db_session)],
) -> PaperUploadService:
    return PaperUploadService(settings=settings, db_session=db_session)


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


@router.post(
    "/papers/upload",
    response_model=PaperUploadResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["papers"],
)
def upload_paper(
    response: Response,
    paper_upload_service: Annotated[
        PaperUploadService,
        Depends(get_paper_upload_service),
    ],
    file: Annotated[UploadFile, File(description="Research paper PDF.")],
) -> PaperUploadResponse:
    result = paper_upload_service.upload(file)
    if result.duplicate_of is not None:
        response.status_code = status.HTTP_200_OK
    return result
