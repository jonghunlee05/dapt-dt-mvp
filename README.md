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
- OpenAPI JSON: `http://localhost:8010/openapi.json`
- Swagger UI: `http://localhost:8010/docs`
- MinIO console: `http://localhost:9011`

The Docker services use standard internal ports, but host ports are mapped away from common local development ports:

- FastAPI: `8010 -> 8000`
- PostgreSQL: `5433 -> 5432`
- Redis: `6380 -> 6379`
- MinIO API: `9010 -> 9000`
- MinIO console: `9011 -> 9001`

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
