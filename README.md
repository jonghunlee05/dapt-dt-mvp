# DAPT DT MVP

Backend and benchmark workspace for the DAPT digital-twin MVP.

## Local Stack

MVP-003 uses Docker Compose so the backend, database, Redis, and local S3-compatible storage run together without changing your local machine setup.

Start the stack:

```bash
docker compose up --build
```

Run database migrations:

```bash
docker compose run --rm api alembic upgrade head
```

Stop the stack:

```bash
docker compose down
```

## Local URLs

- API health: `http://localhost:8010/health`
- API version: `http://localhost:8010/version`
- Upload paper PDF: `http://localhost:8010/papers/upload`
- Parse uploaded paper: `http://localhost:8010/papers/{paper_id}/parse`
- Retrieve Document AST: `http://localhost:8010/papers/{paper_id}/document-ast`
- Classify paper sections: `http://localhost:8010/papers/{paper_id}/classify-sections`
- Create Experiment IR revision: `http://localhost:8010/papers/{paper_id}/experiments`
- Retrieve Experiment IR revision: `http://localhost:8010/experiments/{experiment_id}`
- OpenAPI JSON: `http://localhost:8010/openapi.json`
- Swagger UI: `http://localhost:8010/docs`
- MinIO console: `http://localhost:9011`
- GROBID API: `http://localhost:8070`

The Docker services use standard internal ports, but host ports are mapped away from common local development ports:

- FastAPI: `8010 -> 8000`
- PostgreSQL: `5433 -> 5432`
- Redis: `6380 -> 6379`
- MinIO API: `9010 -> 9000`
- MinIO console: `9011 -> 9001`
- GROBID API: `8070 -> 8070`
- GROBID health service: `8071 -> 8071`

GROBID uses its pinned CRF image for a smaller local footprint. On Apple Silicon, Docker runs
that amd64 image through emulation. Parsing continues through the local PyMuPDF fallback when
GROBID or Docling is unavailable. Downloaded Docling models persist in the `docling_cache` Docker
volume so container restarts do not repeat the first-run model download.

## Checks

```bash
docker compose run --rm api pytest
python3 tools/validate_benchmark.py
```

## PDF Upload Smoke Test

After the stack is running and migrations are applied, upload a PDF through Swagger UI or with curl:

```bash
curl -F "file=@benchmarks/battery_mvp/pdfs/BATT-001.pdf" http://localhost:8010/papers/upload
```

## Document Parsing Smoke Test

Use the `paper_id` returned by the upload endpoint:

```bash
curl -X POST http://localhost:8010/papers/<paper_id>/parse
curl http://localhost:8010/papers/<paper_id>/document-ast
```

## Section Classification Smoke Test

Classify the latest parsed Document AST. Rule-based classification works without external
credentials:

```bash
curl -X POST http://localhost:8010/papers/<paper_id>/classify-sections
```

To enable GPT-5.5 only for ambiguous headings, create the gitignored `.env` file and set
`DAPT_OPENAI_API_KEY`. The default model and timeout can be changed with
`DAPT_SECTION_CLASSIFIER_MODEL` and `DAPT_SECTION_CLASSIFIER_TIMEOUT_SECONDS`.

## Experiment IR Smoke Test

Create a revision from the canonical BATT-002 Experiment IR, then retrieve it with the returned
`experiment_id`:

```bash
curl -X POST \
  -H "Content-Type: application/json" \
  --data @benchmarks/battery_mvp/examples/BATT-002.experiment-ir.v0.1.json \
  http://localhost:8010/papers/<paper_id>/experiments

curl http://localhost:8010/experiments/<experiment_id>
```

Verify that the committed JSON Schema matches the Pydantic model:

```bash
python3 tools/export_experiment_ir_schema.py --check
```
