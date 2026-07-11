import uuid

from fastapi.testclient import TestClient

from app.api.routes import get_document_parser_service
from app.main import create_app
from app.schemas.document_ast import (
    BlockKind,
    DocumentAST,
    DocumentASTResponse,
    DocumentMetadata,
    PaperParseResponse,
    SourceLocation,
    TextBlock,
)


class StubDocumentParserService:
    def __init__(self) -> None:
        self.paper_id = uuid.uuid4()
        self.document_ast_id = uuid.uuid4()

    def parse(self, paper_id: uuid.UUID) -> PaperParseResponse:
        assert paper_id == self.paper_id
        return PaperParseResponse(
            paper_id=paper_id,
            document_ast_id=self.document_ast_id,
            status="PARSED",
            parser_name="docling+grobid",
            parser_version="docling=test;grobid=test",
            fallback_used=False,
        )

    def get_document_ast(self, paper_id: uuid.UUID) -> DocumentASTResponse:
        assert paper_id == self.paper_id
        document = DocumentAST(
            metadata=DocumentMetadata(title="Battery Paper", page_count=1),
            text_blocks=[
                TextBlock(
                    id="block-00001",
                    kind=BlockKind.TITLE,
                    text="Battery Paper",
                    source=SourceLocation(page_number=1),
                )
            ],
        )
        return DocumentASTResponse(
            paper_id=paper_id,
            document_ast_id=self.document_ast_id,
            status="PARSED",
            parser_name="docling+grobid",
            parser_version="docling=test;grobid=test",
            fallback_used=False,
            document_ast=document,
        )


def test_parse_paper_endpoint_returns_ticket_contract() -> None:
    app = create_app()
    service = StubDocumentParserService()
    app.dependency_overrides[get_document_parser_service] = lambda: service
    client = TestClient(app)

    response = client.post(f"/papers/{service.paper_id}/parse")

    assert response.status_code == 201
    assert response.json() == {
        "paper_id": str(service.paper_id),
        "document_ast_id": str(service.document_ast_id),
        "status": "PARSED",
        "parser_name": "docling+grobid",
        "parser_version": "docling=test;grobid=test",
        "fallback_used": False,
    }


def test_get_document_ast_endpoint_returns_structured_document() -> None:
    app = create_app()
    service = StubDocumentParserService()
    app.dependency_overrides[get_document_parser_service] = lambda: service
    client = TestClient(app)

    response = client.get(f"/papers/{service.paper_id}/document-ast")

    assert response.status_code == 200
    payload = response.json()
    assert payload["paper_id"] == str(service.paper_id)
    assert payload["document_ast_id"] == str(service.document_ast_id)
    assert payload["status"] == "PARSED"
    assert payload["document_ast"]["metadata"]["title"] == "Battery Paper"
    assert payload["document_ast"]["text_blocks"][0]["source"]["page_number"] == 1


def test_parse_endpoint_rejects_invalid_paper_id() -> None:
    client = TestClient(create_app())

    response = client.post("/papers/not-a-uuid/parse")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
