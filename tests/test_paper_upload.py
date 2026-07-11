import hashlib
import uuid
from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from app.api.routes import get_paper_upload_service
from app.core.config import Settings
from app.db.models import Paper
from app.main import create_app
from app.schemas.papers import PaperUploadResponse
from app.services.papers import PaperParseStatus, PaperUploadService


class StubPaperUploadService:
    def __init__(self) -> None:
        self.paper_id = uuid.uuid4()
        self.uploaded_filename: str | None = None

    def upload(self, upload_file: UploadFile) -> PaperUploadResponse:
        self.uploaded_filename = upload_file.filename
        return PaperUploadResponse(
            paper_id=self.paper_id,
            status=PaperParseStatus.UPLOADED.value,
            duplicate_of=None,
        )


class FakeScalarResult:
    def __init__(self, paper: Paper | None) -> None:
        self._paper = paper

    def scalar_one_or_none(self) -> Paper | None:
        return self._paper


class FakeDbSession:
    def __init__(self, duplicate: Paper | None = None) -> None:
        self.duplicate = duplicate
        self.added: Paper | None = None
        self.committed = False
        self.rolled_back = False

    def execute(self, statement: object) -> FakeScalarResult:
        return FakeScalarResult(self.duplicate)

    def add(self, paper: Paper) -> None:
        self.added = paper

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def refresh(self, paper: Paper) -> None:
        return None


class FakeStorageClient:
    def __init__(self) -> None:
        self.put_object_calls: list[dict] = []

    def put_object(self, **kwargs: object) -> None:
        self.put_object_calls.append(kwargs)


def make_upload(filename: str, contents: bytes) -> UploadFile:
    return UploadFile(file=BytesIO(contents), filename=filename)


def test_upload_pdf_endpoint_returns_ticket_contract() -> None:
    app = create_app()
    service = StubPaperUploadService()
    app.dependency_overrides[get_paper_upload_service] = lambda: service
    client = TestClient(app)

    response = client.post(
        "/papers/upload",
        files={"file": ("battery.pdf", b"%PDF-1.7\nsample", "application/pdf")},
    )

    assert response.status_code == 201
    assert response.json() == {
        "paper_id": str(service.paper_id),
        "status": "UPLOADED",
        "duplicate_of": None,
    }
    assert service.uploaded_filename == "battery.pdf"


def test_upload_service_stores_pdf_and_creates_paper_record() -> None:
    storage = FakeStorageClient()
    db_session = FakeDbSession()
    service = PaperUploadService(Settings(), db_session, storage_client=storage)
    pdf_bytes = b"%PDF-1.7\nbattery paper"

    result = service.upload(make_upload("../battery.pdf", pdf_bytes))

    assert result.status == "UPLOADED"
    assert result.duplicate_of is None
    assert db_session.committed is True
    assert db_session.added is not None
    assert db_session.added.filename == "battery.pdf"
    assert db_session.added.status == "UPLOADED"
    assert db_session.added.sha256 == hashlib.sha256(pdf_bytes).hexdigest()
    assert db_session.added.paper_metadata["size_bytes"] == len(pdf_bytes)
    assert len(storage.put_object_calls) == 1
    assert storage.put_object_calls[0]["Bucket"] == "dapt-papers"
    assert storage.put_object_calls[0]["Body"] == pdf_bytes
    assert storage.put_object_calls[0]["Metadata"] == {"sha256": db_session.added.sha256}


def test_upload_service_detects_duplicate_by_sha_without_storing_again() -> None:
    duplicate = Paper(
        id=uuid.uuid4(),
        filename="existing.pdf",
        object_path="papers/existing/existing.pdf",
        sha256="existing-hash",
        status="UPLOADED",
        paper_metadata={},
    )
    storage = FakeStorageClient()
    db_session = FakeDbSession(duplicate=duplicate)
    service = PaperUploadService(Settings(), db_session, storage_client=storage)

    result = service.upload(make_upload("duplicate.pdf", b"%PDF-1.7\nduplicate"))

    assert result.paper_id == duplicate.id
    assert result.status == "UPLOADED"
    assert result.duplicate_of == duplicate.id
    assert db_session.added is None
    assert db_session.committed is False
    assert storage.put_object_calls == []


def test_upload_service_rejects_non_pdf_uploads() -> None:
    service = PaperUploadService(
        Settings(),
        FakeDbSession(),
        storage_client=FakeStorageClient(),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.upload(make_upload("notes.txt", b"not a pdf"))

    assert exc_info.value.status_code == 400
