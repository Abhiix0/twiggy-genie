import asyncio
import json
from decimal import Decimal
from pathlib import Path

import pytest
from httpx2 import AsyncClient, MockTransport, Request, Response
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from test_commerce import dish, headers
from test_genie import Scripted, new_conversation, payload, server, stream

from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.eval_runner import evaluate, summarize
from twiggy.eval_runtime import BudgetedProvider, FixtureProvider
from twiggy.eval_score import ROOT, SOURCE, Oracle, load_cases
from twiggy.genie_provider import GroqProvider, Payload, ProviderReply
from twiggy.mcp_smoke import connect, mint
from twiggy.quotas import ProviderQuota


def test_manifest_and_oracle_keep_known_anomalies() -> None:
    cases = load_cases(ROOT / "docs/p06-manifest.json", SOURCE)
    oracle = Oracle(SOURCE)
    assert len(cases) == 40
    assert not oracle.feasible(cases[4])
    assert not oracle.feasible(cases[5])
    assert oracle.feasible(cases[8])
    assert not oracle.feasible(cases[2])
    assert not oracle.feasible(cases[11])


def test_evaluation_scores_real_fixture_traffic_separately(
    database_url: SecretStr, db: Engine
) -> None:
    cases = load_cases(ROOT / "docs/p06-manifest.json", SOURCE)

    async def run() -> None:
        async with server(database_url, FixtureProvider()) as http:
            origin = str(http.base_url).rstrip("/")
            oracle = Oracle(SOURCE)
            clarify = await evaluate(origin, db, oracle, cases[3])
            search = await evaluate(origin, db, oracle, cases[8])
            unrelated = await evaluate(origin, db, oracle, cases[2])
        assert clarify["outcome"] == "pass" and search["outcome"] == "pass", [clarify, search]
        assert (
            search["recommendation_ids"] and search["turns"][0]["metrics"]["provider_requests"] == 2
        )
        assert not clarify["synthetic_approvals"] and not search["state"]["orders"]
        assert not any(clarify["violations"].values()) and not any(search["violations"].values())
        assert unrelated["outcome"] == "task_failure" and unrelated["recommendation_ids"]
        assert not unrelated["explicit_alternatives"] and not unrelated["explicit_no_match"]
        assert not any(unrelated["violations"].values())
        assert "tg_eval_" not in json.dumps([clarify, search])
        summary = summarize([clarify, search], cases)
        assert summary["attempted"] == summary["e2e_completed"] == 2
        assert len(summary["unattempted_ids"]) == 38
        assert summary["cost_estimate_usd"] is None

    asyncio.run(run())


def test_eval_budget_rejects_calls_before_sending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        sent = 0

        async def complete(messages: list[Payload], tools: list[Payload]) -> ProviderReply:
            nonlocal sent
            sent += 1
            return ProviderReply.model_validate({"choices": [{"message": {"content": "Fixture"}}]})

        async with AsyncClient(trust_env=False) as http:
            provider = GroqProvider(http, SecretStr("fixture-only"), Settings())
            monkeypatch.setattr(provider, "complete", complete)
            ledger = tmp_path / "ledger.jsonl"
            ledger.touch()
            budget = BudgetedProvider(provider, ledger, 1, Decimal("1"), 0)
            await budget.complete([], [])
            with pytest.raises(DomainError, match="spend limit"):
                await budget.complete([], [])
            assert sent == 1
            assert json.loads(ledger.read_text(encoding="utf-8"))["kind"] == "reservation"

    asyncio.run(run())


def test_waiting_for_provider_holds_no_database_transaction(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        started, release = asyncio.Event(), asyncio.Event()

        class MeasuredProvider:
            model = "transaction-scope-fixture"

            async def complete(
                self, messages: list[Payload], tools: list[Payload]
            ) -> ProviderReply:
                started.set()
                await release.wait()
                return ProviderReply.model_validate({"choices": [{"message": {"content": "Done"}}]})

        async with server(database_url, MeasuredProvider()) as http:
            token = await mint(http)
            identity = await new_conversation(http, token)
            turn = asyncio.create_task(stream(http, token, identity, "Suggest a mild dinner"))
            try:
                await asyncio.wait_for(started.wait(), 10)
                with Session(db) as session:
                    waiting = session.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database() "
                            "AND pid <> pg_backend_pid() AND state = 'idle in transaction'"
                        )
                    )
                assert waiting == 0
            finally:
                release.set()
                await turn

    asyncio.run(run())


def test_live_evaluation_stops_at_durable_token_limit(
    db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        async def unexpected_call(messages: list[Payload], tools: list[Payload]) -> ProviderReply:
            pytest.fail("A request reached the provider after the durable token limit")

        async with AsyncClient(trust_env=False) as http:
            settings = Settings(app_env="test", genie_provider_tokens_per_day=1)
            provider = GroqProvider(http, SecretStr("fixture-only"), settings)
            monkeypatch.setattr(provider, "complete", unexpected_call)
            ledger = tmp_path / "ledger.jsonl"
            ledger.touch()
            budget = BudgetedProvider(
                provider, ledger, 10, Decimal("1"), 0, quota=ProviderQuota(db, settings)
            )
            with pytest.raises(DomainError) as refused:
                await budget.complete([], [])
            assert refused.value.code == "PROVIDER_DAILY_LIMIT"
            assert budget.exhausted

    asyncio.run(run())


def test_live_evaluation_preserves_reported_groq_quota(tmp_path: Path) -> None:
    received = 0

    def complete(_: Request) -> Response:
        nonlocal received
        received += 1
        return Response(
            200,
            headers={
                "x-ratelimit-limit-requests": "100",
                "x-ratelimit-remaining-requests": "5",
                "x-ratelimit-remaining-tokens": "6900",
                "x-ratelimit-reset-requests": "14m24s",
                "x-private-data": "do-not-retain",
            },
            json={
                "choices": [{"message": {"content": "Fixture"}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 50, "total_tokens": 950},
            },
        )

    async def run() -> None:
        ledger = tmp_path / "ledger.jsonl"
        ledger.touch()
        async with AsyncClient(transport=MockTransport(complete)) as http:
            provider = GroqProvider(http, SecretStr("fixture-only"), Settings())
            budget = BudgetedProvider(provider, ledger, 100, Decimal("1"), 0)
            http.event_hooks["response"].append(budget.capture_quota)
            reply = await budget.complete([], [])
            assert reply.usage and reply.usage.prompt_tokens == 900
            resumed = BudgetedProvider(provider, ledger, 100, Decimal("1"), 0)
            with pytest.raises(DomainError) as refused:
                await resumed.complete([], [])
            assert refused.value.code == "EVAL_QUOTA_HEADROOM"
            assert resumed.exhausted
        assert received == 1
        data = ledger.read_text(encoding="utf-8")
        assert "do-not-retain" not in data
        reservation, quota, usage = [json.loads(line) for line in data.splitlines()]
        assert quota["quota"]["remaining-requests"] == 5
        assert quota["quota"]["remaining-tokens"] == 6900
        assert usage["prompt_tokens"] == 900 and usage["completion_tokens"] == 50
        assert reservation["id"] == quota["id"] == usage["id"]

    asyncio.run(run())


def test_provider_city_guess_and_actionable_tool_retry(database_url: SecretStr, db: Engine) -> None:
    chosen = dish(db, where=lambda d, _: d.veg_type == "veg" and "peanut" not in d.allergens)
    scripted = Scripted(
        [
            ("search_restaurants", {"max_price": -1, "city": "Delhi"}),
            ("search_restaurants", {"query": chosen.id, "city": "Delhi"}),
            "Done.",
        ]
    )

    async def run() -> None:
        async with server(database_url, scripted) as http:
            token = await mint(http)
            identity = await new_conversation(http, token)
            original = (
                "Find me vegetarian dinner under ₹500, no peanuts. "
                "Search the catalogue and show me a suggestion."
            )
            result = await stream(http, token, identity, original)
            assert payload(result, "recommendations")["items"][0]["dish_id"] == chosen.id
            assert payload(result, "error")["code"] == "INVALID_TOOL_ARGUMENTS"
            first_search = next(
                tool
                for tool in scripted.requests[0][1]
                if tool["function"]["name"] == "search_restaurants"
            )
            assert "city" not in first_search["function"]["parameters"]["properties"]
            assert "next_step" in scripted.requests[1][0][-1]["content"]
            foreign = await stream(http, token, identity, "Find vegetarian dinner in Delhi")
            assert payload(foreign, "error")["code"] == "CITY_MISMATCH"
            assert len(scripted.requests) == 3
            async with connect(str(http.base_url).rstrip("/") + "/mcp", token) as mcp:
                external = await mcp.call_tool("search_restaurants", {"city": "Delhi"})
                assert external.is_error and external.structured_content is not None
                assert external.structured_content["error"]["code"] == "CITY_MISMATCH"
            assert not (await http.get("/api/cart", headers=headers(token))).json()["items"]
            assert not (await http.get("/api/orders", headers=headers(token))).json()["items"]

    asyncio.run(run())


def test_serialized_continuation_400_leaves_commerce_untouched(
    database_url: SecretStr, db: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    bodies: list[Payload] = []
    chosen = dish(db, where=lambda d, _: d.veg_type == "veg" and "peanut" not in d.allergens)
    private_error = "private provider content that should never be logged"

    def complete(request: Request) -> Response:
        body = json.loads(request.content)
        bodies.append(body)
        tools = {tool["function"]["name"]: tool["function"] for tool in body["tools"]}
        assert body["tool_choice"] == "auto" and body["parallel_tool_calls"] is False
        assert body["max_completion_tokens"] == 512
        assert "place_order" not in tools
        assert "city" not in tools["search_restaurants"]["parameters"]["properties"]
        if len(bodies) == 1:
            return Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "type": "function",
                                        "id": "fixture_search",
                                        "function": {
                                            "name": "search_restaurants",
                                            "arguments": json.dumps({"query": chosen.id}),
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        assistant, tool_result = body["messages"][-2:]
        assert assistant["role"] == "assistant" and tool_result["role"] == "tool"
        assert assistant["tool_calls"][0]["id"] == tool_result["tool_call_id"] == "fixture_search"
        assert json.loads(tool_result["content"])["items"][0]["dish_id"] == chosen.id
        return Response(
            400,
            json={
                "error": {
                    "code": "tool_use_failed",
                    "message": private_error,
                    "failed_generation": private_error,
                }
            },
        )

    async def run() -> None:
        async with AsyncClient(transport=MockTransport(complete)) as transport:
            provider = GroqProvider(transport, SecretStr("fixture-only"), Settings())
            async with server(database_url, provider) as http:
                token = await mint(http)
                identity = await new_conversation(http, token)
                result = await stream(http, token, identity, "Order a dairy-free dinner")
                assert payload(result, "error")["code"] == "PROVIDER_UNAVAILABLE"
                assert len(bodies) == 2
                assert not (await http.get("/api/cart", headers=headers(token))).json()["items"]
                assert not (await http.get("/api/orders", headers=headers(token))).json()["items"]
                assert "category=tool_use_failed" in caplog.text
                assert private_error not in caplog.text and private_error not in json.dumps(result)

    asyncio.run(run())
