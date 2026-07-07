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
