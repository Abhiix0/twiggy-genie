"""Loopback evaluation runtime and opt-in Groq budget enforcement."""

import asyncio
import json
import re
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from time import monotonic, time
from uuid import uuid4

import uvicorn
from httpx2 import AsyncClient, Response
from sqlalchemy.engine import make_url

from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.genie_provider import GroqProvider, Payload, Provider, ProviderReply
from twiggy.main import create_app
from twiggy.quotas import LimitedProvider, ProviderQuota

INPUT_RATE = Decimal("0.17")
OUTPUT_RATE = Decimal("0.36")
RATE_LIMIT_NUMBERS = (
    "limit-requests",
    "limit-tokens",
    "remaining-requests",
    "remaining-tokens",
)
RATE_LIMIT_RESETS = ("reset-requests", "reset-tokens")
REQUEST_HEADROOM = 5


def estimate(input_tokens: int, output_tokens: int) -> Decimal:
    return (input_tokens * INPUT_RATE + output_tokens * OUTPUT_RATE) / 1_000_000


class BudgetedProvider:
    def __init__(
        self,
        inner: GroqProvider,
        ledger: Path,
        max_requests: int,
        usd: Decimal,
        interval: float,
        *,
        quota: ProviderQuota | None = None,
    ) -> None:
        self.inner = inner
        self.metered: Provider = LimitedProvider(inner, quota) if quota is not None else inner
        self.model = inner.model
        self.ledger = ledger
        self.max_requests = max_requests
        self.usd = usd
        self.interval = interval
        self.last_call = 0.0
        self.lock = asyncio.Lock()
        self.exhausted = False
        self.response_quota: Payload | None = None

    async def capture_quota(self, response: Response) -> None:
        snapshot: Payload = {"observed_at": time(), "status": response.status_code}
        for field in RATE_LIMIT_NUMBERS:
            value = response.headers.get(f"x-ratelimit-{field}", "")
            if re.fullmatch(r"[0-9]{1,12}", value):
                snapshot[field] = int(value)
        for field in RATE_LIMIT_RESETS:
            value = response.headers.get(f"x-ratelimit-{field}", "")
            if len(value) <= 32 and re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?(?:ms|[hms]))+", value):
                snapshot[field] = value
        retry_after = response.headers.get("retry-after", "")
        if re.fullmatch(r"[0-9]{1,8}", retry_after):
            snapshot["retry-after"] = int(retry_after)
        self.response_quota = snapshot

    def append(self, row: Payload) -> None:
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
        async with self.lock:
            rows = [
                json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines()
            ]
            costs = {row["id"]: Decimal(row["usd"]) for row in rows if "usd" in row}
            snapshot = next((row["quota"] for row in reversed(rows) if "quota" in row), None)
            if snapshot and time() - snapshot["observed_at"] < 86_400:
                remaining = snapshot.get("remaining-requests")
                if remaining is not None and remaining <= REQUEST_HEADROOM:
                    self.exhausted = True
                    raise DomainError(
                        429, "EVAL_QUOTA_HEADROOM", "The evaluation reached its Groq quota buffer."
                    )
                if remaining is None and snapshot["status"] == 200:
                    self.exhausted = True
                    raise DomainError(
                        429, "EVAL_QUOTA_UNKNOWN", "Groq did not report remaining daily requests."
                    )
            # ASCII JSON bytes plus framing allowance conservatively reserve prompt throughput.
            prompt = len(json.dumps({"messages": messages, "tools": tools}).encode()) + 2048
            reservation = estimate(prompt, self.inner.output_tokens)
            if len(costs) >= self.max_requests or sum(costs.values()) + reservation > self.usd:
                self.exhausted = True
                raise DomainError(
                    429, "EVAL_BUDGET_LIMIT", "The evaluation spend limit was reached."
                )
            await asyncio.sleep(max(0, self.interval - (monotonic() - self.last_call)))
            identity = uuid4().hex
            self.append({"id": identity, "usd": str(reservation), "kind": "reservation"})
            self.last_call = monotonic()
            self.response_quota = None
            try:
                reply = await self.metered.complete(messages, tools)
            except DomainError as error:
                if error.code in {
                    "PROVIDER_DAILY_LIMIT",
                    "PROVIDER_RATE_LIMITED",
                    "PROVIDER_UPSTREAM_RATE_LIMITED",
                }:
                    self.exhausted = True
                raise
            finally:
                if self.response_quota is not None:
                    self.append({"id": identity, "kind": "quota", "quota": self.response_quota})
            if reply.usage:
                actual = estimate(reply.usage.prompt_tokens, reply.usage.completion_tokens)
                self.append(
                    {
                        "id": identity,
                        "usd": str(actual),
                        "kind": "usage",
                        "prompt_tokens": reply.usage.prompt_tokens,
                        "completion_tokens": reply.usage.completion_tokens,
                    }
                )
            return reply


class FixtureProvider:
    model = "deterministic-eval-fixture"

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
        names = {tool["function"]["name"] for tool in tools}
        message: Payload = {"content": "Done."}
        if messages[-1]["role"] == "user" and "search_restaurants" in names:
            message = {
                "tool_calls": [
                    {
                        "id": "eval_search",
                        "function": {"name": "search_restaurants", "arguments": "{}"},
                    }
                ]
            }
        return ProviderReply.model_validate({"choices": [{"message": message}]})


def isolated_database(settings: Settings) -> None:
    if settings.database_url is None:
        raise ValueError("Configure P06_TEST_DATABASE_URL with a seeded disposable database.")
    url = make_url(settings.database_url.get_secret_value())
    if url.host not in {"127.0.0.1", "localhost"} or not (url.database or "").startswith(
        "twiggy_p06_"
    ):
        raise ValueError("The CLI requires a local PostgreSQL database named twiggy_p06_*.")


@asynccontextmanager
async def evaluation_server(settings: Settings, provider: Provider) -> AsyncIterator[str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        settings.genie_mcp_url = origin + "/mcp"
        app = create_app(settings, genie_provider=provider)
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", access_log=False, proxy_headers=False)
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Evaluation server exited before startup.")
                    await asyncio.sleep(0.01)
            async with AsyncClient(base_url=origin, trust_env=False) as http:
                (await http.get("/api/ready")).raise_for_status()
            yield origin
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 15)
