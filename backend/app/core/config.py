"""Application settings loaded from environment variables and `.env`."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the backend."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI CV Analyzer API"
    app_version: str = "0.1.0"

    anthropic_api_key: SecretStr | None = None
    llm_timeout_seconds: float = 120.0

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    max_upload_size_mb: int = 5
    job_offer_min_chars: int = 50
    job_offer_max_chars: int = 20_000

    # slowapi rate limit string for POST /api/analyze, per client IP.
    analyze_rate_limit: str = "10/minute"
    log_level: str = "INFO"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def max_request_size_bytes(self) -> int:
        """Largest accepted request body: the CV, the job offer and multipart overhead.

        The offer is counted at 4 bytes per character, the UTF-8 worst case.
        """
        return self.max_upload_size_bytes + 4 * self.job_offer_max_chars + 64 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
