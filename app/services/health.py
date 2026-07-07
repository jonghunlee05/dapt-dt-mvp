import time

import redis
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.schemas.health import DependencyHealth, HealthResponse


class HealthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def check(self) -> HealthResponse:
        database = self._check_database()
        redis_status = self._check_redis()
        status = "ok" if database.status == "ok" and redis_status.status == "ok" else "degraded"
        return HealthResponse(
            status=status,
            service=self.settings.service_name,
            version=self.settings.service_version,
            environment=self.settings.environment,
            database=database,
            redis=redis_status,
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


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)
