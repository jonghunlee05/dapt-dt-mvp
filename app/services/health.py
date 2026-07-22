import time
from typing import Any

import boto3
import httpx
import redis
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.llm.errors import UnsupportedProviderError
from app.llm.factory import create_llm_gateway
from app.llm.gateway import LLMGateway
from app.llm.providers import OllamaProvider
from app.schemas.health import (
    DependencyHealth,
    HealthResponse,
    LLMCapabilitiesHealth,
    LLMHealthResponse,
    LLMModelHealth,
)


class HealthService:
    def __init__(
        self,
        settings: Settings,
        *,
        storage_client: Any | None = None,
        http_client: httpx.Client | None = None,
        llm_gateway: LLMGateway | None = None,
    ) -> None:
        self.settings = settings
        self._storage_client = storage_client
        self._http_client = http_client
        self._llm_gateway = llm_gateway

    def check(self) -> HealthResponse:
        database = self._check_database()
        redis_status = self._check_redis()
        object_storage = self._check_object_storage()
        ollama = self._check_ollama_runtime()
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
        try:
            gateway = self._llm_gateway or create_llm_gateway(
                self.settings,
                http_client=self._http_client,
            )
        except UnsupportedProviderError as exc:
            return LLMHealthResponse(
                status="unsupported",
                provider=provider,
                external_fallback_enabled=self.settings.llm_external_fallback_enabled,
                runtime=DependencyHealth(
                    status="not_checked",
                    error=str(exc),
                ),
                model=LLMModelHealth(name=configured_model, status="not_checked"),
            )
        health = gateway.health()
        capabilities = gateway.capabilities()
        return LLMHealthResponse(
            status=health.status,
            provider=health.provider,
            external_fallback_enabled=self.settings.llm_external_fallback_enabled,
            runtime=DependencyHealth(
                status=health.runtime.status,
                latency_ms=health.runtime.latency_ms,
                error=health.runtime.error,
            ),
            runtime_version=health.runtime.version,
            model=LLMModelHealth(
                name=health.model.name,
                status=health.model.status,
                available=health.model.available,
                loaded=health.model.loaded,
                error=health.model.error,
            ),
            capabilities=LLMCapabilitiesHealth(
                text_generation=capabilities.text_generation,
                structured_generation=capabilities.structured_generation,
                json_schema=capabilities.json_schema,
                usage_metadata=capabilities.usage_metadata,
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

    def _check_ollama_runtime(self) -> DependencyHealth:
        provider = OllamaProvider(
            model="",
            base_url=self.settings.ollama_base_url,
            timeout_seconds=self.settings.llm_timeout_seconds,
            health_timeout_seconds=self.settings.llm_health_timeout_seconds,
            http_client=self._http_client,
        )
        runtime = provider.health().runtime
        return DependencyHealth(
            status=runtime.status,
            latency_ms=runtime.latency_ms,
            error=runtime.error,
        )


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)
