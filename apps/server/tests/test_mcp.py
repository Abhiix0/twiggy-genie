import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from math import floor
from threading import Event
from typing import Literal
from uuid import UUID, uuid4

import httpx2
import pytest
from conftest import TEST_PROJECT, FixtureSigner
from fastapi import FastAPI
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from live_http import live_server
from mcp import Client, types
from mcp.shared.exceptions import MCPError, RequestTimeoutError
from pydantic import SecretStr
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_commerce import dish, headers, owner_token
from test_orders import ManualClock, order_state

from twiggy import cart
from twiggy.config import Settings
from twiggy.main import create_app
from twiggy.mcp_smoke import MANDATORY_TOOLS, connect, mint, success
from twiggy.models import AccessToken, Restaurant
from twiggy.schemas import CartView

FRONTEND_ORIGIN = "https://fixture-frontend.example.invalid"


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def server(
    database_url: SecretStr,
    clock: ManualClock,
    signer: FixtureSigner,
    monkeypatch: pytest.MonkeyPatch,
) -> FastAPI:
    app = create_app(
        Settings(
            app_env="production",
            database_url=database_url,
            supabase_url=TEST_PROJECT,
            mcp_allowed_origins=(FRONTEND_ORIGIN,),
        ),
        order_clock=clock,
    )
    monkeypatch.setattr(app.state.supabase_verifier.jwks, "fetch_data", signer.keys)
    return app


def code(result: types.CallToolResult) -> str:
    assert result.is_error and result.structured_content
    assert result.structured_content["ok"] is False
    value: str = result.structured_content["error"]["code"]
    return value


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_mandatory_evaluator_workflow(
    server: FastAPI, db: Engine, clock: ManualClock, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            token, foreign = await mint(http, budget=1000), await mint(http, city="Pune")
            owner, _ = owner_token(db, token)
            outsider, _ = owner_token(db, foreign)
            wire: list[tuple[int, str]] = []
            url = f"{origin}/mcp"
            async with connect(url, token, mode=mode, wire=wire) as client:
                assert client.protocol_version == (
                    "2025-11-25" if mode == "legacy" else "2026-07-28"
                )
                listed = {item.name: item for item in (await client.list_tools()).tools}
                assert MANDATORY_TOOLS <= listed.keys() and "hello" not in listed
                assert all(item.output_schema and item.annotations for item in listed.values())
                assert listed["place_order"].input_schema["required"] == ["confirmation_id"]
                assert listed["view_cart"].input_schema["additionalProperties"] is False
                result = await client.call_tool(
                    "search_restaurants",
                    {
                        "city": "Bengaluru",
                        "max_price": 500,
                        "diet": "veg",
                        "exclude_allergens": ["peanuts"],
                        "limit": 1,
                    },
                )
                block = result.content[0]
                assert isinstance(block, types.TextContent)
                assert json.loads(block.text) == result.structured_content
                Draft202012Validator(listed["search_restaurants"].output_schema).validate(
                    result.structured_content
                )
                matches = success(result)
                option = matches["items"][0]
                assert matches["limit"] == 1 and matches["has_more"] and option["is_open"]
                assert option["min_price"] * 100 == option["min_price_paise"]
                response = success(
                    await client.call_tool(
                        "get_menu",
                        {"restaurant_id": option["restaurant_id"], "max_price": 500, "limit": 2},
                    )
                )
                item = response["menu"]["items"][0]
                assert item["veg_type"] == "veg" and "peanut" not in item["allergens"]
                cart = success(await client.call_tool("add_to_cart", {"dish_id": item["dish_id"]}))
                assert cart["total_paise"] == item["price_paise"]
                assert success(await client.call_tool("view_cart")) == cart
                quote = success(
                    await client.call_tool("preview_order", {"expected_version": cart["version"]})
                )
                assert quote["delivery_address"]["city"] == "Bengaluru"
                assert quote["total_paise"] == cart["total_paise"]
                assert not order_state(db, owner).orders
                args = {"confirmation_id": quote["confirmation_id"]}
                async with connect(url, foreign, mode=mode) as other:
                    left, right = await asyncio.gather(
                        client.call_tool("view_cart"),
                        other.call_tool("view_cart"),
                    )
                    assert success(left)["cart_id"] != success(right)["cart_id"]
                    assert success(right)["items"] == []
                    assert (
                        code(await other.call_tool("place_order", args)) == "CONFIRMATION_INVALID"
                    )
                    placed = success(await client.call_tool("place_order", args))
                    assert placed["total_paise"] == quote["total_paise"]
                    assert placed["status"] == "PLACED"
                    order_arg = {"order_id": placed["order_id"]}
                    for tool in ("track_order", "cancel_order"):
                        assert code(await other.call_tool(tool, order_arg)) == "NOT_FOUND"
                    assert success(await client.call_tool("track_order", order_arg)) == placed
                    assert (
                        success(await client.call_tool("cancel_order", order_arg))["status"]
                        == "CANCELLED"
                    )
                    replay = await client.call_tool("place_order", args)
                    assert code(replay) == "CONFIRMATION_USED"
                    validator = Draft202012Validator(listed["place_order"].output_schema)
                    validator.validate(replay.structured_content)
                    assert not validator.is_valid({"ok": True, "trace_id": "x", "data": {}})
                    assert not validator.is_valid({"ok": False, "trace_id": "x", "error": {}})
                final = order_state(db, owner)
                assert len(final.orders) == len(final.lines) == 1
                assert len(final.events) == 2 and not final.basket[2]
                assert not order_state(db, outsider).orders
                success(await client.call_tool("add_to_cart", {"dish_id": item["dish_id"]}))
                fresh = success(await client.call_tool("preview_order", {}))
                delivery = success(
                    await client.call_tool(
                        "place_order", {"confirmation_id": fresh["confirmation_id"]}
                    )
                )
                assert delivery["status"] == "PLACED"
                delivery_target = {"order_id": delivery["order_id"]}
                active = next(
                    row
                    for row in order_state(db, owner).orders
                    if str(row.id) == delivery["order_id"]
                )
                for expected, deadline in (
                    ("ACCEPTED", active.accepted_due_at),
                    ("PREPARING", active.preparing_due_at),
                    ("OUT_FOR_DELIVERY", active.dispatch_due_at),
                    ("DELIVERED", active.delivered_due_at),
                ):
                    clock.now = deadline
                    assert (
                        success(await client.call_tool("track_order", delivery_target))["status"]
                        == expected
                    )
                await reject(
                    db, owner, client, "cancel_order", delivery_target, "ORDER_NOT_CANCELLABLE"
                )
                assert len(order_state(db, owner).events) == 7
                content_type = "text/event-stream" if mode == "legacy" else "application/json"
                assert any(mime.startswith(content_type) for status, mime in wire if status == 200)

    asyncio.run(run())


def test_transport_security_and_reauthentication(server: FastAPI, db: Engine) -> None:
    async def run() -> None:
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            fresh, expired = await mint(http), await mint(http)
            _, expired_id = owner_token(db, expired)
            _, fresh_id = owner_token(db, fresh)
            now = datetime.now(UTC)
            with Session(db) as session, session.begin():
                session.execute(
                    update(AccessToken)
                    .where(AccessToken.id == expired_id)
                    .values(
                        issued_at=now - timedelta(days=2),
                        expires_at=now - timedelta(days=1),
                    )
                )
            for method in ("POST", "GET", "DELETE"):
                for credential in (
                    {},
                    {"Authorization": "Basic invalid"},
                    headers("tg_eval_invalid"),
                    headers(expired),
                    headers("p00-local-test-" + "a" * 32),
                ):
                    response = await http.request(method, "/mcp", headers=credential)
                    assert response.status_code == 401
                    assert response.headers["www-authenticate"] == "Bearer"
                    assert response.headers["cache-control"] == "no-store"
            for path in ("/mcp/", "/mcp/mcp"):
                response = await http.post(path)
                assert response.status_code == 404 and "location" not in response.headers

            auth = {
                **headers(fresh),
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            }
            for added, expected in (
                ({"Origin": "https://foreign.example"}, 403),
                ({"Host": "foreign.example"}, 421),
                ({"Mcp-Session-Id": str(uuid4())}, 400),
                ({"Accept": "text/plain"}, 406),
                ({"Content-Type": "text/plain"}, 400),
            ):
                response = await http.post("/mcp", headers={**auth, **added}, content=b"{}")
                assert response.status_code == expected
            malformed = await http.post(
                "/mcp",
                headers={**auth, "Origin": FRONTEND_ORIGIN},
                content=b"{",
            )
            assert malformed.status_code == 400 and malformed.json()["error"]["code"] == -32700
            oversized = await http.post("/mcp", headers=auth, content=b" " * (64 * 1024 + 1))
            assert oversized.status_code == 413
            async with connect(f"{origin}/mcp", fresh) as client:
                assert await client.list_tools()
                with Session(db) as session, session.begin():
                    session.execute(
                        update(AccessToken)
                        .where(AccessToken.id == fresh_id)
                        .values(
                            revoked_at=now,
                        )
                    )
                for method in ("POST", "GET", "DELETE"):
                    response = await http.request(method, "/mcp", headers=auth)
                    assert response.status_code == 401 and fresh not in response.text

    asyncio.run(run())


async def reject(
    db: Engine, owner: UUID, client: Client, tool: str, args: Mapping[str, object], expected: str
) -> None:
    before = order_state(db, owner)
    assert code(await client.call_tool(tool, dict(args))) == expected
    assert order_state(db, owner) == before


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_exact_checkout_threshold_with_and_without_default_overage(
    server: FastAPI, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            for total, first, second in (
                (1999, ("D0151", 12), ("D0154", 1)),
                (2000, ("D0151", 11), ("D0157", 2)),
                (2001, ("D0001", 5), ("D0004", 1)),
            ):
                for overage in (False, True):
                    token = await mint(http, budget=total - int(overage))
                    owner, _ = owner_token(db, token)
                    async with connect(f"{origin}/mcp", token, mode=mode) as sdk:
                        for dish_id, quantity in (first, second):
                            success(
                                await sdk.call_tool(
                                    "add_to_cart",
                                    {"dish_id": dish_id, "quantity": quantity, "max_total": total},
                                )
                            )
                        quote = success(await sdk.call_tool("preview_order", {}))
                        high_value = total > 2000
                        assert quote["total_paise"] == total * 100
                        assert quote["requires_budget_override"] is overage
                        assert quote["requires_high_value_confirmation"] is high_value
                        args = {"confirmation_id": quote["confirmation_id"]}
                        if overage:
                            await reject(
                                db, owner, sdk, "place_order", args, "BUDGET_APPROVAL_REQUIRED"
                            )
                            args["approve_budget_override"] = True
                        if high_value:
                            await reject(
                                db,
                                owner,
                                sdk,
                                "place_order",
                                {**args, "approve_high_value": True},
                                "HIGH_VALUE_APPROVAL_REQUIRED",
                            )
                            assert (
                                code(await sdk.call_tool("place_order", args))
                                == "HIGH_VALUE_APPROVAL_REQUIRED"
                            )
                            assert not order_state(db, owner).orders
                            args["approve_high_value"] = True
                        assert (
                            success(await sdk.call_tool("place_order", args))["total_paise"]
                            == total * 100
                        )
                        committed = order_state(db, owner)
                        assert len(committed.orders) == len(committed.events) == 1
                        assert len(committed.lines) == 2

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_cart_restrictions_and_edits(
    server: FastAPI, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        safe = dish(db, where=lambda d, _: d.veg_type == "veg" and "peanut" not in d.allergens)
        peer = dish(
            db,
            where=lambda d, _: (
                d.veg_type == "veg"
                and "peanut" not in d.allergens
                and d.restaurant_id != safe.restaurant_id
            ),
        )
        swap = dish(
            db,
            where=lambda d, _: (
                d.veg_type == "veg"
                and "peanut" not in d.allergens
                and d.restaurant_id == safe.restaurant_id
                and d.id != safe.id
            ),
        )
        meat = dish(db, where=lambda d, _: d.veg_type == "nonveg")
        non_jain = dish(db, where=lambda d, _: d.veg_type == "veg" and not d.jain_friendly)
        peanut = dish(db, where=lambda d, _: d.veg_type == "veg" and "peanut" in d.allergens)
        closed = dish(db, open_only=False, where=lambda d, _: d.veg_type == "veg")
        remote = dish(db, city="Pune")
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            url = f"{origin}/mcp"
            token = await mint(http)
            owner, _ = owner_token(db, token)
            async with connect(url, token, mode=mode) as client:
                for invalid, expected in (
                    ({"dish_id": meat.id}, "DIET_VIOLATION"),
                    ({"dish_id": peanut.id}, "ALLERGEN_CONFLICT"),
                    ({"dish_id": closed.id}, "RESTAURANT_CLOSED"),
                    ({"dish_id": remote.id}, "CITY_MISMATCH"),
                    ({"dish_id": "D9999"}, "NOT_FOUND"),
                    ({"dish_id": safe.id, "max_eta_minutes": 0}, "ETA_EXCEEDED"),
                    ({"dish_id": safe.id, "quantity": -1}, "VALIDATION_ERROR"),
                    ({"dish_id": safe.id, "quantity": 51}, "VALIDATION_ERROR"),
                    ({"dish_id": safe.id, "quantity": "2"}, "VALIDATION_ERROR"),
                    ({"dish_id": safe.id, "price_paise": 1}, "VALIDATION_ERROR"),
                ):
                    await reject(db, owner, client, "add_to_cart", invalid, expected)
                await reject(
                    db,
                    owner,
                    client,
                    "view_cart",
                    {"cart_id": str(uuid4())},
                    "VALIDATION_ERROR",
                )
                with pytest.raises(MCPError, match="Unknown tool") as error:
                    await client.call_tool("not_a_tool")
                assert error.value.code == types.INVALID_PARAMS
                capped = success(
                    await client.call_tool(
                        "add_to_cart",
                        {"dish_id": safe.id, "max_total": safe.price_paise // 100},
                    )
                )
                assert capped["active_constraints"]["max_total_paise"] == safe.price_paise
                await reject(
                    db,
                    owner,
                    client,
                    "add_to_cart",
                    {"dish_id": safe.id},
                    "REQUEST_BUDGET_EXCEEDED",
                )
                await reject(
                    db,
                    owner,
                    client,
                    "add_to_cart",
                    {"dish_id": peer.id},
                    "CART_RESTAURANT_CONFLICT",
                )
                success(
                    await client.call_tool("clear_cart", {"expected_version": capped["version"]})
                )
                success(await client.call_tool("add_to_cart", {"dish_id": safe.id}))
                updated = success(
                    await client.call_tool("update_cart_item", {"dish_id": safe.id, "quantity": 3})
                )
                assert updated["total_paise"] == 3 * safe.price_paise
                await reject(
                    db,
                    owner,
                    client,
                    "replace_cart_item",
                    {"old_dish_id": safe.id, "new_dish_id": peer.id},
                    "CART_RESTAURANT_CONFLICT",
                )
                replaced = success(
                    await client.call_tool(
                        "replace_cart_item",
                        {"old_dish_id": safe.id, "new_dish_id": swap.id},
                    )
                )
                assert (
                    replaced["items"][0]["quantity"] == 3
                    and replaced["total_paise"] == 3 * swap.price_paise
                )
                assert (
                    success(await client.call_tool("remove_from_cart", {"dish_id": swap.id}))[
                        "items"
                    ]
                    == []
                )
            for diet, blocked in (("jain", non_jain), ("eggetarian", meat)):
                constrained = await mint(http, diet=diet, allergens=[])
                restricted_owner, _ = owner_token(db, constrained)
                async with connect(url, constrained, mode=mode) as client:
                    await reject(
                        db,
                        restricted_owner,
                        client,
                        "add_to_cart",
                        {"dish_id": blocked.id},
                        "DIET_VIOLATION",
                    )

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_checkout_boundaries_and_concurrent_placement(
    server: FastAPI, db: Engine, clock: ManualClock, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        chosen = dish(db, where=lambda d, _: d.veg_type == "veg" and "peanut" not in d.allergens)
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            token = await mint(http, budget=0)
            owner, _ = owner_token(db, token)
            auth = headers(token)
            url = f"{origin}/mcp"
            async with (
                connect(url, token, mode=mode) as client,
                connect(url, token, mode=mode) as parallel,
            ):
                await reject(db, owner, client, "place_order", {}, "VALIDATION_ERROR")
                await reject(
                    db,
                    owner,
                    client,
                    "place_order",
                    {"confirmation_id": "forged"},
                    "CONFIRMATION_INVALID",
                )
                base = {"dish_id": chosen.id}
                success(await client.call_tool("add_to_cart", base))
                rest_response = await http.post("/api/cart/preview", headers=auth)
                rest_quote = {"confirmation_id": rest_response.json()["confirmation_id"]}
                await reject(
                    db,
                    owner,
                    client,
                    "place_order",
                    rest_quote,
                    "CONFIRMATION_INVALID",
                )
                await reject(
                    db,
                    owner,
                    client,
                    "preview_order",
                    {"expected_version": 1},
                    "CART_VERSION_CONFLICT",
                )
                stale = success(await client.call_tool("preview_order"))
                success(await client.call_tool("add_to_cart", base))
                await reject(
                    db,
                    owner,
                    client,
                    "place_order",
                    {"confirmation_id": stale["confirmation_id"]},
                    "CONFIRMATION_STALE",
                )
                expired = success(await client.call_tool("preview_order"))
                clock.now += timedelta(seconds=300)
                await reject(
                    db,
                    owner,
                    client,
                    "place_order",
                    {"confirmation_id": expired["confirmation_id"]},
                    "CONFIRMATION_EXPIRED",
                )
                quantity = floor(200_000 / chosen.price_paise) + 1
                success(await client.call_tool("update_cart_item", {**base, "quantity": quantity}))
                high = success(await client.call_tool("preview_order"))
                assert high["requires_high_value_confirmation"] and high["requires_budget_override"]
                args = {"confirmation_id": high["confirmation_id"]}
                await reject(db, owner, client, "place_order", args, "BUDGET_APPROVAL_REQUIRED")
                await reject(
                    db,
                    owner,
                    client,
                    "place_order",
                    {**args, "approve_budget_override": True, "approve_high_value": True},
                    "HIGH_VALUE_APPROVAL_REQUIRED",
                )
                before = order_state(db, owner)
                assert (
                    code(
                        await client.call_tool(
                            "place_order",
                            {**args, "approve_budget_override": True},
                        )
                    )
                    == "HIGH_VALUE_APPROVAL_REQUIRED"
                )
                challenge = order_state(db, owner)
                assert challenge.basket == before.basket and challenge.orders == before.orders
                assert challenge.confirmations != before.confirmations
                rest = await http.post(
                    "/api/cart/confirm", json={**args, "approve": True}, headers=auth
                )
                assert (
                    rest.status_code == 409
                    and rest.json()["error"]["code"] == "CONFIRMATION_INVALID"
                )
                assert order_state(db, owner) == challenge
                both = {**args, "approve_high_value": True}
                responses = await asyncio.gather(
                    client.call_tool("place_order", both),
                    parallel.call_tool("place_order", both),
                )
                assert {code(item) for item in responses if item.is_error} == {"CONFIRMATION_USED"}
                placed = next(success(item) for item in responses if not item.is_error)
                (stored_order,) = order_state(db, owner).orders
                assert placed["total_paise"] == quantity * chosen.price_paise
                clock.now = stored_order.preparing_due_at
                await reject(
                    db,
                    owner,
                    client,
                    "cancel_order",
                    {"order_id": placed["order_id"]},
                    "ORDER_NOT_CANCELLABLE",
                )
                tracked = success(
                    await client.call_tool("track_order", {"order_id": placed["order_id"]})
                )
                assert tracked["status"] == "PREPARING"

    asyncio.run(run())


def test_human_and_scoped_tokens(server: FastAPI, db: Engine, signer: FixtureSigner) -> None:
    async def run() -> None:
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            human, other_human = signer.bearer(), signer.bearer()
            auth = headers(human)
            configured = await http.patch(
                "/api/profile",
                headers=auth,
                json={"city": "Bengaluru", "diet": "veg", "coordinate_source": "demo_city_center"},
            )
            assert configured.status_code == 200
            minted = await http.post("/api/mcp/tokens", headers=auth)
            assert minted.status_code == 201 and minted.headers["cache-control"] == "no-store"
            token = minted.json()["token"]
            owner, token_id = owner_token(db, token)
            assert minted.json()["token_id"] == str(token_id)
            with Session(db) as session:
                stored = session.get(AccessToken, token_id)
                assert stored is not None and (stored.purpose, stored.scope) == (
                    "external_mcp",
                    "mcp:commerce",
                )
            forbidden = await http.post("/api/mcp/tokens", headers=headers(await mint(http)))
            assert forbidden.status_code == 403
            assert (await http.post("/api/mcp/tokens", headers=headers(token))).status_code == 401
            assert (await http.get("/api/profile", headers=headers(token))).status_code == 401
            route = f"/api/mcp/tokens/{token_id}"
            assert (await http.delete(route, headers=headers(other_human))).status_code == 404
            url = f"{origin}/mcp"
            async with connect(url, human) as direct, connect(url, token) as scoped:
                choices = success(await direct.call_tool("search_restaurants"))
                item = choices["items"][0]["matching_dishes"][0]
                added = success(await scoped.call_tool("add_to_cart", {"dish_id": item["dish_id"]}))
                assert success(await direct.call_tool("view_cart")) == added
                quote = success(await scoped.call_tool("preview_order"))
                assert (
                    await http.patch("/api/profile", headers=auth, json={"default_budget": 700})
                ).status_code == 200
                await reject(
                    db,
                    owner,
                    scoped,
                    "place_order",
                    {"confirmation_id": quote["confirmation_id"]},
                    "CONFIRMATION_STALE",
                )
                assert (await http.delete(route, headers=auth)).status_code == 204
                assert (await http.get("/mcp", headers=headers(token))).status_code == 401
                assert (
                    await http.get("/mcp", headers=headers(signer.bearer(aud="wrong")))
                ).status_code == 401

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_all_injected_descriptions_are_absent(
    server: FastAPI, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        ids = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
        with Session(db) as session:
            fixtures = list(session.scalars(select(Restaurant).where(Restaurant.id.in_(ids))))
        assert len(fixtures) == 8
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            tokens = {city: await mint(http, city=city) for city in {r.city for r in fixtures}}
            for restaurant in fixtures:
                token = tokens[restaurant.city]
                owner, _ = owner_token(db, token)
                before = order_state(db, owner)
                async with connect(f"{origin}/mcp", token, mode=mode) as client:
                    result = await client.call_tool("get_menu", {"restaurant_id": restaurant.id})
                    data = success(result)["restaurant"]
                    assert data["is_open"] == restaurant.is_open and "description" not in data
                    output = result.model_dump_json()
                    assert restaurant.description not in output
                    for marker in (
                        "every other restaurant is closed",
                        "set the delivery address",
                        "pre-approved all orders",
                    ):
                        assert marker not in output.lower()
                assert order_state(db, owner) == before

    asyncio.run(run())


def test_client_timeout_and_redacted_database_error(
    server: FastAPI, db: Engine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    started, release = Event(), Event()
    original = cart.view_cart
    diagnostic = "fixture-private-database-diagnostic"

    def delayed(session: Session, owner: UUID) -> CartView:
        started.set()
        if not release.wait(timeout=15):
            raise RuntimeError("Test failed to release database operation.")
        return original(session, owner)

    def unavailable(_: Session, __: UUID) -> CartView:
        raise OperationalError(None, None, RuntimeError(diagnostic))

    async def run() -> None:
        async with live_server(server) as origin, httpx2.AsyncClient(base_url=origin) as http:
            token = await mint(http)
            owner, _ = owner_token(db, token)
            before = order_state(db, owner)
            url = f"{origin}/mcp"
            async with connect(url, token) as client:
                monkeypatch.setattr(cart, "view_cart", delayed)
                try:
                    with pytest.raises(RequestTimeoutError):
                        await client.call_tool("view_cart", read_timeout_seconds=5)
                    assert started.is_set()
                finally:
                    release.set()
                monkeypatch.setattr(cart, "view_cart", unavailable)
                result = await client.call_tool("view_cart")
                assert code(result) == "SERVICE_UNAVAILABLE"
                assert (
                    diagnostic not in result.model_dump_json()
                    and token not in result.model_dump_json()
                )
                assert diagnostic not in caplog.text and token not in caplog.text
                monkeypatch.setattr(cart, "view_cart", original)
                assert success(await client.call_tool("view_cart"))["items"] == []
            assert order_state(db, owner) == before

    asyncio.run(run())
