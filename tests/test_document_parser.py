import uuid
from io import BytesIO

import pytest
from botocore.exceptions import ClientError
from fastapi import HTTPException

from app.core.config import Settings
from app.db.models import DocumentAST as DocumentASTRecord
from app.db.models import Paper
from app.parsers.base import ParserError, ParserOutput
from app.parsers.grobid import GrobidDocument
from app.schemas.document_ast import (
    BlockKind,
    DocumentAST,
    DocumentMetadata,
    Reference,
    SourceLocation,
    TextBlock,
)
from app.services.document_parser import DocumentParserService


class FakeScalarResult:
    def __init__(self, record: DocumentASTRecord | None) -> None:
        self._record = record

    def scalar_one_or_none(self) -> DocumentASTRecord | None:
        return self._record


class FakeDbSession:
    def __init__(self, paper: Paper | None) -> None:
        self.paper = paper
        self.latest_record: DocumentASTRecord | None = None
        self.commits = 0
        self.rolled_back = False

    def get(self, model: type, record_id: uuid.UUID) -> Paper | None:
        if model is Paper and self.paper is not None and self.paper.id == record_id:
            return self.paper
        return None

    def add(self, record: DocumentASTRecord) -> None:
        self.latest_record = record

    def execute(self, statement: object) -> FakeScalarResult:
        return FakeScalarResult(self.latest_record)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rolled_back = True


class FakeStorageClient:
    def __init__(self, contents: bytes = b"%PDF-test", error: Exception | None = None) -> None:
        self.contents = contents
        self.error = error
        self.calls: list[dict] = []

    def get_object(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"Body": BytesIO(self.contents)}


class StubParser:
    def __init__(
        self,
        name: str,
        output: ParserOutput | None = None,
        error: Exception | None = None,
    ) -> None:
        self.name = name
        self.output = output
        self.error = error
        self.calls = 0

    def parse(self, pdf_bytes: bytes, filename: str) -> ParserOutput:
        self.calls += 1
        if self.error is not None:
            raise self.error
        assert self.output is not None
        return self.output


def make_paper() -> Paper:
    return Paper(
        id=uuid.uuid4(),
        filename="battery.pdf",
        object_path="papers/hash/battery.pdf",
        sha256="hash",
        status="UPLOADED",
        paper_metadata={},
    )


def make_document(title: str = "Docling Title") -> DocumentAST:
    source = SourceLocation(page_number=1)
    return DocumentAST(
        metadata=DocumentMetadata(title=title, page_count=1),
        text_blocks=[
            TextBlock(
                id="block-00001",
                kind=BlockKind.TITLE,
                text=title,
                source=source,
            ),
            TextBlock(
                id="block-00002",
                kind=BlockKind.PARAGRAPH,
                text="Battery body text.",
                source=source,
            ),
        ],
    )


def parser_output(name: str, document: object) -> ParserOutput:
    return ParserOutput(
        parser_name=name,
        parser_version="test-version",
        document=document,
    )


def test_parse_persists_merged_document_and_parser_attempts() -> None:
    paper = make_paper()
    session = FakeDbSession(paper)
    storage = FakeStorageClient()
    docling = StubParser("docling", parser_output("docling", make_document()))
    grobid_document = GrobidDocument(
        title="GROBID Title",
        abstract="Structured abstract.",
        authors=("Justin Lee",),
        section_titles=("Methods",),
        references=(Reference(id="reference-0001", text="Reference text"),),
    )
    grobid = StubParser("grobid", parser_output("grobid", grobid_document))
    fallback = StubParser("pymupdf", error=AssertionError("fallback should not run"))
    service = DocumentParserService(
        Settings(),
        session,
        storage_client=storage,
        docling_parser=docling,
        grobid_parser=grobid,
        fallback_parser=fallback,
    )

    response = service.parse(paper.id)

    assert response.status == "PARSED"
    assert response.parser_name == "docling+grobid"
    assert response.fallback_used is False
    assert paper.status == "PARSED"
    assert fallback.calls == 0
    assert storage.calls == [{"Bucket": "dapt-papers", "Key": paper.object_path}]
    assert session.latest_record is not None
    assert session.latest_record.ast_json["metadata"]["title"] == "GROBID Title"
    assert session.latest_record.ast_json["metadata"]["authors"] == ["Justin Lee"]
    assert len(session.latest_record.parser_metadata["attempts"]) == 2

    retrieved = service.get_document_ast(paper.id)
    assert retrieved.document_ast.metadata.title == "GROBID Title"
    assert retrieved.document_ast.references[0].text == "Reference text"


def test_parse_uses_pymupdf_when_primary_parsers_fail() -> None:
    paper = make_paper()
    session = FakeDbSession(paper)
    fallback = StubParser("pymupdf", parser_output("pymupdf", make_document("Fallback Title")))
    service = DocumentParserService(
        Settings(),
        session,
        storage_client=FakeStorageClient(),
        docling_parser=StubParser("docling", error=ParserError("docling failed")),
        grobid_parser=StubParser("grobid", error=ParserError("grobid failed")),
        fallback_parser=fallback,
    )

    response = service.parse(paper.id)

    assert response.status == "PARSED"
    assert response.parser_name == "pymupdf"
    assert response.fallback_used is True
    assert fallback.calls == 1
    assert session.latest_record.ast_json["metadata"]["title"] == "Fallback Title"
    assert [attempt["status"] for attempt in session.latest_record.parser_metadata["attempts"]] == [
        "FAILED",
        "FAILED",
        "SUCCEEDED",
    ]


def test_parse_records_structured_failure_when_no_layout_parser_succeeds() -> None:
    paper = make_paper()
    session = FakeDbSession(paper)
    service = DocumentParserService(
        Settings(),
        session,
        storage_client=FakeStorageClient(),
        docling_parser=StubParser("docling", error=ParserError("docling failed")),
        grobid_parser=StubParser("grobid", parser_output("grobid", GrobidDocument(None, None, (), (), ()))),
        fallback_parser=StubParser("pymupdf", error=ParserError("fallback failed")),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.parse(paper.id)

    assert exc_info.value.status_code == 422
    assert paper.status == "PARSE_FAILED"
    assert session.latest_record.status == "PARSE_FAILED"
    assert session.latest_record.error_json["code"] == "parse_failed"


def test_parse_records_structured_failure_when_ast_normalization_fails() -> None:
    paper = make_paper()
    session = FakeDbSession(paper)
    service = DocumentParserService(
        Settings(),
        session,
        storage_client=FakeStorageClient(),
        docling_parser=StubParser("docling", parser_output("docling", object())),
        grobid_parser=StubParser(
            "grobid",
            parser_output("grobid", GrobidDocument(None, None, (), (), ())),
        ),
        fallback_parser=StubParser("pymupdf"),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.parse(paper.id)

    assert exc_info.value.status_code == 422
    assert paper.status == "PARSE_FAILED"
    assert session.latest_record.status == "PARSE_FAILED"
    assert session.latest_record.error_json["code"] == "ast_normalization_failed"


def test_parse_records_failure_when_source_pdf_cannot_be_loaded() -> None:
    paper = make_paper()
    session = FakeDbSession(paper)
    storage_error = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "missing"}},
        "GetObject",
    )
    service = DocumentParserService(
        Settings(),
        session,
        storage_client=FakeStorageClient(error=storage_error),
        docling_parser=StubParser("docling"),
        grobid_parser=StubParser("grobid"),
        fallback_parser=StubParser("pymupdf"),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.parse(paper.id)

    assert exc_info.value.status_code == 503
    assert paper.status == "PARSE_FAILED"
    assert session.latest_record.error_json == {
        "code": "source_pdf_unavailable",
        "message": "Stored PDF could not be loaded from object storage.",
    }


def test_parse_rejects_unknown_paper() -> None:
    service = DocumentParserService(
        Settings(),
        FakeDbSession(None),
        storage_client=FakeStorageClient(),
        docling_parser=StubParser("docling"),
        grobid_parser=StubParser("grobid"),
        fallback_parser=StubParser("pymupdf"),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.parse(uuid.uuid4())

    assert exc_info.value.status_code == 404


def test_get_document_ast_returns_404_before_parsing() -> None:
    paper = make_paper()
    service = DocumentParserService(
        Settings(),
        FakeDbSession(paper),
        storage_client=FakeStorageClient(),
        docling_parser=StubParser("docling"),
        grobid_parser=StubParser("grobid"),
        fallback_parser=StubParser("pymupdf"),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.get_document_ast(paper.id)

    assert exc_info.value.status_code == 404
