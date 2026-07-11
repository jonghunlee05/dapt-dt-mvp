# DAPT-MVP-005 - Parse PDF into Document AST

Status: ready for review
Date: 2026-07-11
Epic: Paper Ingestion
Priority: P0
Estimate: 5-8 days
Depends on: DAPT-MVP-004

## Goal

Convert an uploaded research paper PDF into a persistent structured document with sections,
text blocks, tables, figures, captions, equations, references, and page-level provenance.

## Implementation

Primary artifacts:

- `app/schemas/document_ast.py`
- `app/parsers/docling.py`
- `app/parsers/grobid.py`
- `app/parsers/pymupdf.py`
- `app/services/document_parser.py`
- `tests/test_document_ast_api.py`
- `tests/test_document_parser.py`
- `tests/test_parser_adapters.py`

Docling is the primary layout-aware parser. GROBID processes the same PDF through
`/api/processFulltextDocument` and enriches the normalized AST with scientific title, abstract,
authors, section headings, and references. PyMuPDF runs as a local fallback whenever Docling or
GROBID fails. For tables, Docling supplies the grid and cell bounding boxes while PyMuPDF aligns
native PDF words to those boxes. This avoids neighboring header and row text being merged into a
cell. Missing table-caption links are recovered from the nearest same-page table caption. Every
parser attempt records its name, version, runtime, warnings, and error.

The normalized Document AST is schema version `0.1`. Every text block requires a one-based page
number and may also include a bounding box. Tables, figures, equations, and references retain
source locations when their parser provides them.

## Persistence

Each parse request creates a `document_ast` record and updates the paper through these states:

`UPLOADED -> PARSING -> PARSED`

If no parser can produce page-level text, the final state is `PARSE_FAILED`. The record stores a
structured error and all parser attempts. A migration adds `parser_metadata` without changing or
removing existing paper records.

## API

- `POST /papers/{paper_id}/parse`
- `GET /papers/{paper_id}/document-ast`

Successful parse response:

```json
{
  "paper_id": "uuid",
  "document_ast_id": "uuid",
  "status": "PARSED",
  "parser_name": "docling+grobid",
  "parser_version": "docling=2.x;grobid=0.9.0",
  "fallback_used": false
}
```

The retrieval response includes the same parse metadata, parser attempts, structured error when
applicable, and the complete `document_ast` object.

## Acceptance Criteria

- [x] Parser extracts title, abstract, section hierarchy, references, and body text.
- [x] Tables and figures retain captions when detected.
- [x] Every text block includes a page number and optional bounding box.
- [x] Paper status updates to `PARSED` or `PARSE_FAILED` with a structured error.
- [x] Parsed output and parser attempt metadata persist in PostgreSQL.
- [x] Docling and GROBID failures activate the PyMuPDF fallback.

## Validation

The automated suite passes 25 tests covering API contracts, parser normalization, table-cell
alignment, table-caption recovery, page provenance, parser failures, fallback selection, storage
failures, status transitions, and existing upload/system behavior. Ruff, Docker Compose
validation, an empty-database migration, and the DAPT-MVP-002 benchmark validator also pass.

The live BATT-002 parse completed with Docling 2.112.0 and GROBID 0.9.0 without fallback. Its
persisted AST contains 16 pages, 25 sections, 222 text blocks, 3 tables, 13 figures, 1 equation,
and 34 references. All 222 text blocks include page provenance. After table-alignment validation,
its three tables retain shapes 13x5, 10x4, and 3x10.

The live BATT-003 parse also completed without fallback. Its two tables retain their complete
captions and exact source values with shapes 6x5 and 5x6.
