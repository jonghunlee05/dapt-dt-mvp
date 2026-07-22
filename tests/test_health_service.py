from collections.abc import Mapping
from typing import Any

import httpx
import pytest
from botocore.exceptions import ClientError

from app.core.config import Settings
from app.services.health import HealthService


class HealthyStorageClient:
    def head_bucket(self, *, Bucket: str) -> None:
        assert Bucket == "dapt-papers"


class FailingStorageClient:
    def head_bucket(self, *, Bucket: str) -> None:
        raise ClientError(
            {"Error": {"Code": "NoSuchBucket", "Message": Bucket}},
            "HeadBucket",
        )


def _settings(*, model: str = "benchmark-model", provider: str = "ollama") -> Settings:
    return Settings(
        _env_file=None,
        LLM_PROVIDER=provider,
        LLM_MODEL=model,
        OLLAMA_BASE_URL="http://ollama:11434",
    )


def _http_client(responses: Mapping[str, Any]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        response = responses.get(request.url.path)
        if isinstance(response, Exception):
            raise response
        if response is None:
            return httpx.Response(404, request=request)
        return httpx.Response(200, json=response, request=request)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_local_llm_settings_are_safe_by_default() -> None:
    assert Settings.model_fields["llm_provider"].default == "ollama"
    assert Settings.model_fields["llm_model"].default == ""
    assert Settings.model_fields["ollama_base_url"].default == "http://ollama:11434"
    assert Settings.model_fields["llm_external_fallback_enabled"].default is False
    assert Settings.model_fields["llm_max_retries"].default == 2
    assert Settings.model_fields["llm_circuit_failure_threshold"].default == 3


@pytest.mark.parametrize(
    ("available_models", "loaded_models", "expected_status", "expected_loaded"),
    [
        ([{"name": "benchmark-model:latest"}], [], "available", False),
        (
            [{"name": "benchmark-model:latest"}],
            [{"model": "benchmark-model:latest"}],
            "loaded",
            True,
        ),
        ([], [], "missing", False),
    ],
)
def test_llm_health_reports_model_state(
    available_models: list[dict[str, str]],
    loaded_models: list[dict[str, str]],
    expected_status: str,
    expected_loaded: bool,
) -> None:
    client = _http_client(
        {
            "/api/version": {"version": "0.11.0"},
            "/api/tags": {"models": available_models},
            "/api/ps": {"models": loaded_models},
        }
    )
    service = HealthService(_settings(), http_client=client)

    result = service.check_llm()

    assert result.provider == "ollama"
    assert result.runtime.status == "ok"
    assert result.runtime_version == "0.11.0"
    assert result.model.name == "benchmark-model"
    assert result.model.status == expected_status
    assert result.model.available is (expected_status != "missing")
    assert result.model.loaded is expected_loaded
    assert result.status == ("degraded" if expected_status == "missing" else "ok")
    client.close()


def test_llm_health_exposes_model_not_configured() -> None:
    client = _http_client({"/api/version": {"version": "0.11.0"}})
    service = HealthService(_settings(model=""), http_client=client)

    result = service.check_llm()

    assert result.status == "degraded"
    assert result.model.status == "not_configured"
    assert result.model.available is None
    assert result.model.loaded is None
    client.close()


def test_llm_health_exposes_runtime_unavailable() -> None:
    request = httpx.Request("GET", "http://ollama:11434/api/version")
    client = _http_client({"/api/version": httpx.ConnectError("offline", request=request)})
    service = HealthService(_settings(), http_client=client)

    result = service.check_llm()

    assert result.status == "unavailable"
    assert result.runtime.status == "unavailable"
    assert result.model.status == "unavailable"
    client.close()


def test_llm_health_exposes_unsupported_provider() -> None:
    service = HealthService(_settings(provider="hosted-reference"))

    result = service.check_llm()

    assert result.status == "unsupported"
    assert result.runtime.status == "not_checked"
    assert result.model.status == "not_checked"


def test_object_storage_health_checks_configured_bucket() -> None:
    healthy = HealthService(_settings(), storage_client=HealthyStorageClient())
    failing = HealthService(_settings(), storage_client=FailingStorageClient())

    assert healthy._check_object_storage().status == "ok"
    assert failing._check_object_storage().status == "unavailable"
