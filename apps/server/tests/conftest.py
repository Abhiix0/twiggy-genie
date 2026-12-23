import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import Engine
from starlette.testclient import TestClient

from twiggy.config import Settings
from twiggy.db import create_database_engine, database_is_ready
from twiggy.main import create_app

TEST_PROJECT = "https://fixture-project.example.invalid"


@pytest.fixture(scope="session")
def database_url() -> SecretStr:
    value = os.environ.get("P01_TEST_DATABASE_URL")
    if not value:
        pytest.skip("P01_TEST_DATABASE_URL is required for commerce integration")
    return SecretStr(value)


@pytest.fixture(scope="session")
def db(database_url: SecretStr) -> Iterator[Engine]:
    engine = create_database_engine(Settings(database_url=database_url))
    assert engine is not None
    try:
        assert database_is_ready(engine), "Apply the P01 migration and seed the isolated database"
        yield engine
    finally:
        engine.dispose()


class FixtureSigner:
    def __init__(self) -> None:
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    def keys(self) -> dict[str, Any]:
        key = jwt.algorithms.ECAlgorithm.to_jwk(self.private_key.public_key(), as_dict=True)
        return {"keys": [{**key, "kid": "fixture-key", "use": "sig", "alg": "ES256"}]}

    def bearer(self, subject: UUID | None = None, **overrides: object) -> str:
        now = int(datetime.now(UTC).timestamp())
        claims = {
            "sub": str(subject or uuid4()),
            "iss": f"{TEST_PROJECT}/auth/v1",
            "aud": "authenticated",
            "iat": now,
            "exp": now + 300,
            "role": "authenticated",
            **overrides,
        }
        return jwt.encode(
            claims, self.private_key, algorithm="ES256", headers={"kid": "fixture-key"}
        )


@pytest.fixture
def signer() -> FixtureSigner:
    return FixtureSigner()


@pytest.fixture
def app(database_url: SecretStr, signer: FixtureSigner, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    app = create_app(
        Settings(
            app_env="test",
            database_url=database_url,
            enable_dev_mcp=False,
            supabase_url=TEST_PROJECT,
        )
    )
    monkeypatch.setattr(app.state.supabase_verifier.jwks, "fetch_data", signer.keys)
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client
