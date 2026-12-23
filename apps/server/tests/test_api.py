import os
from uuid import UUID

import pytest
from pydantic import SecretStr, ValidationError
from starlette.testclient import TestClient

from twiggy.config import Settings
from twiggy.main import create_app


def test_liveness_readiness_and_errors_without_database() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=None,
        enable_dev_mcp=False,  # type: ignore[call-arg]
    )
    with TestClient(create_app(settings), follow_redirects=False) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        unavailable = client.get("/api/ready")
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        UUID(unavailable.json()["trace_id"])
        assert client.post("/mcp").status_code == 404
        assert client.get("/healthz/").status_code == 404
        assert client.post("/healthz").json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_production_rejects_dev_mcp() -> None:
    with pytest.raises(ValidationError, match="development/test only"):
        Settings(app_env="production", enable_dev_mcp=True, dev_mcp_token=SecretStr("a" * 32))


def test_invalid_database_url_is_redacted() -> None:
    with pytest.raises(ValidationError) as failure:
        Settings(database_url=SecretStr("sqlite://sensitive-looking-input"))
    assert "sensitive-looking-input" not in str(failure.value)


def test_readiness_checks_postgresql_revision() -> None:
    connection = SecretStr(os.environ.get("P00_TEST_DATABASE_URL", ""))
    if not connection:
        pytest.skip("P00_TEST_DATABASE_URL is required for PostgreSQL readiness integration")
    settings = Settings(app_env="test", database_url=connection, enable_dev_mcp=False)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
