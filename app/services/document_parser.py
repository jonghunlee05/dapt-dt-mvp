import logging
import time
import uuid
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import DocumentAST as DocumentASTRecord
from app.db.models import Paper
from app.parsers.base import ParserOutput
from app.parsers.docling import DoclingParser
from app.parsers.grobid import GrobidDocument, GrobidParser
from app.parsers.pymupdf import PyMuPDFParser
from app.schemas.document_ast import (
    DocumentAST,
    DocumentASTResponse,
    DocumentMetadata,
    PaperParseResponse,
    ParserAttempt,
    ParserAttemptStatus,
    ParserMetadata,
)
from app.services.papers import PaperParseStatus


logger = logging.getLogger(__name__)


class DocumentParserService:
    def __init__(
        self,
        settings: Settings,
        db_session: Session,
        storage_client: Any | None = None,
        docling_parser: Any | None = None,
        grobid_parser: Any | None = None,
        fallback_parser: Any | None = None,
    ) -> None:
        self._settings = settings
        self._db_session = db_session
        self._storage_client = storage_client or boto3.client(
            "s3",
            endpoint_url=settings.object_storage_endpoint_url,
            aws_access_key_id=settings.object_storage_access_key,
            aws_secret_access_key=settings.object_storage_secret_key,
            region_name="us-east-1",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )
        self._docling_parser = docling_parser or DoclingParser()
        self._grobid_parser = grobid_parser or GrobidParser(
            base_url=settings.grobid_base_url,
            timeout_seconds=settings.grobid_timeout_seconds,
        )
        self._fallback_parser = fallback_parser or PyMuPDFParser()

    def parse(self, paper_id: uuid.UUID) -> PaperParseResponse:
        paper = self._get_paper(paper_id)
        record = self._start_attempt(paper)
        attempts: list[ParserAttempt] = []

        try:
            pdf_bytes = self._load_pdf(paper)
        except HTTPException as exc:
            self._mark_failed(
                paper=paper,
                record=record,
                code="source_pdf_unavailable",
                message=str(exc.detail),
                attempts=attempts,
            )
            raise

        docling_output, attempt = self._run_parser(
            self._docling_parser,
            pdf_bytes,
            paper.filename,
        )
        attempts.append(attempt)
        grobid_output, attempt = self._run_parser(
            self._grobid_parser,
            pdf_bytes,
            paper.filename,
        )
        attempts.append(attempt)

        fallback_output: ParserOutput[DocumentAST] | None = None
        if docling_output is None or grobid_output is None:
            fallback_result, attempt = self._run_parser(
                self._fallback_parser,
                pdf_bytes,
                paper.filename,
            )
            attempts.append(attempt)
            fallback_output = fallback_result

        docling_document = docling_output.document if docling_output is not None else None
        fallback_document = fallback_output.document if fallback_output is not None else None
        base_document = docling_document or fallback_document
        if base_document is None:
            message = "No parser produced a document with page-level text provenance."
            self._mark_failed(
                paper=paper,
                record=record,
                code="parse_failed",
                message=message,
                attempts=attempts,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=message,
            )

        supplement = fallback_document if docling_document is not None else None
        grobid_document = grobid_output.document if grobid_output is not None else None
        try:
            document = _merge_documents(base_document, supplement, grobid_document)
        except Exception as exc:
            message = "Parser output could not be normalized into the Document AST schema."
            logger.warning("Document AST normalization failed: %s", exc)
            self._mark_failed(
                paper=paper,
                record=record,
                code="ast_normalization_failed",
                message=message,
                attempts=attempts,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=message,
            ) from exc
        used_outputs = [output for output in (docling_output, grobid_output, fallback_output) if output]
        parser_name = "+".join(output.parser_name for output in used_outputs)
        parser_version = ";".join(
            f"{output.parser_name}={output.parser_version or 'unknown'}" for output in used_outputs
        )
        parser_metadata = ParserMetadata(
            fallback_used=fallback_output is not None,
            attempts=attempts,
        )

        self._mark_parsed(
            paper=paper,
            record=record,
            document=document,
            parser_name=parser_name,
            parser_version=parser_version,
            parser_metadata=parser_metadata,
        )
        return PaperParseResponse(
            paper_id=paper.id,
            document_ast_id=record.id,
            status=record.status,
            parser_name=record.parser_name,
            parser_version=record.parser_version,
            fallback_used=parser_metadata.fallback_used,
        )

    def get_document_ast(self, paper_id: uuid.UUID) -> DocumentASTResponse:
        self._get_paper(paper_id)
        record = self._db_session.execute(
            select(DocumentASTRecord)
            .where(DocumentASTRecord.paper_id == paper_id)
            .order_by(DocumentASTRecord.created_at.desc(), DocumentASTRecord.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No document AST exists for this paper.",
            )

        parser_metadata = ParserMetadata.model_validate(record.parser_metadata or {})
        document = DocumentAST.model_validate(record.ast_json) if record.ast_json else None
        return DocumentASTResponse(
            paper_id=record.paper_id,
            document_ast_id=record.id,
            status=record.status,
            parser_name=record.parser_name,
            parser_version=record.parser_version,
            fallback_used=parser_metadata.fallback_used,
            document_ast=document,
            parser_attempts=parser_metadata.attempts,
            error=record.error_json,
        )

    def _get_paper(self, paper_id: uuid.UUID) -> Paper:
        paper = self._db_session.get(Paper, paper_id)
        if paper is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Paper not found.",
            )
        return paper

    def _start_attempt(self, paper: Paper) -> DocumentASTRecord:
        paper.status = PaperParseStatus.PARSING.value
        record = DocumentASTRecord(
            id=uuid.uuid4(),
            paper_id=paper.id,
            parser_name="pending",
            parser_version=None,
            status=PaperParseStatus.PARSING.value,
            ast_json={},
            parser_metadata=ParserMetadata().model_dump(mode="json"),
            error_json=None,
        )
        self._db_session.add(record)
        try:
            self._db_session.commit()
        except SQLAlchemyError as exc:
            self._db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not create the document parsing record.",
            ) from exc
        return record

    def _load_pdf(self, paper: Paper) -> bytes:
        try:
            response = self._storage_client.get_object(
                Bucket=self._settings.object_storage_bucket,
                Key=paper.object_path,
            )
            body = response["Body"]
            try:
                pdf_bytes = body.read()
            finally:
                close = getattr(body, "close", None)
                if close is not None:
                    close()
        except (BotoCoreError, ClientError, KeyError, OSError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Stored PDF could not be loaded from object storage.",
            ) from exc
        if not pdf_bytes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Stored PDF is empty.",
            )
        return pdf_bytes

    @staticmethod
    def _run_parser(
        parser: Any,
        pdf_bytes: bytes,
        filename: str,
    ) -> tuple[Any | None, ParserAttempt]:
        started_at = time.perf_counter()
        try:
            output = parser.parse(pdf_bytes, filename)
        except Exception as exc:
            duration_ms = (time.perf_counter() - started_at) * 1000
            logger.warning("Parser %s failed: %s", getattr(parser, "name", "unknown"), exc)
            return None, ParserAttempt(
                parser_name=getattr(parser, "name", "unknown"),
                parser_version=getattr(parser, "version", None),
                status=ParserAttemptStatus.FAILED,
                duration_ms=duration_ms,
                error=str(exc)[:1000],
            )

        duration_ms = (time.perf_counter() - started_at) * 1000
        return output, ParserAttempt(
            parser_name=output.parser_name,
            parser_version=output.parser_version,
            status=ParserAttemptStatus.SUCCEEDED,
            duration_ms=duration_ms,
            warnings=list(output.warnings),
        )

    def _mark_parsed(
        self,
        paper: Paper,
        record: DocumentASTRecord,
        document: DocumentAST,
        parser_name: str,
        parser_version: str,
        parser_metadata: ParserMetadata,
    ) -> None:
        paper.status = PaperParseStatus.PARSED.value
        record.parser_name = parser_name
        record.parser_version = parser_version
        record.status = PaperParseStatus.PARSED.value
        record.ast_json = document.model_dump(mode="json")
        record.parser_metadata = parser_metadata.model_dump(mode="json")
        record.error_json = None
        try:
            self._db_session.commit()
        except SQLAlchemyError as exc:
            self._db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Parsed document could not be persisted.",
            ) from exc

    def _mark_failed(
        self,
        paper: Paper,
        record: DocumentASTRecord,
        code: str,
        message: str,
        attempts: list[ParserAttempt],
    ) -> None:
        paper.status = PaperParseStatus.PARSE_FAILED.value
        record.status = PaperParseStatus.PARSE_FAILED.value
        record.parser_name = "none"
        record.ast_json = {}
        record.parser_metadata = ParserMetadata(
            fallback_used=any(
                attempt.parser_name == "pymupdf"
                and attempt.status == ParserAttemptStatus.SUCCEEDED
                for attempt in attempts
            ),
            attempts=attempts,
        ).model_dump(mode="json")
        record.error_json = {"code": code, "message": message}
        try:
            self._db_session.commit()
        except SQLAlchemyError:
            self._db_session.rollback()
            logger.exception("Could not persist document parsing failure state.")


def _merge_documents(
    base: DocumentAST,
    supplement: DocumentAST | None,
    grobid: GrobidDocument | None,
) -> DocumentAST:
    supplement_metadata = supplement.metadata if supplement is not None else None
    title = (
        (grobid.title if grobid is not None else None)
        or base.metadata.title
        or (supplement_metadata.title if supplement_metadata is not None else None)
    )
    abstract = (
        (grobid.abstract if grobid is not None else None)
        or base.metadata.abstract
        or (supplement_metadata.abstract if supplement_metadata is not None else None)
    )
    authors = (
        list(grobid.authors)
        if grobid is not None and grobid.authors
        else base.metadata.authors
        or (supplement_metadata.authors if supplement_metadata is not None else [])
    )
    references = (
        list(grobid.references)
        if grobid is not None and grobid.references
        else base.references
        or (supplement.references if supplement is not None else [])
    )

    return DocumentAST(
        schema_version=base.schema_version,
        metadata=DocumentMetadata(
            title=title,
            abstract=abstract,
            authors=authors,
            language=base.metadata.language
            or (supplement_metadata.language if supplement_metadata is not None else None),
            page_count=base.metadata.page_count,
        ),
        sections=base.sections or (supplement.sections if supplement is not None else []),
        text_blocks=base.text_blocks,
        tables=base.tables or (supplement.tables if supplement is not None else []),
        figures=base.figures or (supplement.figures if supplement is not None else []),
        equations=base.equations or (supplement.equations if supplement is not None else []),
        references=references,
    )
