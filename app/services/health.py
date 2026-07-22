import time
from dataclasses import dataclass
from typing import Any

import boto3
import httpx
import redis
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.schemas.health import (
    DependencyHealth,
    HealthResponse,
    LLMHealthResponse,
    LLMModelHealth,
)


@dataclass(frozen=True)
class _OllamaCheck:
    health: DependencyHealth
    payload: dict[str, Any] | None = None


class HealthService:
    def __init__(
        self,
        settings: Settings,
        *,
        storage_client: Any | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self._storage_client = storage_client
        self._http_client = http_client

    def check(self) -> HealthResponse:
        database = self._check_database()
        redis_status = self._check_redis()
        object_storage = self._check_object_storage()
        ollama = self._check_ollama_runtime().health
        dependencies = (database, redis_status, object_storage, ollama)
        status = "ok" if all(item.status == "ok" for item in dependencies) else "degraded"
        return HealthResponse(
            status=status,
            service=self.settings.service_name,
            version=self.settings.service_version,
            environment=self.settings.environment,
            database=database,
            redis=redis_status,
            object_storage=object_storage,
            ollama=ollama,
        )

    def check_llm(self) -> LLMHealthResponse:
        provider = self.settings.llm_provider.strip().lower()
        configured_model = self.settings.llm_model.strip() or None
        if provider != "ollama":
            return LLMHealthResponse(
                status="unsupported",
                provider=provider,
                external_fallback_enabled=self.settings.llm_external_fallback_enabled,
                runtime=DependencyHealth(
                    status="not_checked",
                    error="Detailed provider health is implemented by DAPT-MVP-029.",
                ),
                model=LLMModelHealth(name=configured_model, status="not_checked"),
            )

        runtime = self._check_ollama_runtime()
        runtime_version = (
            str(runtime.payload.get("version"))
            if runtime.payload and runtime.payload.get("version") is not None
            else None
        )
        if runtime.health.status != "ok":
            return LLMHealthResponse(
                status="unavailable",
                provider=provider,
                external_fallback_enabled=self.settings.llm_external_fallback_enabled,
                runtime=runtime.health,
                runtime_version=runtime_version,
                model=LLMModelHealth(
                    name=configured_model,
                    status="unavailable",
                    error="Ollama runtime is unavailable.",
                ),
            )
        if configured_model is None:
            return LLMHealthResponse(
                status="degraded",
                provider=provider,
                external_fallback_enabled=self.settings.llm_external_fallback_enabled,
                runtime=runtime.health,
                runtime_version=runtime_version,
                model=LLMModelHealth(
                    name=None,
                    status="not_configured",
                    error="Set LLM_MODEL to a locally installed benchmark-approved model.",
                ),
            )

        available_models = self._check_ollama_endpoint("/api/tags")
        if available_models.health.status != "ok":
            return LLMHealthResponse(
                status="degraded",
                provider=provider,
                external_fallback_enabled=self.settings.llm_external_fallback_enabled,
                runtime=runtime.health,
                runtime_version=runtime_version,
                model=LLMModelHealth(
                    name=configured_model,
                    status="unavailable",
                    error=available_models.health.error,
                ),
            )

        loaded_models = self._check_ollama_endpoint("/api/ps")
        available = _contains_model(available_models.payload, configured_model)
        loaded = (
            _contains_model(loaded_models.payload, configured_model)
            if loaded_models.health.status == "ok"
            else None
        )
        available = available or loaded is True
        if not available:
            model_status = "missing"
        elif loaded is True:
            model_status = "loaded"
        else:
            model_status = "available"

        load_state_error = (
            loaded_models.health.error if loaded_models.health.status != "ok" else None
        )
        overall_status = (
            "ok" if model_status in {"available", "loaded"} and loaded is not None else "degraded"
        )
        return LLMHealthResponse(
            status=overall_status,
            provider=provider,
            external_fallback_enabled=self.settings.llm_external_fallback_enabled,
            runtime=runtime.health,
            runtime_version=runtime_version,
            model=LLMModelHealth(
                name=configured_model,
                status=model_status,
                available=available,
                loaded=loaded,
                error=load_state_error,
            ),
        )

    def _check_database(self) -> DependencyHealth:
        start = time.perf_counter()
        try:
            connect_args = {}
            if self.settings.database_url.startswith("postgresql"):
                connect_args["connect_timeout"] = 1
            engine = create_engine(
                self.settings.database_url,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
            with engine.connect() as connection:
                connection.execute(text("select 1"))
            return DependencyHealth(status="ok", latency_ms=_elapsed_ms(start))
        except SQLAlchemyError as exc:
            return DependencyHealth(
                status="unavailable",
                latency_ms=_elapsed_ms(start),
                error=exc.__class__.__name__,
            )

    def _check_redis(self) -> DependencyHealth:
        start = time.perf_counter()
        try:
            client = redis.Redis.from_url(
                self.settings.redis_url,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
            client.ping()
            return DependencyHealth(status="ok", latency_ms=_elapsed_ms(start))
        except redis.RedisError as exc:
            return DependencyHealth(
                status="unavailable",
                latency_ms=_elapsed_ms(start),
                error=exc.__class__.__name__,
            )

    def _check_object_storage(self) -> DependencyHealth:
        start = time.perf_counter()
        try:
            client = self._storage_client or boto3.client(
                "s3",
                endpoint_url=self.settings.object_storage_endpoint_url,
                aws_access_key_id=self.settings.object_storage_access_key,
                aws_secret_access_key=self.settings.object_storage_secret_key,
                region_name="us-east-1",
                config=Config(
                    signature_version="s3v4",
                    connect_timeout=1,
                    read_timeout=1,
                    retries={"max_attempts": 0},
                    s3={"addressing_style": "path"},
                ),
            )
            client.head_bucket(Bucket=self.settings.object_storage_bucket)
            return DependencyHealth(status="ok", latency_ms=_elapsed_ms(start))
        except (BotoCoreError, ClientError) as exc:
            return DependencyHealth(
                status="unavailable",
                latency_ms=_elapsed_ms(start),
                error=exc.__class__.__name__,
            )

    def _check_ollama_runtime(self) -> _OllamaCheck:
        return self._check_ollama_endpoint("/api/version")

    def _check_ollama_endpoint(self, path: str) -> _OllamaCheck:
        start = time.perf_counter()
        url = f"{self.settings.ollama_base_url.rstrip('/')}{path}"
        try:
            if self._http_client is not None:
                response = self._http_client.get(
                    url,
                    timeout=self.settings.llm_health_timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.settings.llm_health_timeout_seconds) as client:
                    response = client.get(url)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Ollama health response must be a JSON object.")
            return _OllamaCheck(
                health=DependencyHealth(status="ok", latency_ms=_elapsed_ms(start)),
                payload=payload,
            )
        except (httpx.HTTPError, ValueError) as exc:
            return _OllamaCheck(
                health=DependencyHealth(
                    status="unavailable",
                    latency_ms=_elapsed_ms(start),
                    error=exc.__class__.__name__,
                )
            )


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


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
