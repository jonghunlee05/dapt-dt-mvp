import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.classifiers.sections import (
    LLMSectionDecision,
    OpenAISectionClassifier,
    SectionClassifier,
)
from app.core.config import Settings
from app.db.models import DocumentAST as DocumentASTRecord
from app.db.models import Paper
from app.schemas.document_ast import (
    BlockKind,
    DocumentAST,
    DocumentMetadata,
    Section,
    SourceLocation,
    TextBlock,
)
from app.schemas.section_classification import ClassificationMethod, SectionLabel
from app.services.section_classifier import SectionClassifierService


def make_document(headings: list[tuple[str, int]], title: str = "Battery Study") -> DocumentAST:
    sections: list[Section] = []
    blocks: list[TextBlock] = []
    for index, (heading, page_number) in enumerate(headings, start=1):
        section_id = f"section-{index:04d}"
        heading_block_id = f"block-{index * 2 - 1:05d}"
        body_block_id = f"block-{index * 2:05d}"
        sections.append(
            Section(
                id=section_id,
                title=heading,
                source=SourceLocation(page_number=page_number),
                block_ids=[heading_block_id, body_block_id],
            )
        )
        blocks.extend(
            [
                TextBlock(
                    id=heading_block_id,
                    kind=BlockKind.HEADING,
                    text=heading,
                    source=SourceLocation(page_number=page_number),
                    section_id=section_id,
                ),
                TextBlock(
                    id=body_block_id,
                    kind=BlockKind.PARAGRAPH,
                    text=f"Body for {heading}",
                    source=SourceLocation(page_number=page_number),
                    section_id=section_id,
                ),
            ]
        )
    return DocumentAST(
        metadata=DocumentMetadata(
            title=title, page_count=max((page for _, page in headings), default=1)
        ),
        sections=sections,
        text_blocks=blocks,
    )


@pytest.mark.parametrize(
    ("heading", "expected_label"),
    [
        ("Experimental Section", SectionLabel.METHODOLOGY),
        ("2. Materials and Methods", SectionLabel.METHODOLOGY),
        ("2.4 Electrochemical Measurements", SectionLabel.METHODOLOGY),
        ("2.3. COIN CELL ASSEMBLY:", SectionLabel.METHODOLOGY),
        ("2.6 Characterization", SectionLabel.METHODOLOGY),
        ("2.1 Cathode Materials", SectionLabel.MATERIALS),
        ("2.2 Preparation of LNCMO Cathode Materials", SectionLabel.MATERIALS),
        ("3. Results and Discussion", SectionLabel.RESULTS),
        ("3.3 Electrochemical Performances", SectionLabel.RESULTS),
    ],
)
def test_rule_classifier_matches_ticket_headings(
    heading: str,
    expected_label: SectionLabel,
) -> None:
    result = SectionClassifier().classify(make_document([(heading, 2)]))[0]

    assert result.label == expected_label
    assert result.confidence >= 0.95
    assert result.classification_method == ClassificationMethod.RULE


def test_rule_classifier_uses_numbered_parent_context() -> None:
    document = make_document(
        [
            ("2. Materials and Methods", 2),
            ("2.2 Laser Structuring", 3),
            ("3. Results and Discussion", 4),
            ("3.1 LNCMO Cathode Materials Based on Precursors", 5),
        ]
    )

    results = SectionClassifier().classify(document)

    assert [result.label for result in results] == [
        SectionLabel.METHODOLOGY,
        SectionLabel.METHODOLOGY,
        SectionLabel.RESULTS,
        SectionLabel.RESULTS,
    ]
    assert results[1].confidence == 0.90
    assert results[3].confidence == 0.90


def test_rule_classifier_uses_nearest_numbered_parent_context() -> None:
    document = make_document(
        [
            ("2. Materials and Methods", 2),
            ("2.1 Cathode Materials", 3),
            ("2.1.1 Composition Details", 4),
        ]
    )

    results = SectionClassifier().classify(document)

    assert results[2].label == SectionLabel.MATERIALS
    assert results[2].confidence == 0.90


def test_rule_classifier_prefers_explicit_materials_over_methodology_parent() -> None:
    results = SectionClassifier().classify(
        make_document([("2. Materials and Methods", 2), ("2.1 Cathode Materials", 3)])
    )

    assert results[0].label == SectionLabel.METHODOLOGY
    assert results[1].label == SectionLabel.MATERIALS
    assert results[1].confidence == 0.95


def test_rule_classifier_prefers_results_parent_for_characterization_subsection() -> None:
    results = SectionClassifier().classify(
        make_document([("3. Results", 5), ("3.1 Characterization of Electrodes", 6)])
    )

    assert results[1].label == SectionLabel.RESULTS
    assert results[1].confidence == 0.90


def test_rule_classifier_recovers_parser_contaminated_results_heading() -> None:
    heading = (
        "materials, careful tailoring is necessary. "
        "3.3. Electrochemical Performances of LNCMO Cathode Materials"
    )

    result = SectionClassifier().classify(make_document([(heading, 9)]))[0]

    assert result.label == SectionLabel.RESULTS
    assert result.confidence == 0.95
    assert "parser-contaminated" in result.reason


def test_rule_classifier_inherits_context_from_embedded_section_number() -> None:
    document = make_document(
        [
            ("3. Results", 5),
            ("electrodes. 3.2.3. Electrochemical Impedance Spectroscopy", 9),
        ]
    )

    result = SectionClassifier().classify(document)[1]

    assert result.label == SectionLabel.RESULTS
    assert result.confidence == 0.90


def test_rule_classifier_recognizes_formula_spacing_variation_in_document_title() -> None:
    heading = "Electrochemical Performance of Li(Ni0.6Mn0.2Co0.2)O2 Cathodes"
    document = make_document(
        [(heading, 1)],
        title="Electrochemical Performance of Li(Ni 0.6 Mn 0.2 Co 0.2 )O 2 Cathodes",
    )

    result = SectionClassifier().classify(document)[0]

    assert result.label == SectionLabel.UNSUPPORTED
    assert result.reason == "Matched the document title."


def test_classifier_preserves_multiple_methodology_sections() -> None:
    document = make_document(
        [
            ("2. Methods", 2),
            ("2.1 Cell Assembly", 3),
            ("S1. Supplementary Methods", 12),
        ]
    )

    results = SectionClassifier().classify(document)

    assert len(results) == 3
    assert all(result.label == SectionLabel.METHODOLOGY for result in results)
    assert [result.section_id for result in results] == [
        "section-0001",
        "section-0002",
        "section-0003",
    ]


def test_classifier_returns_section_text_and_page_range() -> None:
    section = Section(
        id="section-methods",
        title="2. Methods",
        source=SourceLocation(page_number=2),
        block_ids=["heading", "body", "body", "missing"],
    )
    document = DocumentAST(
        metadata=DocumentMetadata(title="Battery Study", page_count=4),
        sections=[section],
        text_blocks=[
            TextBlock(
                id="heading",
                kind=BlockKind.HEADING,
                text="2. Methods",
                source=SourceLocation(page_number=2),
                section_id=section.id,
            ),
            TextBlock(
                id="body",
                kind=BlockKind.PARAGRAPH,
                text="Cells were assembled and tested.",
                source=SourceLocation(page_number=4),
                section_id=section.id,
            ),
        ],
    )

    result = SectionClassifier().classify(document)[0]

    assert result.text == "2. Methods\n\nCells were assembled and tested."
    assert result.page_range.start == 2
    assert result.page_range.end == 4


def test_classifier_exposes_unsupported_and_ambiguous_sections() -> None:
    results = SectionClassifier().classify(
        make_document([("1. Introduction", 1), ("A Novel Protocol Overview", 2)])
    )

    assert results[0].label == SectionLabel.UNSUPPORTED
    assert results[0].classification_method == ClassificationMethod.RULE
    assert results[1].label == SectionLabel.AMBIGUOUS
    assert results[1].confidence == 0
    assert results[1].classification_method == ClassificationMethod.UNCLASSIFIED


class StubLLMClassifier:
    def __init__(self, decision: object | None = None, error: Exception | None = None) -> None:
        self.decision = decision
        self.error = error
        self.calls: list[dict[str, str | None]] = []

    def classify(self, **kwargs: str | None) -> object:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.decision


def test_llm_runs_only_for_ambiguous_sections() -> None:
    llm = StubLLMClassifier(
        decision=LLMSectionDecision(
            label=SectionLabel.MATERIALS,
            confidence=0.87,
            reason="The excerpt describes precursor preparation.",
        )
    )
    document = make_document([("2. Methods", 2), ("A Novel Protocol Overview", 3)])

    results = SectionClassifier(llm_classifier=llm).classify(document)

    assert len(llm.calls) == 1
    assert llm.calls[0]["heading"] == "A Novel Protocol Overview"
    assert results[0].classification_method == ClassificationMethod.RULE
    assert results[1].label == SectionLabel.MATERIALS
    assert results[1].confidence == 0.87
    assert results[1].classification_method == ClassificationMethod.LLM


def test_llm_receives_a_bounded_section_excerpt() -> None:
    llm = StubLLMClassifier(
        decision=LLMSectionDecision(
            label=SectionLabel.METHODOLOGY,
            confidence=0.81,
            reason="The excerpt describes a procedure.",
        )
    )
    document = make_document([("A Novel Protocol Overview", 2)])
    document.text_blocks[-1].text = "x" * 3000

    SectionClassifier(llm_classifier=llm).classify(document)

    assert len(llm.calls[0]["excerpt"]) == 2000


@pytest.mark.parametrize(
    "llm",
    [
        StubLLMClassifier(error=TimeoutError("timed out")),
        StubLLMClassifier(error=RuntimeError("API unavailable")),
        StubLLMClassifier(decision={"label": "results", "confidence": 2, "reason": "invalid"}),
        StubLLMClassifier(decision=None),
    ],
)
def test_llm_failure_or_invalid_output_remains_ambiguous(llm: StubLLMClassifier) -> None:
    result = SectionClassifier(llm_classifier=llm).classify(
        make_document([("A Novel Protocol Overview", 2)])
    )[0]

    assert result.label == SectionLabel.AMBIGUOUS
    assert result.confidence == 0
    assert result.classification_method == ClassificationMethod.UNCLASSIFIED
    assert "failed" in result.reason


class FakeResponses:
    def __init__(self) -> None:
        self.kwargs: dict | None = None

    def parse(self, **kwargs: object) -> object:
        self.kwargs = kwargs
        return SimpleNamespace(
            output_parsed={
                "label": "results",
                "confidence": 0.91,
                "reason": "The section reports measured capacity.",
            }
        )


def test_openai_adapter_requests_structured_output_without_storage() -> None:
    responses = FakeResponses()
    client = SimpleNamespace(responses=responses)
    classifier = OpenAISectionClassifier(
        api_key="test-key",
        model="gpt-5.5",
        timeout_seconds=5,
        client=client,
    )

    decision = classifier.classify(
        heading="Performance Evaluation",
        parent_heading=None,
        excerpt="The measured capacity was 141 mAh/g.",
    )

    assert decision.label == SectionLabel.RESULTS
    assert responses.kwargs["model"] == "gpt-5.5"
    assert responses.kwargs["store"] is False
    assert responses.kwargs["text_format"] is LLMSectionDecision


class RefusalResponses:
    def parse(self, **kwargs: object) -> object:
        return SimpleNamespace(output_parsed=None)


def test_openai_refusal_remains_visible_as_ambiguous() -> None:
    classifier = SectionClassifier(
        llm_classifier=OpenAISectionClassifier(
            api_key="test-key",
            model="gpt-5.5",
            timeout_seconds=5,
            client=SimpleNamespace(responses=RefusalResponses()),
        )
    )

    result = classifier.classify(make_document([("A Novel Protocol Overview", 2)]))[0]

    assert result.label == SectionLabel.AMBIGUOUS
    assert result.classification_method == ClassificationMethod.UNCLASSIFIED


class FakeScalarResult:
    def __init__(self, record: DocumentASTRecord | None) -> None:
        self.record = record

    def scalar_one_or_none(self) -> DocumentASTRecord | None:
        return self.record


class FakeDbSession:
    def __init__(self, paper: Paper | None, record: DocumentASTRecord | None) -> None:
        self.paper = paper
        self.record = record

    def get(self, model: type, record_id: uuid.UUID) -> Paper | None:
        if model is Paper and self.paper is not None and self.paper.id == record_id:
            return self.paper
        return None

    def execute(self, statement: object) -> FakeScalarResult:
        return FakeScalarResult(self.record)


def make_paper() -> Paper:
    return Paper(
        id=uuid.uuid4(),
        filename="battery.pdf",
        object_path="papers/hash/battery.pdf",
        sha256="hash",
        status="PARSED",
        paper_metadata={},
    )


def make_record(paper: Paper, document: DocumentAST, status: str = "PARSED") -> DocumentASTRecord:
    return DocumentASTRecord(
        id=uuid.uuid4(),
        paper_id=paper.id,
        parser_name="docling+grobid",
        parser_version="test",
        status=status,
        ast_json=document.model_dump(mode="json"),
        parser_metadata={},
    )


def test_service_classifies_latest_parsed_document_without_persistence() -> None:
    paper = make_paper()
    record = make_record(paper, make_document([("2. Methods", 2)]))
    service = SectionClassifierService(
        Settings(),
        FakeDbSession(paper, record),
        classifier=SectionClassifier(),
    )

    results = service.classify(paper.id)

    assert len(results) == 1
    assert results[0].label == SectionLabel.METHODOLOGY
    assert record.ast_json.get("section_classifications") is None


def test_service_without_openai_credentials_retains_ambiguous_label() -> None:
    paper = make_paper()
    record = make_record(paper, make_document([("A Novel Protocol Overview", 2)]))
    service = SectionClassifierService(
        Settings(DAPT_OPENAI_API_KEY=""),
        FakeDbSession(paper, record),
    )

    result = service.classify(paper.id)[0]

    assert result.label == SectionLabel.AMBIGUOUS
    assert result.classification_method == ClassificationMethod.UNCLASSIFIED


def test_service_rejects_unknown_paper() -> None:
    service = SectionClassifierService(
        Settings(),
        FakeDbSession(None, None),
        classifier=SectionClassifier(),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.classify(uuid.uuid4())

    assert exc_info.value.status_code == 404


@pytest.mark.parametrize("record_status", [None, "PARSING", "PARSE_FAILED"])
def test_service_requires_parsed_document(record_status: str | None) -> None:
    paper = make_paper()
    record = (
        make_record(paper, make_document([("2. Methods", 2)]), status=record_status)
        if record_status is not None
        else None
    )
    service = SectionClassifierService(
        Settings(),
        FakeDbSession(paper, record),
        classifier=SectionClassifier(),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.classify(paper.id)

    assert exc_info.value.status_code == 409


def test_service_rejects_document_without_sections() -> None:
    paper = make_paper()
    document = DocumentAST(metadata=DocumentMetadata(title="Battery Study", page_count=1))
    service = SectionClassifierService(
        Settings(),
        FakeDbSession(paper, make_record(paper, document)),
        classifier=SectionClassifier(),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.classify(paper.id)

    assert exc_info.value.status_code == 422


def test_service_rejects_invalid_document_ast() -> None:
    paper = make_paper()
    record = make_record(paper, make_document([("2. Methods", 2)]))
    record.ast_json = {"metadata": {"page_count": 0}}
    service = SectionClassifierService(
        Settings(),
        FakeDbSession(paper, record),
        classifier=SectionClassifier(),
    )

    with pytest.raises(HTTPException) as exc_info:
        service.classify(paper.id)

    assert exc_info.value.status_code == 422
