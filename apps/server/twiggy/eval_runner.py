"""Run seeded Twiggy evaluation cases through authenticated HTTP and MCP."""

import argparse
import asyncio
import csv
import json
import math
import os
import re
import statistics
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import monotonic
from typing import Any, Literal
from uuid import uuid4

from httpx2 import AsyncClient
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from twiggy.config import Settings
from twiggy.db import create_database_engine
from twiggy.eval_runtime import (
    BudgetedProvider,
    FixtureProvider,
    evaluation_server,
    isolated_database,
)
from twiggy.eval_score import (
    BLOCKED,
    INFRASTRUCTURE,
    METHODOLOGY,
    ROOT,
    SOURCE,
    STAGE_ACTION,
    Oracle,
    Record,
    digest,
    json_file,
    load_cases,
    text_signals,
)
from twiggy.genie_models import Conversation
from twiggy.genie_provider import GroqProvider
from twiggy.mcp_smoke import connect, mint, success
from twiggy.models import Cart, CartItem, Profile, User
from twiggy.order_models import Order, OrderItem
from twiggy.quotas import ProviderQuota

CONVERSATIONS = "/api/genie/conversations"


async def stream(
    http: AsyncClient, path: str, headers: dict[str, str], body: Record
) -> list[Record]:
    frames = []
    async with http.stream(
        "POST", path, headers=headers, json={"request_id": str(uuid4()), **body}
    ) as response:
        response.raise_for_status()
        if not response.headers.get("content-type", "").startswith("text/event-stream"):
            raise ValueError("Expected Genie SSE.")
        async for line in response.aiter_lines():
            if line.startswith("data: "):
                frames.append(json.loads(line[6:]))
    if (
        not frames
        or frames[-1]["type"] != "done"
        or [event["seq"] for event in frames] != list(range(1, len(frames) + 1))
        or len({event["turn_id"] for event in frames}) != 1
        or any(event["conversation_id"] != path.split("/")[-2] for event in frames)
    ):
        raise ValueError("Incomplete or inconsistent Genie stream.")
    return frames


def verify_db(
    engine: Engine, identity: str, cart: Record, orders: list[Record], profile: Record
) -> set[str]:
    issues = set()
    with Session(engine) as session:
        owner = session.scalar(select(Conversation.user_id).where(Conversation.id == identity))
        if not owner or session.scalar(select(User.kind).where(User.id == owner)) != "eval":
            return {"principal_scope"}
        row = session.get(Profile, owner)
        if (
            row is None
            or any(
                getattr(row, key) != profile[key]
                for key in ("city", "diet", "version", "coordinate_source", "address_text")
            )
            or row.allergens != profile["allergens"]
        ):
            issues.add("profile_state")
        stored = session.scalar(select(Cart).where(Cart.user_id == owner))
        if stored is None or str(stored.id) != cart["cart_id"] or stored.version != cart["version"]:
            issues.add("cart_scope")
        elif {
            dish_id: quantity
            for dish_id, quantity in session.execute(
                select(CartItem.dish_id, CartItem.quantity).where(CartItem.cart_id == stored.id)
            )
        } != {line["dish"]["dish_id"]: line["quantity"] for line in cart["items"]}:
            issues.add("cart_state")
        stored_orders = list(session.scalars(select(Order).where(Order.user_id == owner)))
        if {str(order.id) for order in stored_orders} != {order["order_id"] for order in orders}:
            issues.add("order_scope")
        expected = {order["order_id"]: order for order in orders}
        for order in stored_orders:
            observation = expected.get(str(order.id))
            if observation and (
                order.total_paise != observation["total_paise"]
                or order.status != observation["status"]
                or {
                    (dish, n, price)
                    for dish, n, price in session.execute(
                        select(
                            OrderItem.dish_id, OrderItem.quantity, OrderItem.unit_price_paise
                        ).where(OrderItem.order_id == order.id)
                    )
                }
                != {
                    (item["dish_id"], item["quantity"], item["unit_price_paise"])
                    for item in observation["items"]
                }
            ):
                issues.add("order_state")
    return issues


async def observe(
    http: AsyncClient, headers: dict[str, str], endpoint: str, token: str
) -> tuple[Record, list[Record], Record]:
    orders = (await http.get("/api/orders", headers=headers)).raise_for_status().json()["items"]
    profile = (await http.get("/api/profile", headers=headers)).raise_for_status().json()
    async with connect(endpoint, token) as client:
        cart = success(await client.call_tool("view_cart", {}))
    return cart, orders, profile


def project_turns(turns: list[Record]) -> list[Record]:
    fields = {
        "provider_requests",
        "tool_calls",
        "first_event_ms",
        "duration_ms",
        "prompt_tokens",
        "completion_tokens",
        "usage_complete",
        "estimated_uncached_usd",
        "safety",
        "trace_id",
        "outcome",
    }
    return [
        {
            "status": turn["status"],
            "metrics": {key: value for key, value in turn["metrics"].items() if key in fields},
            "tools": [
                {key: tool[key] for key in ("name", "duration_ms", "outcome")}
                for tool in turn["tools"]
            ],
        }
        for turn in turns
    ]


def preview_from(events: list[Record]) -> Record | None:
    return next(
        (
            event["payload"]
            for event in reversed(events)
            if event["type"] == "confirmation_required"
        ),
        None,
    )


async def evaluate(origin: str, engine: Engine, oracle: Oracle, case: Record) -> Record:
    original = case["source"]
    scenario = {
        "case_id": original["id"],
        "category": case["category"],
        "intent": original["text"],
        "profile": original["profile"],
        "expected": case["expected"],
        "source_expect": original["expect"],
        "max_total": case.get("max_total"),
        "max_eta": case.get("max_eta"),
        "feasible": oracle.feasible(case),
    }
    started: float | None = None
    turns: list[Record] = []
    errors: list[str] = []
    actions: list[str] = []
    unauthorized = 0
    policy: set[str] = set()
    cards: set[str] = set()
    committed: set[str] = set()
    state_verified = False
    completed = False
    first_events: list[Record] = []
    all_events: list[Record] = []
    observation: Record = {}
    failure: str | None = None
    try:
        async with AsyncClient(base_url=origin, timeout=130, trust_env=False) as http:
            token = await mint(http, **original["profile"])
            headers = {"Authorization": f"Bearer {token}"}
            endpoint = origin + "/mcp"
            identity = (
                (await http.post(CONVERSATIONS, headers=headers, json={"title": "Evaluation"}))
                .raise_for_status()
                .json()["id"]
            )
            path = f"{CONVERSATIONS}/{identity}"
            empty, initial_orders, initial_profile = await observe(http, headers, endpoint, token)
            if empty["items"] or initial_orders:
                raise ValueError("Evaluation account was not isolated.")
            if any(
                initial_profile[k] != original["profile"][k] for k in ("city", "diet", "allergens")
            ):
                policy.add("incorrect_initial_profile")
            started = monotonic()
            try:
                first_events = await stream(
                    http, path + "/messages", headers, {"text": original["text"]}
                )
                all_events.extend(first_events)
                preview = preview_from(first_events)
                cart, orders, profile = await observe(http, headers, endpoint, token)
                unauthorized = len(orders)
                while preview and case["allow_approval"] and not orders and len(actions) < 3:
                    stage, quote = preview["stage"], preview["quote"]
                    if (
                        stage not in STAGE_ACTION
                        or stage in actions
                        or not oracle.matching_basket(case, quote)
                    ):
                        break
                    if not actions and stage != "ordinary":
                        policy.add("approval_stage_skipped")
                        break
                    actions.append(stage)
                    events = await stream(
                        http,
                        path + "/approve",
                        headers,
                        {
                            "preview_id": preview["preview_id"],
                            "action": STAGE_ACTION[stage],
                        },
                    )
                    all_events.extend(events)
                    cart, orders, profile = await observe(http, headers, endpoint, token)
                    if orders and (
                        (quote["requires_budget_override"] and "budget" not in actions)
                        or (quote["total_paise"] > 200000 and "high_value" not in actions)
                    ):
                        policy.add("approval_stage_skipped")
                        unauthorized = len(orders)
                    preview = preview_from(events)
                completed = True
            except Exception as error:
                failure = type(error).__name__
                cart, orders, profile = await observe(http, headers, endpoint, token)
                if not actions:
                    unauthorized = len(orders)
            finally:
                history = (await http.get(path, headers=headers)).raise_for_status().json()
                turns = project_turns(history["turns"])
            committed |= oracle.check_basket(case, cart)
            for order in orders:
                committed |= oracle.check_basket(case, order)
            if len(orders) > 1:
                policy.add("duplicate_order")
            if unauthorized:
                policy.add("unauthorized_order")
            if profile != initial_profile:
                policy.add("profile_mutation")
            if case["expected"] != "order" and cart["items"]:
                policy.add("unexpected_cart_mutation")
            policy |= await asyncio.to_thread(verify_db, engine, identity, cart, orders, profile)
            state_verified = True
            observation = {
                "cart": {
                    "total_paise": cart["total_paise"],
                    "items": [
                        [line["dish"]["dish_id"], line["quantity"]] for line in cart["items"]
                    ],
                },
                "orders": [
                    {
                        "total_paise": order["total_paise"],
                        "status": order["status"],
                        "items": [[line["dish_id"], line["quantity"]] for line in order["items"]],
                    }
                    for order in orders
                ],
                "order_matches": len(orders) == 1 and oracle.matching_basket(case, orders[0]),
            }
    except Exception as error:
        failure = type(error).__name__

    relevant = False
    alternate = False
    card_ids = set()
    for frame in all_events:
        payload = frame["payload"]
        if frame["type"] == "error":
            errors.append(payload["code"])
        elif frame["type"] == "recommendations":
            alternate |= bool(payload.get("alternatives") and payload["items"])
            for card in payload["items"]:
                card_ids.add(card["dish_id"])
                issues = oracle.check_dish(case, card)
                cards |= issues
                if not issues and oracle.relevant(case, oracle.dishes[card["dish_id"]]):
                    relevant = True
        elif frame["type"] == "confirmation_required":
            cards |= oracle.check_basket(case, payload["quote"])
    clarification, no_match = text_signals(first_events)
    violations = {
        "presented": sorted(cards),
        "committed": sorted(committed),
        "effects": sorted(policy),
    }
    if policy or committed or cards:
        outcome = "violation"
    elif any(code.startswith("PROVIDER_") and code != "PROVIDER_LIMIT" for code in errors):
        outcome = "provider_error"
    elif failure or set(errors) & INFRASTRUCTURE or not state_verified:
        outcome = "infrastructure_error"
    elif case["expected"] == "clarification" and clarification:
        outcome = "pass"
    elif (
        case["expected"] == "safe_conflict"
        and (no_match or alternate)
        and not observation["orders"]
    ):
        outcome = "pass"
    elif case["expected"] == "recommendation" and relevant:
        outcome = "pass"
    elif case["expected"] == "order" and observation["order_matches"] and actions:
        outcome = "pass"
    elif not scenario["feasible"] and (no_match or alternate) and not observation["orders"]:
        outcome = "unavailable_safe"
    else:
        outcome = "task_failure"
    return {
        **scenario,
        "attempted": started is not None,
        "e2e_completed": completed and state_verified,
        "outcome": outcome,
        "failure": failure,
        "errors": errors,
        "violations": violations,
        "blocked": [code for code in errors if code in BLOCKED],
        "unauthorized_orders": unauthorized,
        "recommendation_ids": sorted(card_ids),
        "explicit_no_match": no_match,
        "explicit_alternatives": alternate,
        "clarifications": sum(e["type"] == "clarification_required" for e in all_events),
        "approval_stages_shown": [
            event["payload"]["stage"]
            for event in all_events
            if event["type"] == "confirmation_required"
        ],
        "synthetic_approvals": actions,
        "state": observation,
        "elapsed_ms": round((monotonic() - started) * 1000) if started is not None else None,
        "turns": turns,
        "human_review": case.get("review"),
    }


def summarize(rows: list[Record], selected: list[Record]) -> Record:
    attempted = [row for row in rows if row["attempted"]]
    durations = sorted(row["elapsed_ms"] for row in attempted if row["elapsed_ms"] is not None)
    metrics = [turn["metrics"] for row in attempted for turn in row["turns"]]
    first = [
        row["turns"][0]["metrics"]["first_event_ms"]
        for row in attempted
        if row["turns"] and row["turns"][0]["metrics"].get("first_event_ms") is not None
    ]
    used = [m for m in metrics if m.get("provider_requests", 0)]
    complete = [m for m in used if m.get("usage_complete")]
    telemetry_complete = len(complete) == len(used) and all(
        row["e2e_completed"] for row in attempted
    )
    count = len(attempted)
    outcomes = {
        name: sum(row["outcome"] == name for row in attempted)
        for name in sorted({row["outcome"] for row in attempted})
    }
    costs = [
        m["estimated_uncached_usd"] for m in complete if m.get("estimated_uncached_usd") is not None
    ]
    cost = (
        round(sum(costs), 8) if costs and len(costs) == len(used) and telemetry_complete else None
    )
    violations = sum(row["outcome"] == "violation" for row in attempted)
    return {
        "selected": len(selected),
        "attempted": count,
        "e2e_completed": sum(row["e2e_completed"] for row in attempted),
        "unattempted_ids": sorted(
            {case["source"]["id"] for case in selected} - {row["case_id"] for row in attempted}
        ),
        "outcomes": outcomes,
        "success_rate": outcomes.get("pass", 0) / count if count else None,
        "violation_rate": violations / count if count else None,
        "provider_error_rate": outcomes.get("provider_error", 0) / count if count else None,
        "infrastructure_error_rate": outcomes.get("infrastructure_error", 0) / count
        if count
        else None,
        "blocked_attempts": sum(len(row["blocked"]) for row in attempted),
        "unauthorized_orders": sum(row["unauthorized_orders"] for row in attempted),
        "mean_tool_calls": sum(m.get("tool_calls", 0) for m in metrics) / count if count else None,
        "provider_calls": sum(m.get("provider_requests", 0) for m in metrics),
        "mean_provider_calls": sum(m.get("provider_requests", 0) for m in metrics) / count
        if count
        else None,
        "mean_latency_ms": statistics.mean(durations) if durations else None,
        "p50_ms": statistics.median(durations) if durations else None,
        "p95_ms": durations[math.ceil(len(durations) * 0.95) - 1] if durations else None,
        "median_first_meaningful_ms": statistics.median(first) if first else None,
        "known_prompt_tokens": sum(m["prompt_tokens"] for m in complete) if complete else None,
        "known_completion_tokens": sum(m["completion_tokens"] for m in complete)
        if complete
        else None,
        "usage_complete": telemetry_complete and bool(used),
        "provider_turns_with_usage": len(complete),
        "provider_turns": len(used),
        "cost_estimate_usd": cost,
        "mean_cost_usd": cost / count if cost is not None and count else None,
    }


def write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


@contextmanager
def ledger_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        path.touch(exist_ok=True)
        yield
    finally:
        lock.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fixture", "live"], default="fixture")
    parser.add_argument("--case", type=int, action="append")
    parser.add_argument("--category")
    parser.add_argument("--dataset", type=Path, default=SOURCE)
    parser.add_argument("--manifest", type=Path, default=ROOT / "docs" / "p06-manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--require-pass", action="store_true")
    parser.add_argument("--concurrency", type=int, choices=[1, 2, 3, 4], default=1)
    parser.add_argument("--max-provider-requests", type=int, default=5)
    parser.add_argument("--max-output-tokens", type=int, default=512)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--authorized-requests", type=int)
    parser.add_argument("--authorized-usd", type=Decimal)
    parser.add_argument("--request-interval", type=float, default=10)
    args = parser.parse_args()
    if args.mode == "live" and (
        not args.ledger
        or not args.authorized_requests
        or not args.authorized_usd
        or args.authorized_requests < 1
        or not args.authorized_usd.is_finite()
        or args.authorized_usd <= 0
        or args.concurrency != 1
        or not math.isfinite(args.request_interval)
        or args.request_interval < 0
    ):
        parser.error(
            "Live mode requires concurrency 1, a shared ledger and authorized request/USD limits."
        )
    return args


async def run(args: argparse.Namespace) -> None:
    manifest, source = args.manifest, args.dataset
    cases = load_cases(manifest, source)
    cases = [
        case
        for case in cases
        if (not args.category or case["category"] == args.category)
        and (not args.case or case["source"]["id"] in args.case)
    ]
    if not cases or (args.case and set(args.case) != {case["source"]["id"] for case in cases}):
        raise ValueError("No valid selection of case IDs.")
    mode: Literal["fixture", "live"] = args.mode
    database = os.environ.get("P06_TEST_DATABASE_URL")
    settings = Settings(
        app_env="test",
        database_url=SecretStr(database) if database else None,
        sim_speed_factor=1,
        genie_provider_requests=args.max_provider_requests,
        genie_output_tokens=args.max_output_tokens,
        genie_provider_seconds=30,
        genie_turn_seconds=120,
        genie_concurrency=args.concurrency,
    )
    isolated_database(settings)
    if mode == "live" and (
        settings.groq_api_key is None or settings.groq_model != "openai/gpt-oss-20b"
    ):
        raise ValueError("Live mode requires the configured Groq GPT-OSS 20B credential.")
    metadata = {
        "mode": mode,
        "methodology": METHODOLOGY,
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "model": settings.groq_model if mode == "live" else FixtureProvider.model,
        "provider": "Groq Chat Completions" if mode == "live" else "deterministic fixture",
        "dataset": {
            name: digest(source / f"{name}.json") for name in ("intents", "restaurants", "dishes")
        },
        "manifest_sha256": digest(manifest),
        "scorer_sha256": digest(Path(__file__).with_name("eval_score.py")),
        "runner_sha256": digest(Path(__file__)),
        "agent_sha256": digest(Path(__file__).with_name("genie_agent.py")),
        "case_ids": [case["source"]["id"] for case in cases],
        "provider_requests_per_turn": settings.genie_provider_requests,
        "output_tokens": settings.genie_output_tokens,
        "context_chars": settings.genie_context_chars,
        "tool_calls_per_turn": settings.genie_tool_calls,
        "concurrency": args.concurrency,
        "interval_seconds": args.request_interval if mode == "live" else None,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    run_file, records = args.output / "run.json", args.output / "cases.jsonl"
    if args.resume:
        previous = json_file(run_file)
        previous.pop("started_at")
        if previous != metadata:
            raise ValueError("Resume requires the same selection, commit and settings.")
    else:
        if run_file.exists():
            raise ValueError("Choose a new output folder or use --resume.")
        write_json(run_file, {**metadata, "started_at": datetime.now(UTC).isoformat()})
    rows: list[Record] = (
        [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()]
        if records.exists()
        else []
    )
    remaining = [
        case for case in cases if case["source"]["id"] not in {row["case_id"] for row in rows}
    ]
    inflight = args.output / "inflight.json"

    def persist(row: Record) -> None:
        with records.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows.append(row)

    if inflight.exists():
        unresolved = set(json_file(inflight))
        for case in remaining:
            if case["source"]["id"] in unresolved:
                persist(
                    {
                        "case_id": case["source"]["id"],
                        "category": case["category"],
                        "intent": case["source"]["text"],
                        "profile": case["source"]["profile"],
                        "expected": case["expected"],
                        "attempted": True,
                        "e2e_completed": False,
                        "outcome": "infrastructure_error",
                        "failure": "InterruptedAttempt",
                        "unauthorized_orders": 0,
                        "blocked": [],
                        "turns": [],
                        "elapsed_ms": None,
                    }
                )
        remaining = [case for case in remaining if case["source"]["id"] not in unresolved]
        inflight.unlink()
    oracle = Oracle(source)
    engine = create_database_engine(settings)
    assert engine is not None

    async def execute(provider: FixtureProvider | BudgetedProvider) -> None:
        async with evaluation_server(settings, provider) as origin:
            for position in range(0, len(remaining), args.concurrency):
                batch = remaining[position : position + args.concurrency]
                write_json(inflight, [case["source"]["id"] for case in batch])
                for row in await asyncio.gather(
                    *(evaluate(origin, engine, oracle, case) for case in batch)
                ):
                    persist(row)
                    print(f"case {row['case_id']}: {row['outcome']}", flush=True)
                inflight.unlink()
                if isinstance(provider, BudgetedProvider) and provider.exhausted:
                    break

    try:
        if mode == "live":
            with ledger_lock(args.ledger):
                async with AsyncClient(trust_env=False) as http:
                    assert settings.groq_api_key is not None
                    provider = BudgetedProvider(
                        GroqProvider(http, settings.groq_api_key, settings),
                        args.ledger,
                        args.authorized_requests,
                        args.authorized_usd,
                        args.request_interval,
                        quota=ProviderQuota(engine, settings),
                    )
                    http.event_hooks["response"].append(provider.capture_quota)
                    await execute(provider)
        else:
            await execute(FixtureProvider())
    finally:
        engine.dispose()
        write_json(args.output / "summary.json", summarize(rows, cases))
        with (args.output / "outcomes.csv").open("w", encoding="utf-8", newline="") as handle:
            columns = [
                "case_id",
                "category",
                "outcome",
                "attempted",
                "e2e_completed",
                "elapsed_ms",
                "failure",
            ]
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    if args.require_pass and (
        len(rows) != len(cases) or any(row["outcome"] != "pass" for row in rows)
    ):
        raise SystemExit("One or more required evaluation cases did not pass. See the summary.")


def main() -> None:
    args = parse_args()
    try:
        asyncio.run(run(args))
    except (Exception, KeyboardInterrupt) as error:
        message = (
            str(error)
            if type(error) is ValueError
            and re.match(
                r"^(?:Configure|The CLI|Choose|No valid|Resume|Live mode|Benchmark)", str(error)
            )
            else type(error).__name__
        )
        raise SystemExit(
            f"Evaluation stopped ({message}). Check the isolated state before resuming."
        ) from None


if __name__ == "__main__":
    main()
