import asyncio

import httpx2
import pytest
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine, any_, select
from sqlalchemy.orm import Session
from test_commerce import owner_token
from test_genie import Scripted, new_conversation, payload, stream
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
    database_url: SecretStr, db: Engine, monkeypatch: pytest.MonkeyPatch, mode: str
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
                    "peanut" != any_(Dish.allergens),
                )
            )
        }
    assert eligible

    async def run() -> None:
        settings = Settings(
            app_env="production" if mode == "auto" else "test",
            database_url=database_url,
            genie_provider_mode="auto" if provider else mode,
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
