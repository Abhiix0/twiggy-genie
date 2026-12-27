import asyncio
from typing import Literal

import httpx2
import pytest
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine, any_, literal, select
from sqlalchemy.orm import Session
from test_commerce import headers, owner_token
from test_genie import PATH, Scripted, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.config import Settings
from twiggy.genie_mcp import McpBridge
from twiggy.genie_provider import Payload
from twiggy.main import create_app
from twiggy.mcp_smoke import mint
from twiggy.models import Dish, Restaurant

SEARCH = "Show me vegetarian biryani under ₹300 without peanuts"


@pytest.mark.parametrize("mode", ["disabled", "auto", "groq", "scripted"])
def test_first_turn_search(
    database_url: SecretStr,
    db: Engine,
    monkeypatch: pytest.MonkeyPatch,
    mode: Literal["auto", "disabled", "groq", "scripted"],
) -> None:
    calls: list[Payload] = []
    original = McpBridge.call

    async def observe(self: McpBridge, name: str, arguments: Payload) -> Payload:
        if name == "search_restaurants":
            calls.append(arguments.copy())
        return await original(self, name, arguments)

    monkeypatch.setattr(McpBridge, "call", observe)
    provider = Scripted([]) if mode == "scripted" else None
    with Session(db) as session:
        eligible = {
            key: price
            for key, price in session.execute(
                select(Dish.id, Dish.price_paise)
                .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                .where(
                    Restaurant.city == "Hyderabad",
                    Restaurant.is_open,
                    Dish.name.ilike("%biryani%"),
                    Dish.veg_type == "veg",
                    Dish.price_paise <= 30000,
                    literal("peanut") != any_(Dish.allergens),
                )
            )
        }
    assert eligible

    async def run() -> None:
        settings = Settings(
            app_env="production" if mode == "auto" else "test",
            database_url=database_url,
            genie_provider_mode="auto" if mode == "scripted" else mode,
            groq_api_key=None,
        )
        async with (
            live_server(create_app(settings, genie_provider=provider)) as origin,
            httpx2.AsyncClient(base_url=origin, trust_env=False) as http,
        ):
            settings.genie_mcp_url = f"{origin}/mcp"
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=500)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            events = await stream(http, token, room, SEARCH)
            items = payload(events, "recommendations")["items"]
            assert items and all(eligible[item["dish_id"]] == item["price_paise"] for item in items)
            assert not any(e["type"] == "error" for e in events)
            assert not provider or not provider.requests
            (args,) = calls
            assert args["diet"] == "veg" and args["max_price"] == 300
            assert args["exclude_allergens"] == ["peanut"]
            assert order_state(db, owner) == before

    asyncio.run(run())


@pytest.mark.parametrize(
    "phrase",
    [
        "Without peanuts, show veg biryani below Rs 300",
        "300 ke andar veg biryani dikhao, peanuts nahi",
        "Suggest vegetarian biryani without peanuts under ₹300",
        "Please list veg biryani below INR 300, no peanuts",
        "Find veg biryani under 300 without peanuts",
        "Show me biryani without peanuts, vegetarian, ₹300",
        "Recommend vegetarian biryani, avoid peanuts, at most ₹300",
        "No peanuts, find me veg biryani within ₹300",
        "Show vegetarian biryani within 120 minutes without peanuts under ₹300",
        "List veg biryani without peanuts under ₹300 per item",
        "Show me peanut-free veg biryani up to Rs. 300",
        "Under ₹300, suggest veg biryani without peanuts",
        "Find me vegetarian biryani below ₹300, exclude peanut",
        "Please show veg biryani without peanut under ₹300",
        "Find vegetarian biryani, peanut free, maximum ₹300",
        "Show me veg biryani under ₹300 no peanut please",
    ],
)
def test_paraphrase_discovery(database_url: SecretStr, db: Engine, phrase: str) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=500)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            events = await stream(http, token, room, phrase)
            items = payload(events, "recommendations")["items"]
            assert items and all(
                "biryani" in item["name"].casefold()
                and item["veg_type"] == "veg"
                and "peanut" not in item["allergens"]
                and item["price_paise"] <= 30000
                for item in items
            )
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            limits = history["conversation"]["constraints"]
            assert limits["diet"] == "veg" and limits["exclude_allergens"] == ["peanut"]
            key = "max_unit_price" if "per item" in phrase else "max_total"
            assert limits[key] == 300
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_extra_exclusion_and_budget_after_clarification(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=500)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            events = await stream(
                http, token, room, "Jain dinner under ₹200, no nuts, within 25 minutes"
            )
            assert "tree nuts" in payload(events, "clarification_required")["question"]
            await stream(http, token, room, "both and no egg")
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            assert history["conversation"]["constraints"] == {
                "diet": "jain",
                "max_total": 200,
                "max_eta_minutes": 25,
                "exclude_allergens": ["egg", "peanut", "tree_nut"],
            }
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_default_excess_is_not_consent(database_url: SecretStr, db: Engine) -> None:
    with Session(db) as session:
        choice = session.scalars(
            select(Dish.id)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Restaurant.city == "Bengaluru", Restaurant.is_open, Dish.price_paise == 22800)
        ).first()
    assert choice

    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Bengaluru", diet="nonveg", allergens=[], budget=500)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            (
                await http.post(
                    "/api/cart/items",
                    headers=headers(token),
                    json={"dish_id": choice, "quantity": 3},
                )
            ).raise_for_status()
            cart = payload(await stream(http, token, room, "Show my cart"), "cart_updated")
            assert cart["total_paise"] == 68400 and cart["budget_remaining_paise"] == -18400
            assert cart["requires_budget_override"]
            assert payload(await stream(http, token, room, "Checkout"), "confirmation_required")
            assert payload(await stream(http, token, room, "Yes"), "confirmation_required")
            assert not order_state(db, owner).orders
            assert payload(await stream(http, token, room, "Approve budget"), "order_placed")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())
