# DAPT-MVP-003 - Backend Skeleton, Database, and Local Dev Stack

Status: ready for review
Date: 2026-07-22
Epic: Infrastructure
Priority: P0
Estimate: 5-8 days
Depends on: DAPT-MVP-001, DAPT-MVP-002

## Goal

Create the core backend application that ingestion, extraction, simulation, and environment services will use.

## Implementation

Primary artifacts:

- `app/main.py`
- `app/api/routes.py`
- `app/core/*.py`
- `app/db/models.py`
- `app/db/migrations/*`
- `docker-compose.yml`
- `Dockerfile`
- `pyproject.toml`
- `.env.example`
- `README.md`

The backend starts with FastAPI, PostgreSQL, Redis, MinIO, Ollama, Alembic, shared configuration,
request IDs, structured error responses, and health/version endpoints. Ollama is runtime
infrastructure only in this ticket; DAPT-MVP-029 implements provider adapters and generation calls.

Ollama has mutually exclusive `cpu` and `gpu` Compose profiles. Both use the same persistent model
volume and the `ollama` network alias, so application configuration does not change between
profiles. The GPU profile targets supported NVIDIA container runtimes.

## Local Ports

The Docker services use standard internal ports, but host ports are mapped to avoid the user's existing Oasis and PostgreSQL services:

- FastAPI: `8010 -> 8000`
- PostgreSQL: `5433 -> 5432`
- Redis: `6380 -> 6379`
- MinIO API: `9010 -> 9000`
- MinIO console: `9011 -> 9001`
- Ollama API: `11434 -> 11434`

## API

- `GET /health`
- `GET /health/llm`
- `GET /version`
- `GET /openapi.json`

`GET /health` reports PostgreSQL, Redis, object storage, and Ollama runtime readiness.
`GET /health/llm` distinguishes runtime availability from model state: not configured, missing,
available on disk, or loaded in memory.

## Local LLM Configuration

- `LLM_PROVIDER=ollama`
- `LLM_MODEL=` is intentionally unset until DAPT-MVP-026 selects a benchmark-approved model.
- `OLLAMA_BASE_URL=http://ollama:11434`
- `LLM_EXTERNAL_FALLBACK_ENABLED=false`
- `LLM_TIMEOUT_SECONDS=180`
- `LLM_HEALTH_TIMEOUT_SECONDS=2`
- `LLM_MAX_RETRIES=2`
- `LLM_TEMPERATURE=0`

The default deployment has no mandatory external API credential and cannot silently fall back to
a hosted provider. Provider execution and fallback enforcement are implemented by DAPT-MVP-029.

## Database Tables

The first Alembic migration creates:

- `papers`
- `document_ast`
- `experiments`
- `simulation_runs`
- `virtual_environments`
- `scenarios`

These are skeleton tables for the MVP pipeline. Later tickets can add stricter service-specific columns and constraints.

## Acceptance Criteria

- [x] Python FastAPI service exists with health endpoint and OpenAPI docs.
- [x] PostgreSQL, Redis, MinIO/S3-compatible object storage, and Ollama are defined in Docker Compose.
- [x] Ollama has a persistent model volume plus CPU-only and optional NVIDIA GPU profiles.
- [x] Alembic migration creates the core MVP tables.
- [x] Common configuration includes provider, model, timeout, retry, inference, and fallback policy.
- [x] `GET /health` returns service, database, Redis, object-storage, and Ollama status.
- [x] `GET /health/llm` distinguishes runtime readiness from model availability/loading state.
- [x] The complete CPU stack starts with one command and requires no external LLM API key.
- [x] A benchmark-approved model can be selected through environment configuration.
- [x] CPU-only development and its slower inference behavior are documented.
- [x] `GET /version` returns service version metadata.
- [x] OpenAPI docs are available through FastAPI.
