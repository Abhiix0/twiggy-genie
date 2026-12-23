import re
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "production"
    database_url: SecretStr | None = None
    enable_dev_mcp: bool = False
    dev_mcp_token: SecretStr | None = None
    dev_mcp_allowed_origins: tuple[str, ...] = ()
    dev_mcp_allowed_hosts: tuple[str, ...] = (
        "localhost",
        "localhost:*",
        "127.0.0.1",
        "127.0.0.1:*",
    )
    groq_api_key: SecretStr | None = None
    groq_model: Literal["openai/gpt-oss-20b"] = "openai/gpt-oss-20b"
    supabase_url: str | None = None
    supabase_audience: str = Field(default="authenticated", min_length=1, max_length=100)
    eval_token_ttl: int = Field(default=86_400, ge=60, le=604_800)
    eval_tokens_per_minute: int = Field(default=180, ge=40, le=1000)
    checkout_confirmation_ttl_seconds: int = Field(default=300, ge=1, le=3600)
    sim_speed_factor: int = Field(default=60, ge=1, le=3600)

    @field_validator("supabase_url")
    @classmethod
    def verify_supabase_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        origin = value.rstrip("/")
        parts = urlsplit(origin)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or origin != f"https://{parts.netloc}"
        ):
            raise ValueError("SUPABASE_URL must be an HTTPS project origin")
        return origin

    @field_validator("database_url")
    @classmethod
    def verify_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError, ValueError:
            raise ValueError("DATABASE_URL must be a valid PostgreSQL URL") from None
        if url.drivername != "postgresql+psycopg" or not (url.host and url.database):
            raise ValueError(
                "DATABASE_URL must use postgresql+psycopg and specify host and database"
            )
        return value

    @field_validator("dev_mcp_allowed_origins")
    @classmethod
    def verify_origins(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for origin in values:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or origin != f"{parsed.scheme}://{parsed.netloc}"
            ):
                raise ValueError("MCP origins must be exact HTTP(S) origins")
        return values

    @field_validator("dev_mcp_allowed_hosts")
    @classmethod
    def verify_hosts(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if not values or any(
            not re.fullmatch(r"[A-Za-z0-9.-]+(?::(?:[0-9]+|\*))?", host) for host in values
        ):
            raise ValueError("MCP hosts must be explicit hostnames with optional ports")
        return values

    @model_validator(mode="after")
    def verify_dev_mcp(self) -> Self:
        if self.enable_dev_mcp:
            if self.app_env == "production":
                raise ValueError("The P00 MCP transport is development/test only")
            if self.dev_mcp_token is None or not re.fullmatch(
                r"[A-Za-z0-9_-]{32,}", self.dev_mcp_token.get_secret_value()
            ):
                raise ValueError("The P00 MCP transport requires a random URL-safe token")
        return self
