import pytest
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.llm.contracts import LLMCapabilities, LLMGatewayProtocol, LLMMessage, MessageRole
from app.llm.errors import (
    CircuitOpenError,
    ExternalProviderDisabledError,
    ProviderCapabilityError,
    ProviderRequestError,
    ProviderUnavailableError,
    StructuredOutputError,
    UnsupportedProviderError,
)
from app.llm.factory import create_llm_gateway
from app.llm.gateway import LLMGateway
from app.llm.providers import MockLLMProvider


class Decision(BaseModel):
    label: str
    confidence: float = Field(ge=0, le=1)


def _messages() -> list[LLMMessage]:
    return [LLMMessage(role=MessageRole.USER, content="Classify this section.")]


def test_gateway_returns_provider_model_usage_and_runtime_metadata() -> None:
    provider = MockLLMProvider(["completed"])

    result = LLMGateway(provider, max_retries=0).generate(_messages())

    assert result.text == "completed"
    assert result.metadata.provider == "mock"
    assert result.metadata.model == "mock-model"
    assert result.metadata.runtime_ms >= 0
    assert result.metadata.retry_count == 0
    assert result.metadata.fallback_used is False
    assert result.usage.total_tokens == 2


def test_factory_selects_provider_and_model_from_configuration() -> None:
    settings = Settings(_env_file=None, LLM_PROVIDER="mock", LLM_MODEL="configured-model")

    gateway = create_llm_gateway(settings)

    assert isinstance(gateway, LLMGatewayProtocol)
    assert gateway.provider_name == "mock"
    assert gateway.model == "configured-model"


def test_factory_rejects_unknown_provider() -> None:
    settings = Settings(_env_file=None, LLM_PROVIDER="unknown", LLM_MODEL="model")

    with pytest.raises(UnsupportedProviderError):
        create_llm_gateway(settings)


@pytest.mark.parametrize(
    "raw_text",
    [
        '{"label":"results","confidence":0.9}',
        '```json\n{"label":"results","confidence":0.9}\n```',
        'Result follows: {"label":"results","confidence":0.9} end.',
    ],
)
def test_structured_generation_repairs_common_json_wrappers(raw_text: str) -> None:
    provider = MockLLMProvider([raw_text])

    result = LLMGateway(provider, max_retries=0).structured_generate(
        _messages(),
        Decision,
    )

    assert result.value == Decision(label="results", confidence=0.9)
    assert provider.requests[0].response_schema == Decision.model_json_schema()


def test_structured_generation_rejects_invalid_or_out_of_schema_output() -> None:
    provider = MockLLMProvider(['{"label":"results","confidence":4}'])

    with pytest.raises(StructuredOutputError):
        LLMGateway(provider, max_retries=0).structured_generate(_messages(), Decision)


def test_gateway_retries_only_transient_failures() -> None:
    sleeps: list[float] = []
    provider = MockLLMProvider([ProviderUnavailableError("offline"), "completed"])
    gateway = LLMGateway(
        provider,
        max_retries=2,
        retry_backoff_seconds=0.25,
        sleeper=sleeps.append,
    )

    result = gateway.generate(_messages())

    assert result.metadata.retry_count == 1
    assert len(provider.requests) == 2
    assert sleeps == [0.25]


def test_gateway_does_not_retry_non_retryable_failures() -> None:
    provider = MockLLMProvider([ProviderRequestError("bad request"), "unused"])

    with pytest.raises(ProviderRequestError):
        LLMGateway(provider, max_retries=3, retry_backoff_seconds=0).generate(_messages())

    assert len(provider.requests) == 1


def test_circuit_breaker_opens_and_recovers_after_cooldown() -> None:
    now = [10.0]

    def clock() -> float:
        return now[0]

    provider = MockLLMProvider([ProviderUnavailableError("offline"), "recovered"])
    gateway = LLMGateway(
        provider,
        max_retries=0,
        circuit_failure_threshold=1,
        circuit_recovery_seconds=30,
        clock=clock,
    )

    with pytest.raises(ProviderUnavailableError):
        gateway.generate(_messages())
    with pytest.raises(CircuitOpenError):
        gateway.generate(_messages())
    assert len(provider.requests) == 1

    now[0] = 41.0
    result = gateway.generate(_messages())

    assert result.text == "recovered"
    assert len(provider.requests) == 2


def test_external_primary_provider_is_blocked_when_external_access_is_disabled() -> None:
    provider = MockLLMProvider(["must-not-run"], name="hosted", external=True)

    with pytest.raises(ExternalProviderDisabledError):
        LLMGateway(provider, external_fallback_enabled=False).generate(_messages())

    assert provider.requests == []


def test_external_fallback_is_blocked_and_original_failure_is_preserved() -> None:
    primary = MockLLMProvider([ProviderUnavailableError("offline")])
    fallback = MockLLMProvider(["must-not-run"], name="hosted", external=True)
    gateway = LLMGateway(
        primary,
        fallback_provider=fallback,
        external_fallback_enabled=False,
        max_retries=0,
    )

    with pytest.raises(ProviderUnavailableError):
        gateway.generate(_messages())

    assert fallback.requests == []


def test_explicitly_enabled_fallback_records_the_decision() -> None:
    primary = MockLLMProvider([ProviderUnavailableError("offline")])
    fallback = MockLLMProvider(["fallback result"], name="hosted", external=True)
    gateway = LLMGateway(
        primary,
        fallback_provider=fallback,
        external_fallback_enabled=True,
        max_retries=0,
    )

    result = gateway.generate(_messages())

    assert result.text == "fallback result"
    assert result.metadata.provider == "hosted"
    assert result.metadata.fallback_used is True
    assert result.metadata.fallback_reason == "mock:ProviderUnavailableError"


def test_gateway_checks_structured_output_capabilities_before_calling_provider() -> None:
    provider = MockLLMProvider(
        ['{"label":"results","confidence":0.9}'],
        capabilities=LLMCapabilities(
            text_generation=True,
            structured_generation=False,
            json_schema=False,
        ),
    )

    with pytest.raises(ProviderCapabilityError):
        LLMGateway(provider).structured_generate(_messages(), Decision)

    assert provider.requests == []
