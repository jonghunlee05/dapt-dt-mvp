import logging
import uuid

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classifiers.sections import GatewaySectionClassifier, SectionClassifier
from app.core.config import Settings
from app.db.models import DocumentAST as DocumentASTRecord
from app.db.models import Paper
from app.schemas.document_ast import DocumentAST
from app.schemas.section_classification import SectionClassification
from app.llm.errors import LLMError
from app.llm.factory import create_llm_gateway
from app.services.papers import PaperParseStatus


logger = logging.getLogger(__name__)


class SectionClassifierService:
    def __init__(
        self,
        settings: Settings,
        db_session: Session,
        classifier: SectionClassifier | None = None,
    ) -> None:
        self._db_session = db_session
        self._classifier = classifier or _build_classifier(settings)

    def classify(self, paper_id: uuid.UUID) -> list[SectionClassification]:
        paper = self._db_session.get(Paper, paper_id)
        if paper is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found.")

        record = self._db_session.execute(
            select(DocumentASTRecord)
            .where(
                DocumentASTRecord.paper_id == paper_id,
                DocumentASTRecord.status == PaperParseStatus.PARSED.value,
            )
            .order_by(DocumentASTRecord.created_at.desc(), DocumentASTRecord.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if record is None or record.status != PaperParseStatus.PARSED.value or not record.ast_json:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Paper must be parsed before its sections can be classified.",
            )

        try:
            document = DocumentAST.model_validate(record.ast_json)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The latest Document AST is invalid and cannot be classified.",
            ) from exc
        if not document.sections:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The latest Document AST contains no sections to classify.",
            )
        return self._classifier.classify(document)


def _build_classifier(settings: Settings) -> SectionClassifier:
    if not settings.llm_model.strip():
        return SectionClassifier()
    try:
        gateway = create_llm_gateway(settings)
    except LLMError as exc:
        logger.warning("LLM section classifier is unavailable: %s", exc)
        return SectionClassifier()
    return SectionClassifier(llm_classifier=GatewaySectionClassifier(gateway))
