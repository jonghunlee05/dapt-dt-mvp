import json

import httpx
import pytest

from app.llm.contracts import LLMGenerationRequest, LLMMessage, MessageRole
from app.llm.errors import ProviderRequestError, ProviderUnavailableError
from app.llm.providers import OllamaProvider


def _provider(handler: httpx.MockTransport) -> tuple[OllamaProvider, httpx.Client]:
    client = httpx.Client(transport=handler)
    return (
        OllamaProvider(
            model="battery-model",
            base_url="http://ollama:11434",
            timeout_seconds=10,
            health_timeout_seconds=1,
            http_client=client,
        ),
        client,
    )


def test_ollama_generation_uses_chat_json_schema_and_records_usage() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "battery-model:latest",
                "message": {"role": "assistant", "content": '{"label":"results"}'},
                "prompt_eval_count": 15,
                "eval_count": 4,
            },
            request=request,
        )

    provider, client = _provider(httpx.MockTransport(handler))
    request = LLMGenerationRequest(
        messages=[LLMMessage(role=MessageRole.USER, content="Classify")],
        response_schema={"type": "object"},
        temperature=0.2,
    )

    result = provider.generate(request)

    assert captured == {
        "model": "battery-model",
        "messages": [{"role": "user", "content": "Classify"}],
        "stream": False,
        "options": {"temperature": 0.2},
        "format": {"type": "object"},
    }
    assert result.text == '{"label":"results"}'
    assert result.metadata.provider == "ollama"
    assert result.metadata.model == "battery-model:latest"
    assert result.usage.input_tokens == 15
    assert result.usage.output_tokens == 4
    assert result.usage.total_tokens == 19
    client.close()


@pytest.mark.parametrize(
    ("tags", "loaded", "expected_status", "expected_loaded"),
    [
        ([{"name": "battery-model:latest"}], [], "available", False),
        (
            [{"name": "battery-model:latest"}],
            [{"model": "battery-model:latest"}],
            "loaded",
            True,
        ),
        ([], [], "missing", False),
    ],
)
def test_ollama_health_distinguishes_runtime_and_model_state(
    tags: list[dict[str, str]],
    loaded: list[dict[str, str]],
    expected_status: str,
    expected_loaded: bool,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payloads = {
            "/api/version": {"version": "0.32.1"},
            "/api/tags": {"models": tags},
            "/api/ps": {"models": loaded},
        }
        return httpx.Response(200, json=payloads[request.url.path], request=request)

    provider, client = _provider(httpx.MockTransport(handler))

    result = provider.health()

    assert result.runtime.status == "ok"
    assert result.runtime.version == "0.32.1"
    assert result.model.status == expected_status
    assert result.model.loaded is expected_loaded
    client.close()


def test_ollama_health_exposes_runtime_failure_without_querying_models() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(503, request=request)

    provider, client = _provider(httpx.MockTransport(handler))

    result = provider.health()

    assert result.status == "unavailable"
    assert result.runtime.status == "unavailable"
    assert result.model.status == "unavailable"
    assert paths == ["/api/version"]
    client.close()


def test_ollama_timeout_is_reported_as_retryable_unavailability() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider, client = _provider(httpx.MockTransport(handler))
    request = LLMGenerationRequest(messages=[LLMMessage(role=MessageRole.USER, content="Generate")])

    with pytest.raises(ProviderUnavailableError):
        provider.generate(request)

    client.close()


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [(400, ProviderRequestError), (429, ProviderUnavailableError), (503, ProviderUnavailableError)],
)
def test_ollama_generation_classifies_http_failures(
    status_code: int,
    error_type: type[Exception],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, request=request)

    provider, client = _provider(httpx.MockTransport(handler))
    request = LLMGenerationRequest(messages=[LLMMessage(role=MessageRole.USER, content="Generate")])

    with pytest.raises(error_type):
        provider.generate(request)

    client.close()
