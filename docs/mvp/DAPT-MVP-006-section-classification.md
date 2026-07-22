# DAPT-MVP-006 - Extract Methodology, Materials, and Results Sections

Status: ready for review
Date: 2026-07-22
Epic: Paper Ingestion
Priority: P0
Estimate: 3-5 days
Depends on: DAPT-MVP-005, DAPT-MVP-029

## Goal

Identify the parsed paper sections needed to reconstruct an experiment and compare it with the
reported results. Classifications retain the source heading, extracted section text, confidence,
page range, method, and an explanation so uncertain decisions remain visible.

## Implementation

Primary artifacts:

- `app/classifiers/sections.py`
- `app/schemas/section_classification.py`
- `app/services/section_classifier.py`
- `tests/test_section_classifier.py`
- `tests/test_section_classification_api.py`

The classifier reads the latest successfully parsed Document AST and evaluates every section on
request. Normalized rules classify experimental, methods, materials, results, electrochemical
measurements, cell assembly, characterization, and material-preparation headings. Numbered parent
context classifies generic subsections while preserving each subsection as an independent result.
Parser-contaminated headings can recover embedded numbered headings.

Known irrelevant headings are returned as `unsupported`. Unresolved headings are returned as
`ambiguous`; they are never silently discarded. When `LLM_MODEL` is configured, only ambiguous
headings are sent through the DAPT-MVP-029 provider gateway. The request contains the heading,
parent context, and a bounded section excerpt. Ollama is the default local provider, structured
responses are validated with Pydantic, and timeout, malformed-output, or provider failures fall
back to the visible `ambiguous` result.

Classifications are computed on demand. This ticket does not modify the Document AST, create a
database record, or add a migration.

## API

- `POST /papers/{paper_id}/classify-sections`

Successful response:

```json
[
  {
    "section_id": "section-0004",
    "heading": "2. Materials and Methods",
    "label": "methodology",
    "confidence": 0.99,
    "page_range": { "start": 2, "end": 3 },
    "text": "...",
    "classification_method": "rule",
    "reason": "Matched a methodology heading rule."
  }
]
```

Failure responses:

- `404` when the paper does not exist.
- `409` when no successful parse is available.
- `422` when the latest AST is invalid or contains no sections.

Swagger exposes the complete response contract and extracted section text for inspection. A
dedicated application UI remains deferred to the later UI ticket.

## Acceptance Criteria

- [x] Methodology, materials, and results sections are labeled on benchmark papers.
- [x] Every section includes confidence, page-range provenance, method, and reason.
- [x] Unsupported and ambiguous sections remain visible in the response.
- [x] Extracted section text follows the Document AST's ordered `block_ids`.
- [x] Multiple methodology and supplementary sections remain independent.
- [x] Optional local-model classification is limited to ambiguous headings and fails visibly.
- [x] The API contract is available through Swagger for inspection.

## Validation

The complete automated suite passes 65 tests. Coverage includes normalized and contaminated
headings, nearest numbered-parent inheritance, independent supplementary sections, text and page
provenance, all supported labels, confidence constraints, optional LLM routing and failures, API
error contracts, no persistence, and existing system, upload, and parser behavior.

Repository-wide Ruff lint, ticket-scoped Ruff formatting, Docker Compose validation, a fresh API
image build, and the DAPT-MVP-002 benchmark validator all pass. The benchmark validator confirms
20 local PDFs, 15 supported labels, and 5 intentionally unsupported papers.

Live rule-based requests return `200` for both parsed benchmark records. BATT-002 returns 25
sections: 7 methodology, 1 materials, 12 results, 4 unsupported, and 1 ambiguous parser-noise
section. BATT-003 returns 13 sections: 2 methodology, 2 materials, 5 results, and 4 unsupported.
Every returned item contains nonempty section text and a valid page range. The optional local-model
path is covered through the mock provider and gateway structured-output tests; no external LLM
request is required or enabled.
