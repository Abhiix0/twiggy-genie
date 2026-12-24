import os
from uuid import UUID

import pytest
from pydantic import SecretStr, ValidationError
from starlette.testclient import TestClient

from twiggy.config import Settings
from twiggy.main import create_app


def test_liveness_readiness_and_errors_without_database() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url=None,
    )
    with TestClient(
        create_app(settings), base_url="http://localhost", follow_redirects=False
    ) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        unavailable = client.get("/api/ready")
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        UUID(unavailable.json()["trace_id"])
        assert client.post("/mcp").status_code == 401
        assert client.get("/healthz/").status_code == 404
        assert client.post("/healthz").json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_mcp_host_allowlist_rejects_wildcard_hosts() -> None:
    with pytest.raises(ValidationError, match="MCP hosts must be explicit"):
        Settings(mcp_allowed_hosts=("*",))


def test_invalid_database_url_is_redacted() -> None:
    with pytest.raises(ValidationError) as failure:
        Settings(database_url=SecretStr("sqlite://sensitive-looking-input"))
    assert "sensitive-looking-input" not in str(failure.value)


def test_production_settings_fail_closed_and_derive_internal_mcp_port() -> None:
    config = Settings(_env_file=None, port=13200, groq_api_key=SecretStr("fixture-only"))  # type: ignore[call-arg]
    assert config.genie_mcp_url == "http://127.0.0.1:13200/mcp"
    assert not config.live_provider_enabled and not config.genie_eval_live_enabled
    cases: list[tuple[dict[str, object], str]] = [
        ({"genie_mcp_url": "https://externally-hosted.example/mcp"}, "Production GENIE_MCP_URL"),
        ({"mcp_allowed_origins": ("https://*.example.com",)}, "MCP origins must be exact"),
        ({"mcp_allowed_origins": ("http://frontend.example.com",)}, "must use HTTPS"),
        ({"trusted_proxy_ips": ("0.0.0.0/0",)}, "Trusted proxies"),
        ({"database_url": "postgresql+psycopg://db.example/db"}, "requires sslmode=verify-full"),
        ({"genie_provider_budget_nanos": 5000}, "requires both token prices"),
    ]
    for settings, message in cases:
        with pytest.raises(ValidationError, match=message):
            Settings.model_validate({"app_env": "production", "port": 13200, **settings})


def test_readiness_checks_postgresql_revision() -> None:
    connection = SecretStr(os.environ.get("P00_TEST_DATABASE_URL", ""))
    if not connection:
        pytest.skip("P00_TEST_DATABASE_URL is required for PostgreSQL readiness integration")
    settings = Settings(app_env="test", database_url=connection)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
