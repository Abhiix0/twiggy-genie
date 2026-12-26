import asyncio
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx2 import AsyncClient, MockTransport, Request, Response
from pydantic import SecretStr
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from test_commerce import headers
from test_genie import Scripted, new_conversation, payload, server, stream

from twiggy import quotas
from twiggy.cleanup_evaluators import cleanup
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.genie_provider import GroqProvider, Payload, ProviderReply
from twiggy.identity import token_hash
from twiggy.main import create_app
from twiggy.mcp_smoke import connect, mint
from twiggy.models import AccessToken, User
from twiggy.quota_models import ProviderLease, QuotaWindow
from twiggy.quotas import DAY, LimitedProvider, ProviderQuota

BODY = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


@pytest.fixture
def quota_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    date = datetime(2040, 7, 1, tzinfo=UTC) + timedelta(days=uuid4().int % 100_000)
    monkeypatch.setattr(quotas, "database_time", lambda _: date)
    return date


@pytest.fixture
def fixture_apps(
    database_url: SecretStr, quota_clock: datetime
) -> Iterator[tuple[TestClient, TestClient]]:
    def app() -> TestClient:
        return TestClient(
            create_app(
                Settings(
                    app_env="test",
                    database_url=database_url,
                    eval_tokens_per_minute=40,
                    eval_global_tokens_per_minute=40,
                    genie_user_requests_per_minute=1,
                    genie_mcp_url="http://127.0.0.1:1/mcp",
                )
            )
        )

    with app() as one, app() as two:
        yield one, two


def test_forty_sequential_eval_users_are_distinct_and_global_after_restart(
    fixture_apps: tuple[TestClient, TestClient],
    db: Engine,
    database_url: SecretStr,
) -> None:
    one, two = fixture_apps
    assert one.post("/api/eval/token", content=b"x" * 2049).status_code == 413
    assert one.post("/api/eval/token", json={**BODY, "allergens": ["unknown"]}).status_code == 422
    tokens = []
    for i in range(40):
        response = (one if i < 20 else two).post("/api/eval/token", json=BODY)
        assert response.status_code == 201
        assert response.headers["cache-control"] == "no-store"
        assert set(response.json()) == {"token"}
        tokens.append(response.json()["token"])
    with Session(db) as session:
        principals = session.scalars(
            select(AccessToken.user_id).where(
                AccessToken.token_hash.in_([token_hash(token) for token in tokens])
            )
        ).all()
    assert len(set(principals)) == 40
    limit = two.post("/api/eval/token", json=BODY, headers={"X-Forwarded-For": "203.0.113.2"})
    assert limit.status_code == 429 and limit.headers["retry-after"] == "60"
    assert one.get("/api/cart", headers=headers(tokens[0])).json()["items"] == []
    assert one.get("/api/cart", headers=headers(tokens[-1])).json()["items"] == []
    fresh_app = create_app(
        Settings(
            app_env="test",
            database_url=database_url,
            eval_global_tokens_per_minute=40,
        )
    )
    with TestClient(fresh_app) as restarted:
        assert restarted.post("/api/eval/token", json=BODY).status_code == 429


def test_eval_limits_are_atomic_across_apps(fixture_apps: tuple[TestClient, TestClient]) -> None:
    one, two = fixture_apps
    for _ in range(39):
        assert one.post("/api/eval/token", json=BODY).status_code == 201
    with ThreadPoolExecutor(4) as pool:
        responses = list(
            pool.map(lambda app: app.post("/api/eval/token", json=BODY), [one, two] * 2)
        )
    assert sorted(r.status_code for r in responses) == [201, 429, 429, 429]


def test_turn_limit_leaves_commerce_available(fixture_apps: tuple[TestClient, TestClient]) -> None:
    one, two = fixture_apps
    token = one.post("/api/eval/token", json=BODY).json()["token"]
    owner = headers(token)
    conversation = one.post("/api/genie/conversations", headers=owner).json()["id"]
    path = f"/api/genie/conversations/{conversation}/messages"
    assert (
        one.post(
            path, headers=owner, json={"request_id": str(uuid4()), "text": "Show my cart"}
        ).status_code
        == 200
    )
    denied = two.post(
        path, headers=owner, json={"request_id": str(uuid4()), "text": "Show my cart"}
    )
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert denied.json()["error"]["code"] == "GENIE_RATE_LIMITED"
    assert two.get("/api/cart", headers=owner).status_code == 200
    assert two.get("/api/restaurants", headers=owner).status_code == 200


def test_provider_concurrent_calls_share_reservations_and_reconcile_usage(
    db: Engine,
    database_url: SecretStr,
    quota_clock: datetime,
) -> None:
    settings = Settings(
        app_env="test",
        database_url=database_url,
        genie_provider_concurrency=1,
        genie_provider_calls_per_day=2,
        genie_input_price_nanos=170,
        genie_output_price_nanos=360,
        genie_provider_budget_nanos=900_000,
    )
    first, second = ProviderQuota(db, settings), ProviderQuota(db, settings)

    def reserve(limiter: ProviderQuota) -> object:
        try:
            return limiter.reserve(300, 100)
        except DomainError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(reserve, [first, second]))
    assert results.count("PROVIDER_BUSY") == 1
    reservation = next(result for result in results if isinstance(result, quotas.Reservation))
    reply = asyncio.run(Scripted(["Completed"]).complete([], []))
    second.finish(reservation, reply)
    second.finish(reservation, reply)  # A duplicate reconciliation is harmless.
    second.finish(first.reserve(300, 100), reply)
    with pytest.raises(DomainError, match="daily model limit"):
        second.reserve(300, 100)
    with Session(db) as session:
        row = session.get(QuotaWindow, ("provider-day", int(quota_clock.timestamp())))
        assert row and (row.requests, row.tokens, row.cost_nanos) == (
            2,
            80,
            2 * (32 * 170 + 8 * 360),
        )


def test_timeout_cancel_and_missing_usage_keep_conservative_accounting(
    db: Engine,
    database_url: SecretStr,
    quota_clock: datetime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Waiting:
        model = "waiting-fixture"

        def __init__(self) -> None:
            self.started = asyncio.Event()

        async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
            self.started.set()
            await asyncio.sleep(60)
            raise AssertionError("test timeout did not fire")

    async def scenario() -> None:
        settings = Settings(
            app_env="test",
            database_url=database_url,
            genie_provider_seconds=1,
            genie_provider_concurrency=1,
        )
        quota = ProviderQuota(db, settings)
        with pytest.raises(TimeoutError):
            await LimitedProvider(Waiting(), quota).complete([], [])
        with pytest.raises(DomainError) as error:
            quota.reserve(20, 20)
        assert error.value.code == "PROVIDER_BUSY"
        monkeypatch.setattr(quotas, "database_time", lambda _: quota_clock + timedelta(seconds=20))
        inner = Waiting()
        task = asyncio.create_task(LimitedProvider(inner, quota).complete([], []))
        await asyncio.wait_for(inner.started.wait(), timeout=4)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        monkeypatch.setattr(quotas, "database_time", lambda _: quota_clock + timedelta(seconds=40))
        reserved = quota.reserve(100, 20)
        quota.finish(
            reserved, ProviderReply.model_validate({"choices": [{"message": {"content": "ok"}}]})
        )
        with Session(db) as session:
            day = int(quota_clock.timestamp()) // DAY * DAY
            row = session.get(QuotaWindow, ("provider-day", day))
            assert row and row.requests == 3 and row.tokens > 120
            assert not session.scalars(select(ProviderLease.id)).all()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("status", "code"), [(400, "PROVIDER_UNAVAILABLE"), (429, "PROVIDER_UPSTREAM_RATE_LIMITED")]
)
def test_definitive_provider_rejection_releases_concurrency_only(
    db: Engine, quota_clock: datetime, status: int, code: str
) -> None:
    responses = iter(
        [
            Response(
                status,
                headers={"retry-after": "19"},
                json={"error": {"message": "Synthetic provider rejection"}},
            ),
            Response(
                200,
                json={
                    "choices": [{"message": {"content": "Fixture"}}],
                    "usage": {"prompt_tokens": 32, "completion_tokens": 8, "total_tokens": 40},
                },
            ),
        ]
    )

    def complete(_: Request) -> Response:
        return next(responses)

    async def run() -> None:
        settings = Settings(app_env="test", genie_provider_concurrency=1)
        async with AsyncClient(transport=MockTransport(complete)) as http:
            provider = LimitedProvider(
                GroqProvider(http, SecretStr("fixture-only"), settings),
                ProviderQuota(db, settings),
            )
            with pytest.raises(DomainError) as denied:
                await provider.complete([], [])
            assert denied.value.code == code
            if status == 429:
                assert denied.value.retry_after == 19
            assert (await provider.complete([], [])).message.content == "Fixture"
        with Session(db) as session:
            row = session.get(QuotaWindow, ("provider-day", int(quota_clock.timestamp())))
            assert row and row.requests == 2 and row.tokens > 40
            assert not session.scalars(select(ProviderLease.id)).all()

    asyncio.run(run())


def test_oversized_provider_request_does_not_reserve_or_call(
    db: Engine, quota_clock: datetime
) -> None:
    async def verify() -> None:
        settings = Settings(app_env="test", genie_provider_tokens_per_minute=7000)
        inner = Scripted([])
        provider = LimitedProvider(inner, ProviderQuota(db, settings))
        with pytest.raises(DomainError) as denied:
            await provider.complete([{"role": "user", "content": "a" * 6000}], [])
        assert denied.value.code == "PROVIDER_REQUEST_TOO_LARGE"
        assert not inner.requests
        with Session(db) as session:
            assert session.get(QuotaWindow, ("provider-day", int(quota_clock.timestamp()))) is None

    asyncio.run(verify())


def test_token_and_estimated_spending_ceilings_apply_independently(
    db: Engine,
    quota_clock: datetime,
) -> None:
    token_ceiling = Settings(app_env="test", genie_provider_tokens_per_day=1)
    spending_ceiling = Settings(
        app_env="test",
        genie_input_price_nanos=170,
        genie_output_price_nanos=360,
        genie_provider_budget_nanos=1,
    )
    for config in (token_ceiling, spending_ceiling):
        with pytest.raises(DomainError) as denied:
            ProviderQuota(db, config).reserve(10, 10)
        assert denied.value.code == "PROVIDER_DAILY_LIMIT"
    with Session(db) as session:
        start = int(quota_clock.timestamp())
        assert session.get(QuotaWindow, ("provider-minute", start)) is None
        assert session.get(QuotaWindow, ("provider-day", start)) is None


def test_minute_token_reservations_cover_boundary_and_isolate_daily_cap(
    db: Engine, quota_clock: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(app_env="test", genie_provider_tokens_per_minute=100)
    quota = ProviderQuota(db, settings)
    first = quota.reserve(50, 10)
    quota.finish(first, None)
    monkeypatch.setattr(quotas, "database_time", lambda _: quota_clock + timedelta(minutes=1))
    with pytest.raises(DomainError) as denied:
        quota.reserve(40, 1)
    assert denied.value.code == "PROVIDER_RATE_LIMITED"
    same_boundary = quota.reserve(35, 5)
    quota.finish(same_boundary, None)
    monkeypatch.setattr(quotas, "database_time", lambda _: quota_clock + timedelta(minutes=2))
    last = quota.reserve(59, 1)
    quota.finish(last, None)

    # A new test can use an earlier clock; it must not inherit this test's lease.
    monkeypatch.setattr(quotas, "database_time", lambda _: quota_clock - timedelta(days=1))
    earlier = quota.reserve(59, 1)
    quota.finish(earlier, None)


def test_production_groq_caps_and_missing_secret_keep_commerce_configurable() -> None:
    defaults = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        genie_provider_mode="groq",
        genie_provider_calls_per_day=100,
    )
    assert not defaults.live_provider_enabled
    assert not defaults.genie_eval_live_enabled
    assert defaults.genie_provider_calls_per_day == 35
    assert defaults.genie_provider_calls_per_minute == 5
    assert defaults.genie_provider_tokens_per_minute == 7000
    assert defaults.genie_provider_tokens_per_day == 85_000
    assert defaults.genie_provider_concurrency == 1


def test_production_shaped_discovery_order_and_continuation_admit_under_free_ceiling(
    db: Engine, database_url: SecretStr, quota_clock: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Meter(ProviderQuota):
        reservations: list[int]

        def reserve(self, prompt: int, completion: int) -> quotas.Reservation:
            self.reservations.append(prompt + completion)
            return super().reserve(prompt, completion)

    class Model(Scripted):
        async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
            result = await super().complete(messages, tools)
            assert result.usage is not None
            usage = result.usage.model_copy(update={"prompt_tokens": 750, "total_tokens": 758})
            return result.model_copy(update={"usage": usage})

    async def scenario() -> None:
        settings = Settings(app_env="production", genie_provider_mode="groq")
        assert settings.genie_provider_tokens_per_minute == 7000
        minute = quota_clock
        monkeypatch.setattr(quotas, "database_time", lambda _: minute)
        for text in ("Find a vegetarian meal", "Show me a quick dinner", "Order a chicken biryani"):
            minute += timedelta(minutes=3)
            provider = Model([("search_restaurants", {"limit": 4}), "Catalogue found"])
            quota = Meter(db, settings)
            quota.reservations = []
            async with server(database_url, LimitedProvider(provider, quota)) as http:
                token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[])
                conversation = await new_conversation(http, token)
                events = await stream(http, token, conversation, text)
                errors = [event["payload"]["code"] for event in events if event["type"] == "error"]
                print(text, quota.reservations, errors)
                assert not errors, (text, quota.reservations, errors)
                definitions = provider.requests[0][1]
                names = {tool["function"]["name"] for tool in definitions}
                assert names == {"search_restaurants", "get_menu"} | (
                    {"add_to_cart"} if text.startswith("Order") else set()
                )
                messages = provider.requests[1][0]
                assert messages[-2]["tool_calls"][0]["id"] == messages[-1]["tool_call_id"]
                assert 0 < max(quota.reservations) <= 7000 - 758
                assert len(quota.reservations) == 2

    asyncio.run(scenario())


def test_live_evaluator_access_is_opt_in_and_mcp_works(
    database_url: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Inject a fixture at the normal provider construction seam. The HTTP client is never used.
    fixture = Scripted(["How many portions would you like?"])
    monkeypatch.setattr("twiggy.main.GroqProvider", lambda *_: fixture)

    async def scenario() -> None:
        async with server(
            database_url, None, genie_provider_mode="groq", groq_api_key=SecretStr("fixture-only")
        ) as http:
            token = await mint(http)
            cid = await new_conversation(http, token)
            response = await stream(http, token, cid, "Find a vegetarian meal")
            assert payload(response, "error")["code"] == "EVAL_LIVE_DISABLED"
            assert not fixture.requests
            async with connect(str(http.base_url).rstrip("/") + "/mcp", token) as client:
                assert any(tool.name == "view_cart" for tool in (await client.list_tools()).tools)

    asyncio.run(scenario())


def test_two_api_instances_share_live_provider_capacity(
    database_url: SecretStr,
    quota_clock: datetime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        entered = asyncio.Event()
        done = asyncio.Event()
        fixture = Scripted(["How many portions would you like?"])

        class HoldingProvider:
            model = fixture.model

            async def complete(
                self, messages: list[Payload], tools: list[Payload]
            ) -> ProviderReply:
                entered.set()
                await done.wait()
                return await fixture.complete(messages, tools)

        monkeypatch.setattr("twiggy.main.GroqProvider", lambda *_: HoldingProvider())
        settings = {
            "genie_provider_mode": "groq",
            "genie_eval_live_enabled": True,
            "groq_api_key": SecretStr("fixture-only"),
            "genie_provider_concurrency": 1,
        }
        async with (
            server(database_url, None, **settings) as one,
            server(database_url, None, **settings) as two,
        ):
            token1, token2 = await mint(one), await mint(two)
            id1, id2 = await new_conversation(one, token1), await new_conversation(two, token2)
            first = asyncio.create_task(stream(one, token1, id1, "Find a vegetarian meal"))
            try:
                await asyncio.wait_for(entered.wait(), timeout=6)
                blocked = await stream(two, token2, id2, "Find a vegetarian meal")
                error = payload(blocked, "error")
                assert error["code"] == "PROVIDER_BUSY" and error["retry_after_seconds"] > 0
                assert (await two.get("/api/cart", headers=headers(token2))).status_code == 200
                assert not fixture.requests
            finally:
                done.set()
                await first
            assert len(fixture.requests) == 1

    asyncio.run(scenario())


def test_cleanup_preserves_active_tokens_and_evaluation_evidence(
    fixture_apps: tuple[TestClient, TestClient],
    db: Engine,
) -> None:
    one, _ = fixture_apps
    tokens = [one.post("/api/eval/token", json=BODY).json()["token"] for _ in range(3)]
    assert one.post("/api/genie/conversations", headers=headers(tokens[1])).status_code == 201
    now = datetime.now(UTC)
    aged: list[UUID] = []
    with Session(db) as session, session.begin():
        for token in tokens[:2]:
            identity = session.scalar(
                update(AccessToken)
                .where(AccessToken.token_hash == token_hash(token))
                .values(issued_at=now - timedelta(days=10), expires_at=now - timedelta(days=9))
                .returning(AccessToken.user_id)
            )
            assert identity is not None
            aged.append(identity)
        session.execute(
            update(User).where(User.id.in_(aged)).values(created_at=now - timedelta(days=10))
        )
    assert one.get("/api/cart", headers=headers(tokens[0])).status_code == 401
    with Session(db) as session, session.begin():
        assert cleanup(session, apply=False)["unused_evaluators"] >= 1
        assert session.get(User, aged[0]) is not None
        cleanup(session, apply=True)
    with Session(db) as session:
        assert session.get(User, aged[0]) is None and session.get(User, aged[1]) is not None
    assert one.get("/api/cart", headers=headers(tokens[2])).status_code == 200
