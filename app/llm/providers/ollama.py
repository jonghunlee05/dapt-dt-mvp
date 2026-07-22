import time
from typing import Any

import httpx

from app.llm.contracts import (
    LLMCallMetadata,
    LLMCapabilities,
    LLMGenerationRequest,
    LLMGenerationResult,
    LLMProviderHealth,
    LLMUsage,
    ModelHealth,
    RuntimeHealth,
)
from app.llm.errors import (
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderUnavailableError,
)


class OllamaProvider:
    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        timeout_seconds: float,
        health_timeout_seconds: float,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._model = model.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._health_timeout_seconds = health_timeout_seconds
        self._http_client = http_client

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def model(self) -> str:
        return self._model

    @property
    def is_external(self) -> bool:
        return False

    def capabilities(self) -> LLMCapabilities:
        return LLMCapabilities(
            text_generation=True,
            structured_generation=True,
            json_schema=True,
            usage_metadata=True,
        )

    def health(self) -> LLMProviderHealth:
        runtime, version_payload = self._health_request("/api/version")
        version = _string_value(version_payload, "version")
        runtime = runtime.model_copy(update={"version": version})
        if runtime.status != "ok":
            return LLMProviderHealth(
                status="unavailable",
                provider=self.name,
                runtime=runtime,
                model=ModelHealth(
                    name=self.model or None,
                    status="unavailable",
                    error="Ollama runtime is unavailable.",
                ),
            )
        if not self.model:
            return LLMProviderHealth(
                status="degraded",
                provider=self.name,
                runtime=runtime,
                model=ModelHealth(
                    name=None,
                    status="not_configured",
                    error="Set LLM_MODEL to a locally installed benchmark-approved model.",
                ),
            )

        tags_health, tags = self._health_request("/api/tags")
        if tags_health.status != "ok":
            return LLMProviderHealth(
                status="degraded",
                provider=self.name,
                runtime=runtime,
                model=ModelHealth(
                    name=self.model,
                    status="unavailable",
                    error=tags_health.error,
                ),
            )

        loaded_health, loaded_payload = self._health_request("/api/ps")
        available = _contains_model(tags, self.model)
        loaded = (
            _contains_model(loaded_payload, self.model) if loaded_health.status == "ok" else None
        )
        available = available or loaded is True
        if not available:
            model_status = "missing"
        elif loaded is True:
            model_status = "loaded"
        else:
            model_status = "available"

        status = (
            "ok" if model_status in {"available", "loaded"} and loaded is not None else "degraded"
        )
        return LLMProviderHealth(
            status=status,
            provider=self.name,
            runtime=runtime,
            model=ModelHealth(
                name=self.model,
                status=model_status,
                available=available,
                loaded=loaded,
                error=loaded_health.error if loaded_health.status != "ok" else None,
            ),
        )

    def generate(self, request: LLMGenerationRequest) -> LLMGenerationResult:
        if not self.model:
            raise ProviderConfigurationError("LLM_MODEL must be configured before generation.")

        body: dict[str, Any] = {
            "model": self.model,
            "messages": [message.model_dump(mode="json") for message in request.messages],
            "stream": False,
            "options": {"temperature": request.temperature},
        }
        if request.response_schema is not None:
            body["format"] = request.response_schema

        start = time.perf_counter()
        try:
            response = self._request(
                "POST",
                "/api/chat",
                timeout=self._timeout_seconds,
                json=body,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise ProviderUnavailableError(exc.__class__.__name__) from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if status_code == 429 or status_code >= 500:
                raise ProviderUnavailableError(f"Ollama returned HTTP {status_code}.") from exc
            raise ProviderRequestError(f"Ollama returned HTTP {status_code}.") from exc
        except (ValueError, TypeError) as exc:
            raise ProviderRequestError("Ollama returned an invalid JSON response.") from exc

        if not isinstance(payload, dict):
            raise ProviderRequestError("Ollama response must be a JSON object.")
        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderRequestError("Ollama response did not contain generated text.")

        input_tokens = _integer_value(payload, "prompt_eval_count")
        output_tokens = _integer_value(payload, "eval_count")
        total_tokens = (
            input_tokens + output_tokens
            if input_tokens is not None and output_tokens is not None
            else None
        )
        return LLMGenerationResult(
            text=content,
            usage=LLMUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
            ),
            metadata=LLMCallMetadata(
                provider=self.name,
                model=_string_value(payload, "model") or self.model,
                runtime_ms=round((time.perf_counter() - start) * 1000, 2),
            ),
        )

    def _health_request(self, path: str) -> tuple[RuntimeHealth, dict[str, Any] | None]:
        start = time.perf_counter()
        try:
            response = self._request(
                "GET",
                path,
                timeout=self._health_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Health response must be a JSON object.")
            return (
                RuntimeHealth(
                    status="ok",
                    latency_ms=round((time.perf_counter() - start) * 1000, 2),
                ),
                payload,
            )
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            return (
                RuntimeHealth(
                    status="unavailable",
                    latency_ms=round((time.perf_counter() - start) * 1000, 2),
                    error=exc.__class__.__name__,
                ),
                None,
            )

    def _request(
        self,
        method: str,
        path: str,
        *,
        timeout: float,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        url = f"{self._base_url}{path}"
        if self._http_client is not None:
            return self._http_client.request(method, url, timeout=timeout, json=json)
        with httpx.Client(timeout=timeout) as client:
            return client.request(method, url, json=json)


def _contains_model(payload: dict[str, Any] | None, configured_model: str) -> bool:
    if payload is None:
        return False
    models = payload.get("models", [])
    if not isinstance(models, list):
        return False
    candidates: set[str] = set()
    for item in models:
        if not isinstance(item, dict):
            continue
        for key in ("name", "model"):
            value = item.get(key)
            if isinstance(value, str):
                candidates.add(value)
    configured_aliases = {configured_model, _with_latest_tag(configured_model)}
    return any(
        candidate in configured_aliases or _with_latest_tag(candidate) in configured_aliases
        for candidate in candidates
    )


def _with_latest_tag(model: str) -> str:
    return model if ":" in model else f"{model}:latest"


def _string_value(payload: dict[str, Any] | None, key: str) -> str | None:
    value = payload.get(key) if payload else None
    return str(value) if value is not None else None


def _integer_value(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
