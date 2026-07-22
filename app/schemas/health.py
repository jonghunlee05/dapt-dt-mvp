from pydantic import BaseModel, Field


class DependencyHealth(BaseModel):
    status: str
    latency_ms: float | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: str = Field(description="Overall service status.")
    service: str
    version: str
    environment: str
    database: DependencyHealth
    redis: DependencyHealth
    object_storage: DependencyHealth
    ollama: DependencyHealth


class LLMModelHealth(BaseModel):
    name: str | None
    status: str
    available: bool | None = None
    loaded: bool | None = None
    error: str | None = None


class LLMCapabilitiesHealth(BaseModel):
    text_generation: bool
    structured_generation: bool
    json_schema: bool
    usage_metadata: bool


class LLMHealthResponse(BaseModel):
    status: str = Field(description="Overall configured LLM readiness status.")
    provider: str
    external_fallback_enabled: bool
    runtime: DependencyHealth
    runtime_version: str | None = None
    model: LLMModelHealth
    capabilities: LLMCapabilitiesHealth | None = None
