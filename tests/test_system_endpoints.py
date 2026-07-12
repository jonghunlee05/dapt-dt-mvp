from fastapi.testclient import TestClient

from app.api.routes import get_health_service
from app.main import create_app
from app.schemas.health import DependencyHealth, HealthResponse


class StubHealthService:
    def check(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="dapt-dt-mvp",
            version="0.1.0",
            environment="test",
            database=DependencyHealth(status="ok", latency_ms=1.0),
            redis=DependencyHealth(status="ok", latency_ms=1.0),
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
    assert "/version" in response.json()["paths"]
    assert "/papers/upload" in response.json()["paths"]
    assert "/papers/{paper_id}/parse" in response.json()["paths"]
    assert "/papers/{paper_id}/document-ast" in response.json()["paths"]
    assert "/papers/{paper_id}/classify-sections" in response.json()["paths"]
    assert "/papers/{paper_id}/experiments" in response.json()["paths"]
    assert "/experiments/{experiment_id}" in response.json()["paths"]
