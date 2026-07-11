import hashlib
import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Paper
from app.schemas.papers import PaperUploadResponse


class PaperParseStatus(str, Enum):
    UPLOADED = "UPLOADED"
    PARSING = "PARSING"
    PARSED = "PARSED"
    PARSE_FAILED = "PARSE_FAILED"


@dataclass(frozen=True)
class ValidatedPdfUpload:
    filename: str
    content_type: str
    contents: bytes
    sha256: str
    size_bytes: int


class PaperUploadService:
    def __init__(
        self,
        settings: Settings,
        db_session: Session,
        storage_client: Any | None = None,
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

    def upload(self, upload_file: UploadFile) -> PaperUploadResponse:
        pdf_upload = self._validate_pdf(upload_file)
        duplicate = self._find_duplicate(pdf_upload.sha256)
        if duplicate is not None:
            return PaperUploadResponse(
                paper_id=duplicate.id,
                status=duplicate.status,
                duplicate_of=duplicate.id,
            )

        paper_id = uuid.uuid4()
        object_path = self._build_object_path(pdf_upload.sha256, pdf_upload.filename)
        self._store_pdf(object_path, pdf_upload)

        paper = Paper(
            id=paper_id,
            filename=pdf_upload.filename,
            object_path=object_path,
            sha256=pdf_upload.sha256,
            status=PaperParseStatus.UPLOADED.value,
            paper_metadata={
                "content_type": pdf_upload.content_type,
                "size_bytes": pdf_upload.size_bytes,
            },
        )

        self._db_session.add(paper)
        try:
            self._db_session.commit()
        except IntegrityError:
            self._db_session.rollback()
            duplicate = self._find_duplicate(pdf_upload.sha256)
            if duplicate is not None:
                return PaperUploadResponse(
                    paper_id=duplicate.id,
                    status=duplicate.status,
                    duplicate_of=duplicate.id,
                )
            raise
        except SQLAlchemyError as exc:
            self._db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Paper registry write failed.",
            ) from exc

        self._db_session.refresh(paper)
        return PaperUploadResponse(
            paper_id=paper.id,
            status=paper.status,
            duplicate_of=None,
        )

    def _validate_pdf(self, upload_file: UploadFile) -> ValidatedPdfUpload:
        filename = self._safe_filename(upload_file.filename)
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only PDF files can be uploaded.",
            )

        contents = upload_file.file.read()
        upload_file.file.seek(0)
        if not contents:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded PDF is empty.",
            )
        if not contents.startswith(b"%PDF"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file does not look like a PDF.",
            )

        return ValidatedPdfUpload(
            filename=filename,
            content_type=upload_file.content_type or "application/pdf",
            contents=contents,
            sha256=hashlib.sha256(contents).hexdigest(),
            size_bytes=len(contents),
        )

    def _find_duplicate(self, sha256: str) -> Paper | None:
        return self._db_session.execute(
            select(Paper).where(Paper.sha256 == sha256)
        ).scalar_one_or_none()

    def _store_pdf(self, object_path: str, pdf_upload: ValidatedPdfUpload) -> None:
        try:
            self._storage_client.put_object(
                Bucket=self._settings.object_storage_bucket,
                Key=object_path,
                Body=pdf_upload.contents,
                ContentType=pdf_upload.content_type,
                Metadata={"sha256": pdf_upload.sha256},
            )
        except (BotoCoreError, ClientError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Object storage upload failed.",
            ) from exc

    @staticmethod
    def _safe_filename(filename: str | None) -> str:
        normalized = (filename or "paper.pdf").replace("\\", "/")
        safe_name = PurePosixPath(normalized).name
        return safe_name or "paper.pdf"

    @staticmethod
    def _build_object_path(sha256: str, filename: str) -> str:
        return f"papers/{sha256}/{filename}"
