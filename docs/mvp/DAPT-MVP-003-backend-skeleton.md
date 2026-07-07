# DAPT-MVP-003 - Backend Skeleton, Database, and Local Dev Stack

Status: ready for service implementation
Date: 2026-07-07
Epic: Infrastructure
Priority: P0
Estimate: 3-5 days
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

The backend starts with FastAPI, PostgreSQL, Redis, MinIO, Alembic, shared configuration, request IDs, structured error responses, and health/version endpoints.

## Local Ports

The Docker services use standard internal ports, but host ports are mapped to avoid the user's existing Oasis and PostgreSQL services:

- FastAPI: `8010 -> 8000`
- PostgreSQL: `5433 -> 5432`
- Redis: `6380 -> 6379`
- MinIO API: `9010 -> 9000`
- MinIO console: `9011 -> 9001`

## API

- `GET /health`
- `GET /version`
- `GET /openapi.json`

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
- [x] PostgreSQL, Redis, and MinIO/S3-compatible object storage are defined in Docker Compose.
- [x] Alembic migration creates the core MVP tables.
- [x] Common configuration, request IDs, logging, and error format exist.
- [x] `GET /health` returns service, database, and Redis status.
- [x] `GET /version` returns service version metadata.
- [x] OpenAPI docs are available through FastAPI.
