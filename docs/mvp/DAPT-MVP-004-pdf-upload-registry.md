# DAPT-MVP-004 - PDF Upload and Paper Registry

Status: ready for review
Date: 2026-07-11
Epic: Paper Ingestion
Priority: P0
Estimate: 2-3 days
Depends on: DAPT-MVP-003

## Goal

Allow a user to upload a research paper PDF and create a persistent paper record.

## Implementation

Primary artifacts:

- `app/api/routes.py`
- `app/db/session.py`
- `app/schemas/papers.py`
- `app/services/papers.py`
- `tests/test_paper_upload.py`

The backend now exposes `POST /papers/upload` as a multipart upload endpoint. The endpoint accepts a PDF file, validates the PDF filename and header, calculates the file SHA-256 hash, checks for an existing `papers.sha256` match, stores new raw PDFs in MinIO, and creates a persistent `papers` record with `UPLOADED` status.

MVP-003 already created the `papers` table with filename, object path, SHA-256 hash, parse status, metadata, and timestamps. MVP-004 reuses that table; `created_at` is the upload timestamp.

## API

- `POST /papers/upload`

Successful first upload response:

```json
{
  "paper_id": "uuid",
  "status": "UPLOADED",
  "duplicate_of": null
}
```

Duplicate upload response:

```json
{
  "paper_id": "existing-paper-uuid",
  "status": "UPLOADED",
  "duplicate_of": "existing-paper-uuid"
}
```

## Acceptance Criteria

- [x] User can upload a PDF from the API or Swagger UI.
- [x] PDF is stored in MinIO object storage.
- [x] Duplicate PDFs are detected by SHA-256 hash.
- [x] Paper record status starts as `UPLOADED`.
- [x] API returns `paper_id`, `status`, and `duplicate_of`.
