import httpx

from app.core.config import Settings
from app.llm.contracts import LLMProvider
from app.llm.errors import UnsupportedProviderError
from app.llm.gateway import LLMGateway
from app.llm.providers import MockLLMProvider, OllamaProvider


def create_llm_gateway(
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
    primary_provider: LLMProvider | None = None,
    fallback_provider: LLMProvider | None = None,
) -> LLMGateway:
    provider = primary_provider or _create_configured_provider(settings, http_client=http_client)
    return LLMGateway(
        provider,
        fallback_provider=fallback_provider,
        external_fallback_enabled=settings.llm_external_fallback_enabled,
        max_retries=settings.llm_max_retries,
        retry_backoff_seconds=settings.llm_retry_backoff_seconds,
        circuit_failure_threshold=settings.llm_circuit_failure_threshold,
        circuit_recovery_seconds=settings.llm_circuit_recovery_seconds,
        default_temperature=settings.llm_temperature,
    )


def _create_configured_provider(
    settings: Settings,
    *,
    http_client: httpx.Client | None,
) -> LLMProvider:
    provider_name = settings.llm_provider.strip().lower()
    if provider_name == "ollama":
        return OllamaProvider(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            health_timeout_seconds=settings.llm_health_timeout_seconds,
            http_client=http_client,
        )
    if provider_name == "mock":
        return MockLLMProvider(model=settings.llm_model.strip() or "mock-model")
    raise UnsupportedProviderError(f"Unsupported LLM provider: {provider_name or '<empty>'}.")
