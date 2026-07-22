# DAPT DT MVP

Backend and benchmark workspace for the DAPT digital-twin MVP.

## Local Stack

MVP-003 uses Docker Compose so the backend, database, Redis, local S3-compatible storage, and
Ollama runtime run together without external LLM credentials.

Start the CPU-only stack:

```bash
docker compose --profile cpu up --build
```

On a supported NVIDIA host, use the GPU profile instead. Do not enable both Ollama profiles at the
same time because they intentionally share the API port and model volume.

```bash
docker compose --profile gpu up --build
```

Run database migrations:

```bash
docker compose run --rm api alembic upgrade head
```

Stop the stack:

```bash
docker compose --profile cpu down
```

## Local URLs

- API health: `http://localhost:8010/health`
- Local LLM health: `http://localhost:8010/health/llm`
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
- Ollama API: `http://localhost:11434`

The Docker services use standard internal ports, but host ports are mapped away from common local development ports:

- FastAPI: `8010 -> 8000`
- PostgreSQL: `5433 -> 5432`
- Redis: `6380 -> 6379`
- MinIO API: `9010 -> 9000`
- MinIO console: `9011 -> 9001`
- GROBID API: `8070 -> 8070`
- GROBID health service: `8071 -> 8071`
- Ollama API: `11434 -> 11434`

GROBID uses its pinned CRF image for a smaller local footprint. On Apple Silicon, Docker runs
that amd64 image through emulation. Parsing continues through the local PyMuPDF fallback when
GROBID or Docling is unavailable. Downloaded Docling models persist in the `docling_cache` Docker
volume so container restarts do not repeat the first-run model download.

## Local LLM Runtime

Ollama model files persist in the `ollama_models` volume. The final default extraction model will
be selected by DAPT-MVP-026 benchmark results, so MVP-003 deliberately does not hard-code one.
Select and install the same model name locally:

```bash
# Add LLM_MODEL=<benchmark-approved-model> to .env, then run:
MODEL_NAME=replace-with-approved-model
docker compose --profile cpu exec ollama-cpu ollama pull "$MODEL_NAME"
```

For the GPU profile, replace `ollama-cpu` with `ollama-gpu`. Docker Desktop on macOS does not expose
Apple Metal acceleration to this Linux container, so use the CPU profile for the reproducible
container stack. CPU inference is supported but will be slower.

`GET /health` reports PostgreSQL, Redis, object-storage, and Ollama runtime readiness.
`GET /health/llm` separately reports whether the configured model is missing, available on disk,
or currently loaded, plus the configured provider's generation capabilities.

MVP-029 routes model work through one provider-neutral gateway. Ollama is the default provider and
the mock provider is available for deterministic tests. The gateway applies bounded retries,
exponential backoff, circuit breaking, JSON Schema validation, deterministic structured-output
repair, and usage/runtime metadata. `LLM_EXTERNAL_FALLBACK_ENABLED` defaults to `false`; external
providers and fallbacks cannot run silently or while that policy is disabled.

Gateway controls are configured through `.env`:

```text
LLM_PROVIDER=ollama
LLM_MODEL=<benchmark-approved-model>
LLM_TIMEOUT_SECONDS=180
LLM_MAX_RETRIES=2
LLM_RETRY_BACKOFF_SECONDS=0.5
LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD=3
LLM_CIRCUIT_BREAKER_RECOVERY_SECONDS=30
LLM_EXTERNAL_FALLBACK_ENABLED=false
```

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

When `LLM_MODEL` is configured, only ambiguous headings are sent through the provider gateway for
local structured classification. Without a configured model, unresolved headings remain visibly
`ambiguous`; rule-based classification continues to work. No external API key is required.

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
