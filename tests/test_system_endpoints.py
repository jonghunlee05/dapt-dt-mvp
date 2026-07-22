from fastapi.testclient import TestClient

from app.api.routes import get_health_service
from app.main import create_app
from app.schemas.health import (
    DependencyHealth,
    HealthResponse,
    LLMCapabilitiesHealth,
    LLMHealthResponse,
    LLMModelHealth,
)


class StubHealthService:
    def check(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="dapt-dt-mvp",
            version="0.1.0",
            environment="test",
            database=DependencyHealth(status="ok", latency_ms=1.0),
            redis=DependencyHealth(status="ok", latency_ms=1.0),
            object_storage=DependencyHealth(status="ok", latency_ms=1.0),
            ollama=DependencyHealth(status="ok", latency_ms=1.0),
        )

    def check_llm(self) -> LLMHealthResponse:
        return LLMHealthResponse(
            status="ok",
            provider="ollama",
            external_fallback_enabled=False,
            runtime=DependencyHealth(status="ok", latency_ms=1.0),
            runtime_version="0.11.0",
            model=LLMModelHealth(
                name="benchmark-model",
                status="loaded",
                available=True,
                loaded=True,
            ),
            capabilities=LLMCapabilitiesHealth(
                text_generation=True,
                structured_generation=True,
                json_schema=True,
                usage_metadata=True,
            ),
        )


def test_health_returns_dependency_status() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: StubHealthService()
    client = TestClient(app)

    response = client.get("/health", headers={"X-Request-ID": "test-request-id"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request-id"
    assert response.json() == {
        "status": "ok",
        "service": "dapt-dt-mvp",
        "version": "0.1.0",
        "environment": "test",
        "database": {"status": "ok", "latency_ms": 1.0, "error": None},
        "redis": {"status": "ok", "latency_ms": 1.0, "error": None},
        "object_storage": {"status": "ok", "latency_ms": 1.0, "error": None},
        "ollama": {"status": "ok", "latency_ms": 1.0, "error": None},
    }


def test_llm_health_distinguishes_runtime_and_model_readiness() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: StubHealthService()
    client = TestClient(app)

    response = client.get("/health/llm")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "provider": "ollama",
        "external_fallback_enabled": False,
        "runtime": {"status": "ok", "latency_ms": 1.0, "error": None},
        "runtime_version": "0.11.0",
        "model": {
            "name": "benchmark-model",
            "status": "loaded",
            "available": True,
            "loaded": True,
            "error": None,
        },
        "capabilities": {
            "text_generation": True,
            "structured_generation": True,
            "json_schema": True,
            "usage_metadata": True,
        },
    }


def test_version_returns_service_metadata() -> None:
    client = TestClient(create_app())

    response = client.get("/version")

    assert response.status_code == 200
    assert response.json()["service"] == "dapt-dt-mvp"
    assert response.json()["version"] == "0.1.0"
    assert response.json()["api_version"] == "v0"


def test_openapi_includes_system_endpoints() -> None:
    client = TestClient(create_app())

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health" in response.json()["paths"]
    assert "/health/llm" in response.json()["paths"]
    assert "/version" in response.json()["paths"]
    assert "/papers/upload" in response.json()["paths"]
    assert "/papers/{paper_id}/parse" in response.json()["paths"]
    assert "/papers/{paper_id}/document-ast" in response.json()["paths"]
    assert "/papers/{paper_id}/classify-sections" in response.json()["paths"]
    assert "/papers/{paper_id}/experiments" in response.json()["paths"]
    assert "/experiments/{experiment_id}" in response.json()["paths"]
