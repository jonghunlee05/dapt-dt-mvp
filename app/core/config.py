from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = Field(default="dapt-dt-mvp", alias="DAPT_SERVICE_NAME")
    service_version: str = Field(default="0.1.0", alias="DAPT_SERVICE_VERSION")
    api_version: str = Field(default="v0", alias="DAPT_API_VERSION")
    environment: str = Field(default="local", alias="DAPT_ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="DAPT_LOG_LEVEL")
    request_id_header: str = Field(default="X-Request-ID", alias="DAPT_REQUEST_ID_HEADER")

    database_url: str = Field(
        default="postgresql+psycopg://dapt:dapt@postgres:5432/dapt",
        alias="DAPT_DATABASE_URL",
    )
    redis_url: str = Field(default="redis://redis:6379/0", alias="DAPT_REDIS_URL")

    object_storage_endpoint_url: str = Field(
        default="http://minio:9000",
        alias="DAPT_OBJECT_STORAGE_ENDPOINT_URL",
    )
    object_storage_bucket: str = Field(default="dapt-papers", alias="DAPT_OBJECT_STORAGE_BUCKET")
    object_storage_access_key: str = Field(
        default="minioadmin",
        alias="DAPT_OBJECT_STORAGE_ACCESS_KEY",
    )
    object_storage_secret_key: str = Field(
        default="minioadmin",
        alias="DAPT_OBJECT_STORAGE_SECRET_KEY",
    )

    grobid_base_url: str = Field(
        default="http://grobid:8070",
        alias="DAPT_GROBID_BASE_URL",
    )
    grobid_timeout_seconds: float = Field(
        default=120.0,
        alias="DAPT_GROBID_TIMEOUT_SECONDS",
        gt=0,
    )

    openai_api_key: SecretStr | None = Field(default=None, alias="DAPT_OPENAI_API_KEY")
    section_classifier_model: str = Field(
        default="gpt-5.5",
        alias="DAPT_SECTION_CLASSIFIER_MODEL",
    )
    section_classifier_timeout_seconds: float = Field(
        default=30.0,
        alias="DAPT_SECTION_CLASSIFIER_TIMEOUT_SECONDS",
        gt=0,
    )

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
