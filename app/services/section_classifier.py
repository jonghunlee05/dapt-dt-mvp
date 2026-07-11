import uuid

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classifiers.sections import OpenAISectionClassifier, SectionClassifier
from app.core.config import Settings
from app.db.models import DocumentAST as DocumentASTRecord
from app.db.models import Paper
from app.schemas.document_ast import DocumentAST
from app.schemas.section_classification import SectionClassification
from app.services.papers import PaperParseStatus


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
    api_key = (
        settings.openai_api_key.get_secret_value().strip()
        if settings.openai_api_key is not None
        else ""
    )
    llm_classifier = None
    if api_key:
        llm_classifier = OpenAISectionClassifier(
            api_key=api_key,
            model=settings.section_classifier_model,
            timeout_seconds=settings.section_classifier_timeout_seconds,
        )
    return SectionClassifier(llm_classifier=llm_classifier)
