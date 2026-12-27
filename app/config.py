from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AutoAudit"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_prefix: str = "/v1"
    allowed_hosts: list[str] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver"]
    )
    cors_origins: list[str] = Field(default_factory=list)
    enable_api_docs: bool = False
    dns_lookup_timeout_seconds: float = Field(default=3.0, gt=0, le=10)
    max_request_body_bytes: int = Field(default=16_384, ge=1_024, le=1_048_576)

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def parse_csv_values(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def reject_wildcard_origins(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard CORS origins are not allowed")
        return value

    @field_validator("allowed_hosts")
    @classmethod
    def reject_wildcard_hosts(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard trusted hosts are not allowed")
        return value

    @model_validator(mode="after")
    def production_requires_explicit_hosts(self) -> "Settings":
        local_defaults = {"localhost", "127.0.0.1", "testserver"}
        if self.app_env == "production" and set(self.allowed_hosts).issubset(local_defaults):
            raise ValueError(
                "Set ALLOWED_HOSTS to the deployed hostname(s) in production."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
