import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.schemas.document_ast import DocumentASTResponse, PaperParseResponse
from app.schemas.experiment_ir import ExperimentIR, ExperimentRecord
from app.schemas.health import HealthResponse, LLMHealthResponse
from app.schemas.papers import PaperUploadResponse
from app.schemas.section_classification import SectionClassification
from app.schemas.version import VersionResponse
from app.services.document_parser import DocumentParserService
from app.services.experiments import ExperimentService
from app.services.health import HealthService
from app.services.papers import PaperUploadService
from app.services.section_classifier import SectionClassifierService


router = APIRouter()


def get_health_service(settings: Annotated[Settings, Depends(get_settings)]) -> HealthService:
    return HealthService(settings)


def get_paper_upload_service(
    settings: Annotated[Settings, Depends(get_settings)],
    db_session: Annotated[Session, Depends(get_db_session)],
) -> PaperUploadService:
    return PaperUploadService(settings=settings, db_session=db_session)


def get_document_parser_service(
    settings: Annotated[Settings, Depends(get_settings)],
    db_session: Annotated[Session, Depends(get_db_session)],
) -> DocumentParserService:
    return DocumentParserService(settings=settings, db_session=db_session)


def get_section_classifier_service(
    settings: Annotated[Settings, Depends(get_settings)],
    db_session: Annotated[Session, Depends(get_db_session)],
) -> SectionClassifierService:
    return SectionClassifierService(settings=settings, db_session=db_session)


def get_experiment_service(
    db_session: Annotated[Session, Depends(get_db_session)],
) -> ExperimentService:
    return ExperimentService(db_session=db_session)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def get_health(
    health_service: Annotated[HealthService, Depends(get_health_service)],
) -> HealthResponse:
    return health_service.check()


@router.get("/health/llm", response_model=LLMHealthResponse, tags=["system"])
def get_llm_health(
    health_service: Annotated[HealthService, Depends(get_health_service)],
) -> LLMHealthResponse:
    return health_service.check_llm()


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


@router.post(
    "/papers/{paper_id}/parse",
    response_model=PaperParseResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["papers"],
)
def parse_paper(
    paper_id: uuid.UUID,
    document_parser_service: Annotated[
        DocumentParserService,
        Depends(get_document_parser_service),
    ],
) -> PaperParseResponse:
    return document_parser_service.parse(paper_id)


@router.get(
    "/papers/{paper_id}/document-ast",
    response_model=DocumentASTResponse,
    tags=["papers"],
)
def get_document_ast(
    paper_id: uuid.UUID,
    document_parser_service: Annotated[
        DocumentParserService,
        Depends(get_document_parser_service),
    ],
) -> DocumentASTResponse:
    return document_parser_service.get_document_ast(paper_id)


@router.post(
    "/papers/{paper_id}/classify-sections",
    response_model=list[SectionClassification],
    tags=["papers"],
)
def classify_paper_sections(
    paper_id: uuid.UUID,
    section_classifier_service: Annotated[
        SectionClassifierService,
        Depends(get_section_classifier_service),
    ],
) -> list[SectionClassification]:
    return section_classifier_service.classify(paper_id)


@router.post(
    "/papers/{paper_id}/experiments",
    response_model=ExperimentRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["experiments"],
)
def create_experiment(
    paper_id: uuid.UUID,
    experiment: ExperimentIR,
    experiment_service: Annotated[ExperimentService, Depends(get_experiment_service)],
) -> ExperimentRecord:
    return experiment_service.create(paper_id, experiment)


@router.get(
    "/experiments/{experiment_id}",
    response_model=ExperimentRecord,
    tags=["experiments"],
)
def get_experiment(
    experiment_id: uuid.UUID,
    experiment_service: Annotated[ExperimentService, Depends(get_experiment_service)],
) -> ExperimentRecord:
    return experiment_service.get(experiment_id)
