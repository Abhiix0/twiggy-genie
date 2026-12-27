import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy import quotas
from twiggy.config import Settings
from twiggy.mcp_smoke import mint
from twiggy.quota_models import QuotaWindow
from twiggy.quotas import charge_requests


def test_genie_admission_isolated_by_test_and_shared_between_apps(
    database_url: SecretStr, db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = datetime(2038, 1, 2, tzinfo=UTC)
    monkeypatch.setattr(quotas, "database_time", lambda _: clock)
    current = int(clock.timestamp())
    minute = current // quotas.MINUTE
    previous_bucket = f"genie-ip:{quotas.peer_bucket('127.0.0.1', minute)}"
    settings = Settings()
    prior_requests = settings.genie_ip_requests_per_minute
    rules = [
        ("genie-global", quotas.MINUTE, settings.genie_global_requests_per_minute),
        (previous_bucket, quotas.MINUTE, prior_requests),
    ]
    # Model an earlier test reaching the normal loopback-source ceiling.
    with Session(db) as session, session.begin():
        for _ in range(prior_requests):
            charge_requests(session, rules, current, "GENIE_RATE_LIMITED", "Limit reached")

    async def run() -> None:
        nonlocal clock
        async with (
            server(database_url, None, genie_provider_mode="disabled") as first,
            server(database_url, None, genie_provider_mode="disabled") as second,
        ):
            token_one, token_two = await mint(first), await mint(second)
            owner, _ = owner_token(db, token_two)
            one = await new_conversation(first, token_one)
            two = await new_conversation(second, token_two)
            before = order_state(db, owner)
            response = await first.post(
                f"{PATH}/{one}/messages",
                headers=headers(token_one),
                json={"request_id": str(uuid4()), "text": "Show my cart"},
            )
            details = None
            if response.status_code == 429:
                details = response.json()["error"]["code"], response.headers.get("retry-after")
            assert response.status_code == 200, (response.status_code, details)

            with Session(db) as session, session.begin():
                for _ in range(prior_requests - 1):
                    quotas.charge_requests(
                        session, rules, current, "GENIE_RATE_LIMITED", "Limit reached"
                    )
            rejected = await second.post(
                f"{PATH}/{two}/messages",
                headers=headers(token_two),
                json={"request_id": str(uuid4()), "text": "Checkout"},
            )
            assert rejected.status_code == 429
            assert rejected.json()["error"]["code"] == "GENIE_RATE_LIMITED"
            assert rejected.headers["retry-after"] == "60"
            assert order_state(db, owner) == before
            history = (await second.get(f"{PATH}/{two}", headers=headers(token_two))).json()
            assert history["turns"] == []

            clock += timedelta(minutes=1)
            done = payload(await stream(second, token_two, two, "Show my cart"), "done")
            assert done["outcome"] == "completed"
            assert order_state(db, owner) == before

    asyncio.run(run())
    with Session(db) as session:
        row = session.get(QuotaWindow, (previous_bucket, current))
        assert row is not None and row.requests == prior_requests
