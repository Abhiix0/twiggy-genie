import re
from ipaddress import ip_network
from pathlib import Path
from typing import Literal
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
    port: int = Field(default=8000, ge=1, le=65535)
    trusted_proxy_ips: tuple[str, ...] = ()
    database_url: SecretStr | None = None
    mcp_allowed_origins: tuple[str, ...] = ()
    mcp_allowed_hosts: tuple[str, ...] = (
        "localhost",
        "localhost:*",
        "127.0.0.1",
        "127.0.0.1:*",
    )
    groq_api_key: SecretStr | None = None
    genie_provider_mode: Literal["auto", "disabled", "groq"] = "auto"
    genie_eval_live_enabled: bool = False
    groq_model: Literal["openai/gpt-oss-20b", "openai/gpt-oss-120b"] = "openai/gpt-oss-20b"
    genie_mcp_url: str = "http://127.0.0.1:8000/mcp"
    genie_provider_requests: int = Field(default=5, ge=1, le=10)
    genie_tool_calls: int = Field(default=8, ge=2, le=20)
    genie_turn_seconds: int = Field(default=45, ge=5, le=120)
    genie_provider_seconds: int = Field(default=12, ge=1, le=30)
    genie_tool_seconds: int = Field(default=12, ge=1, le=20)
    genie_context_chars: int = Field(default=24000, ge=8000, le=64000)
    genie_output_tokens: int = Field(default=512, ge=128, le=2048)
    genie_concurrency: int = Field(default=4, ge=1, le=32)
    genie_user_requests_per_minute: int = Field(default=20, ge=1, le=600)
    genie_ip_requests_per_minute: int = Field(default=180, ge=1, le=5000)
    genie_global_requests_per_minute: int = Field(default=600, ge=1, le=20000)
    genie_provider_calls_per_minute: int = Field(default=90, ge=1, le=5000)
    genie_provider_calls_per_day: int = Field(default=500, ge=1, le=100000)
    genie_provider_tokens_per_minute: int | None = Field(default=None, ge=1, le=1_000_000)
    genie_provider_tokens_per_day: int = Field(default=2_000_000, ge=1, le=1_000_000_000)
    genie_provider_concurrency: int = Field(default=3, ge=1, le=32)
    genie_provider_budget_nanos: int | None = Field(default=None, ge=1, le=10**13)
    genie_input_price_nanos: int | None = Field(default=None, ge=1, le=10**6)
    genie_output_price_nanos: int | None = Field(default=None, ge=1, le=10**6)
    supabase_url: str | None = None
    supabase_audience: str = Field(default="authenticated", min_length=1, max_length=100)
    eval_token_ttl: int = Field(default=86_400, ge=60, le=604_800)
    eval_tokens_per_minute: int = Field(default=120, ge=40, le=1000)
    eval_global_tokens_per_minute: int = Field(default=240, ge=40, le=5000)
    eval_global_tokens_per_day: int = Field(default=2000, ge=40, le=100_000)
    checkout_confirmation_ttl_seconds: int = Field(default=300, ge=1, le=3600)
    sim_speed_factor: int = Field(default=6, ge=1, le=3600)

    @property
    def live_provider_enabled(self) -> bool:
        return self.groq_api_key is not None and (
            self.genie_provider_mode == "groq"
            or (self.genie_provider_mode == "auto" and self.app_env == "development")
        )

    @model_validator(mode="after")
    def verify_provider_limits(self) -> Settings:
        if self.app_env == "production" and self.genie_provider_mode == "groq":
            self.genie_provider_calls_per_minute = min(self.genie_provider_calls_per_minute, 5)
            self.genie_provider_calls_per_day = min(self.genie_provider_calls_per_day, 35)
            self.genie_provider_tokens_per_minute = min(
                self.genie_provider_tokens_per_minute or 7000, 7000
            )
            self.genie_provider_tokens_per_day = min(self.genie_provider_tokens_per_day, 85_000)
            self.genie_provider_concurrency = 1
        prices = (self.genie_input_price_nanos, self.genie_output_price_nanos)
        if any(price is not None for price in prices) and not all(prices):
            raise ValueError("Configure both provider token prices together")
        if self.genie_provider_budget_nanos is not None and not all(prices):
            raise ValueError("A provider spending ceiling requires both token prices")
        return self

    @model_validator(mode="after")
    def verify_runtime(self) -> Settings:
        loopback = {"localhost", "127.0.0.1", "::1"}
        local_mcp = f"http://127.0.0.1:{self.port}/mcp"
        if "genie_mcp_url" not in self.model_fields_set:
            self.genie_mcp_url = local_mcp
        if self.app_env == "production":
            if self.genie_mcp_url != local_mcp:
                raise ValueError(
                    "Production GENIE_MCP_URL must use 127.0.0.1, PORT, and exact /mcp"
                )
            if any(
                host.endswith(":*") and host.removesuffix(":*") not in loopback
                for host in self.mcp_allowed_hosts
            ):
                raise ValueError("Public MCP hosts must use exact ports")
            if any(not origin.startswith("https://") for origin in self.mcp_allowed_origins):
                raise ValueError("Production MCP origins must use HTTPS")
            if self.database_url is not None:
                url = make_url(self.database_url.get_secret_value())
                if url.host not in loopback and url.query.get("sslmode") != "verify-full":
                    raise ValueError("Production remote DATABASE_URL requires sslmode=verify-full")
        return self

    @field_validator("trusted_proxy_ips")
    @classmethod
    def verify_proxies(cls, proxies: tuple[str, ...]) -> tuple[str, ...]:
        try:
            if any(ip_network(proxy).prefixlen == 0 for proxy in proxies):
                raise ValueError
        except ValueError:
            raise ValueError("Trusted proxies must be explicit IPs or restricted CIDRs") from None
        return proxies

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

    @field_validator("mcp_allowed_origins")
    @classmethod
    def verify_origins(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for origin in values:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or "*" in origin
                or not parsed.hostname
                or parsed.username is not None
                or origin != f"{parsed.scheme}://{parsed.netloc}"
            ):
                raise ValueError("MCP origins must be exact HTTP(S) origins")
        return values

    @field_validator("mcp_allowed_hosts")
    @classmethod
    def verify_hosts(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if not values or any(
            not re.fullmatch(r"[A-Za-z0-9.-]+(?::(?:[0-9]+|\*))?", host) for host in values
        ):
            raise ValueError("MCP hosts must be explicit hostnames with optional ports")
        return values
