import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.routes import get_section_classifier_service
from app.main import create_app
from app.schemas.section_classification import (
    ClassificationMethod,
    PageRange,
    SectionClassification,
    SectionLabel,
)


class StubSectionClassifierService:
    def __init__(self) -> None:
        self.paper_id = uuid.uuid4()

    def classify(self, paper_id: uuid.UUID) -> list[SectionClassification]:
        assert paper_id == self.paper_id
        return [
            SectionClassification(
                section_id="section-0003",
                heading="2. Materials and Methods",
                label=SectionLabel.METHODOLOGY,
                confidence=0.99,
                page_range=PageRange(start=2, end=4),
                text="2. Materials and Methods\n\nCells were assembled.",
                classification_method=ClassificationMethod.RULE,
                reason="Matched a methodology heading rule.",
            )
        ]


def test_classify_sections_endpoint_returns_ticket_contract() -> None:
    app = create_app()
    service = StubSectionClassifierService()
    app.dependency_overrides[get_section_classifier_service] = lambda: service
    client = TestClient(app)

    response = client.post(f"/papers/{service.paper_id}/classify-sections")

    assert response.status_code == 200
    assert response.json() == [
        {
            "section_id": "section-0003",
            "heading": "2. Materials and Methods",
            "label": "methodology",
            "confidence": 0.99,
            "page_range": {"start": 2, "end": 4},
            "text": "2. Materials and Methods\n\nCells were assembled.",
            "classification_method": "rule",
            "reason": "Matched a methodology heading rule.",
        }
    ]


def test_classify_sections_endpoint_rejects_invalid_paper_id() -> None:
    client = TestClient(create_app())

    response = client.post("/papers/not-a-uuid/classify-sections")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


class ErrorSectionClassifierService:
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail

    def classify(self, paper_id: uuid.UUID) -> list[SectionClassification]:
        raise HTTPException(status_code=self.status_code, detail=self.detail)


@pytest.mark.parametrize(
    ("status_code", "detail"),
    [
        (404, "Paper not found."),
        (409, "Paper must be parsed before its sections can be classified."),
        (422, "The latest Document AST contains no sections to classify."),
    ],
)
def test_classify_sections_endpoint_returns_service_errors(
    status_code: int,
    detail: str,
) -> None:
    app = create_app()
    service = ErrorSectionClassifierService(status_code, detail)
    app.dependency_overrides[get_section_classifier_service] = lambda: service
    client = TestClient(app)

    response = client.post(f"/papers/{uuid.uuid4()}/classify-sections")

    assert response.status_code == status_code
    assert response.json()["error"]["message"] == detail
