import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from app.llm.contracts import (
    LLMCapabilities,
    LLMGenerationRequest,
    LLMGenerationResult,
    LLMMessage,
    LLMProvider,
    LLMProviderHealth,
    StructuredGenerationResult,
)
from app.llm.errors import (
    CircuitOpenError,
    ExternalProviderDisabledError,
    LLMError,
    LLMRetryableError,
    ProviderCapabilityError,
)
from app.llm.structured import parse_structured_output


logger = logging.getLogger(__name__)

StructuredModel = TypeVar("StructuredModel", bound=BaseModel)


@dataclass
class _CircuitState:
    failures: int = 0
    opened_at: float | None = None


@dataclass
class _InvocationFailure(Exception):
    error: LLMError
    retry_count: int


class LLMGateway:
    def __init__(
        self,
        primary_provider: LLMProvider,
        *,
        fallback_provider: LLMProvider | None = None,
        external_fallback_enabled: bool = False,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.5,
        circuit_failure_threshold: int = 3,
        circuit_recovery_seconds: float = 30,
        default_temperature: float = 0,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative.")
        if circuit_failure_threshold < 1:
            raise ValueError("circuit_failure_threshold must be at least one.")
        self._primary = primary_provider
        self._fallback = fallback_provider
        self._external_fallback_enabled = external_fallback_enabled
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._circuit_failure_threshold = circuit_failure_threshold
        self._circuit_recovery_seconds = circuit_recovery_seconds
        self._default_temperature = default_temperature
        self._sleeper = sleeper
        self._clock = clock
        self._circuits: dict[int, _CircuitState] = {}

    @property
    def provider_name(self) -> str:
        return self._primary.name

    @property
    def model(self) -> str:
        return self._primary.model

    @property
    def external_fallback_enabled(self) -> bool:
        return self._external_fallback_enabled

    def capabilities(self) -> LLMCapabilities:
        return self._primary.capabilities()

    def health(self) -> LLMProviderHealth:
        if self._primary.is_external and not self._external_fallback_enabled:
            return LLMProviderHealth.model_validate(
                {
                    "status": "disabled",
                    "provider": self._primary.name,
                    "runtime": {
                        "status": "not_checked",
                        "error": "External provider access is disabled.",
                    },
                    "model": {
                        "name": self._primary.model or None,
                        "status": "not_checked",
                    },
                }
            )
        return self._primary.health()

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        response_schema: dict | None = None,
        temperature: float | None = None,
    ) -> LLMGenerationResult:
        request = LLMGenerationRequest(
            messages=list(messages),
            response_schema=response_schema,
            temperature=(self._default_temperature if temperature is None else temperature),
        )
        self._check_capabilities(self._primary, structured=response_schema is not None)
        self._ensure_provider_allowed(self._primary)

        try:
            result, retries = self._invoke(self._primary, request)
        except _InvocationFailure as primary_failure:
            if self._fallback is None:
                self._log_failure(self._primary, primary_failure)
                raise primary_failure.error from primary_failure
            if self._fallback.is_external and not self._external_fallback_enabled:
                logger.warning(
                    "LLM fallback blocked provider=%s model=%s reason=external_fallback_disabled",
                    self._fallback.name,
                    self._fallback.model,
                )
                raise primary_failure.error from primary_failure

            self._check_capabilities(self._fallback, structured=response_schema is not None)
            fallback_reason = f"{self._primary.name}:{primary_failure.error.__class__.__name__}"
            logger.warning(
                "LLM fallback selected primary=%s fallback=%s reason=%s",
                self._primary.name,
                self._fallback.name,
                fallback_reason,
            )
            try:
                result, fallback_retries = self._invoke(self._fallback, request)
            except _InvocationFailure as fallback_failure:
                self._log_failure(self._fallback, fallback_failure)
                raise fallback_failure.error from fallback_failure
            result = result.model_copy(
                update={
                    "metadata": result.metadata.model_copy(
                        update={
                            "retry_count": primary_failure.retry_count + fallback_retries,
                            "fallback_used": True,
                            "fallback_reason": fallback_reason,
                        }
                    )
                }
            )
            self._log_success(result)
            return result

        result = result.model_copy(
            update={"metadata": result.metadata.model_copy(update={"retry_count": retries})}
        )
        self._log_success(result)
        return result

    def structured_generate(
        self,
        messages: Sequence[LLMMessage],
        response_model: type[StructuredModel],
        *,
        temperature: float | None = None,
    ) -> StructuredGenerationResult[StructuredModel]:
        result = self.generate(
            messages,
            response_schema=response_model.model_json_schema(),
            temperature=temperature,
        )
        value = parse_structured_output(result.text, response_model)
        return StructuredGenerationResult(value=value, generation=result)

    def _invoke(
        self,
        provider: LLMProvider,
        request: LLMGenerationRequest,
    ) -> tuple[LLMGenerationResult, int]:
        state = self._circuit_state(provider)
        try:
            self._before_call(provider, state)
        except CircuitOpenError as exc:
            raise _InvocationFailure(exc, 0) from exc

        retry_count = 0
        while True:
            try:
                result = provider.generate(request)
            except LLMRetryableError as exc:
                if retry_count >= self._max_retries:
                    self._record_failure(state)
                    raise _InvocationFailure(exc, retry_count) from exc
                delay = min(self._retry_backoff_seconds * (2**retry_count), 5.0)
                retry_count += 1
                logger.warning(
                    "LLM call retry provider=%s model=%s retry=%s error=%s",
                    provider.name,
                    provider.model,
                    retry_count,
                    exc.__class__.__name__,
                )
                if delay > 0:
                    self._sleeper(delay)
            except LLMError as exc:
                self._record_failure(state)
                raise _InvocationFailure(exc, retry_count) from exc
            else:
                state.failures = 0
                state.opened_at = None
                return result, retry_count

    def _before_call(self, provider: LLMProvider, state: _CircuitState) -> None:
        if state.opened_at is None:
            return
        elapsed = self._clock() - state.opened_at
        if elapsed < self._circuit_recovery_seconds:
            raise CircuitOpenError(f"The {provider.name} circuit is open after repeated failures.")
        state.failures = 0
        state.opened_at = None

    def _record_failure(self, state: _CircuitState) -> None:
        state.failures += 1
        if state.failures >= self._circuit_failure_threshold:
            state.opened_at = self._clock()

    def _circuit_state(self, provider: LLMProvider) -> _CircuitState:
        return self._circuits.setdefault(id(provider), _CircuitState())

    @staticmethod
    def _check_capabilities(provider: LLMProvider, *, structured: bool) -> None:
        capabilities = provider.capabilities()
        if not capabilities.text_generation:
            raise ProviderCapabilityError(
                f"Provider {provider.name} does not support text generation."
            )
        if structured and (not capabilities.structured_generation or not capabilities.json_schema):
            raise ProviderCapabilityError(
                f"Provider {provider.name} does not support JSON Schema output."
            )

    def _ensure_provider_allowed(self, provider: LLMProvider) -> None:
        if provider.is_external and not self._external_fallback_enabled:
            logger.warning(
                "External LLM call blocked provider=%s model=%s",
                provider.name,
                provider.model,
            )
            raise ExternalProviderDisabledError(
                f"External provider {provider.name} is disabled by configuration."
            )

    @staticmethod
    def _log_success(result: LLMGenerationResult) -> None:
        metadata = result.metadata
        logger.info(
            "LLM call completed call_id=%s provider=%s model=%s runtime_ms=%s "
            "retries=%s fallback_used=%s",
            metadata.call_id,
            metadata.provider,
            metadata.model,
            metadata.runtime_ms,
            metadata.retry_count,
            metadata.fallback_used,
        )

    @staticmethod
    def _log_failure(provider: LLMProvider, failure: _InvocationFailure) -> None:
        logger.error(
            "LLM call failed provider=%s model=%s retries=%s error=%s",
            provider.name,
            provider.model,
            failure.retry_count,
            failure.error.__class__.__name__,
        )
