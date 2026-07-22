from enum import StrEnum
from collections.abc import Sequence
from typing import Any, Generic, Protocol, TypeVar, runtime_checkable
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


StructuredModel = TypeVar("StructuredModel", bound=BaseModel)


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class LLMMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: str = Field(min_length=1)


class LLMGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[LLMMessage] = Field(min_length=1)
    response_schema: dict[str, Any] | None = None
    temperature: float = Field(default=0, ge=0, le=2)


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class LLMCallMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: UUID = Field(default_factory=uuid4)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    runtime_ms: float = Field(ge=0)
    retry_count: int = Field(default=0, ge=0)
    fallback_used: bool = False
    fallback_reason: str | None = None


class LLMGenerationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    metadata: LLMCallMetadata


class StructuredGenerationResult(BaseModel, Generic[StructuredModel]):
    value: StructuredModel
    generation: LLMGenerationResult


class LLMCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text_generation: bool = True
    structured_generation: bool = False
    json_schema: bool = False
    usage_metadata: bool = False


class RuntimeHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    latency_ms: float | None = Field(default=None, ge=0)
    version: str | None = None
    error: str | None = None


class ModelHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None
    status: str
    available: bool | None = None
    loaded: bool | None = None
    error: str | None = None


class LLMProviderHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    provider: str
    runtime: RuntimeHealth
    model: ModelHealth


@runtime_checkable
class LLMProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str: ...

    @property
    def is_external(self) -> bool: ...

    def capabilities(self) -> LLMCapabilities: ...

    def health(self) -> LLMProviderHealth: ...

    def generate(self, request: LLMGenerationRequest) -> LLMGenerationResult: ...


@runtime_checkable
class LLMGatewayProtocol(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model(self) -> str: ...

    @property
    def external_fallback_enabled(self) -> bool: ...

    def capabilities(self) -> LLMCapabilities: ...

    def health(self) -> LLMProviderHealth: ...

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        response_schema: dict[str, Any] | None = None,
        temperature: float | None = None,
    ) -> LLMGenerationResult: ...

    def structured_generate(
        self,
        messages: Sequence[LLMMessage],
        response_model: type[StructuredModel],
        *,
        temperature: float | None = None,
    ) -> StructuredGenerationResult[StructuredModel]: ...
