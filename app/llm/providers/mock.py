import time
from collections.abc import Iterable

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
from app.llm.errors import ProviderRequestError


class MockLLMProvider:
    def __init__(
        self,
        responses: Iterable[str | Exception] = (),
        *,
        name: str = "mock",
        model: str = "mock-model",
        external: bool = False,
        capabilities: LLMCapabilities | None = None,
    ) -> None:
        self._responses = list(responses)
        self._name = name
        self._model = model
        self._external = external
        self._capabilities = capabilities or LLMCapabilities(
            text_generation=True,
            structured_generation=True,
            json_schema=True,
            usage_metadata=True,
        )
        self.requests: list[LLMGenerationRequest] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def model(self) -> str:
        return self._model

    @property
    def is_external(self) -> bool:
        return self._external

    def capabilities(self) -> LLMCapabilities:
        return self._capabilities

    def health(self) -> LLMProviderHealth:
        return LLMProviderHealth(
            status="ok",
            provider=self.name,
            runtime=RuntimeHealth(status="ok", latency_ms=0, version="test"),
            model=ModelHealth(
                name=self.model,
                status="loaded",
                available=True,
                loaded=True,
            ),
        )

    def generate(self, request: LLMGenerationRequest) -> LLMGenerationResult:
        start = time.perf_counter()
        self.requests.append(request)
        if not self._responses:
            raise ProviderRequestError("The mock provider has no queued response.")
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return LLMGenerationResult(
            text=response,
            usage=LLMUsage(input_tokens=1, output_tokens=1, total_tokens=2),
            metadata=LLMCallMetadata(
                provider=self.name,
                model=self.model,
                runtime_ms=round((time.perf_counter() - start) * 1000, 2),
            ),
        )
