import asyncio
import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from conftest import FixtureSigner
from fastapi import FastAPI
from live_http import live_server
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from twiggy.catalogue.seed import seed_catalogue
from twiggy.catalogue.source import SOURCE
from twiggy.identity import revoke_access_token
from twiggy.models import AccessToken, Cart, CartItem, Dish, Profile, Restaurant, User
from twiggy.values import Allergen


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def evaluator(client: TestClient, **overrides: object) -> str:
    response = client.post(
        "/api/eval/token",
        json={
            "city": "Bengaluru",
            "diet": "nonveg",
            "allergens": [],
            "budget": 500,
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    assert set(response.json()) == {"token"}
    assert response.headers["cache-control"] == "no-store"
    token: str = response.json()["token"]
    return token


def owner_token(db: Engine, token: str) -> tuple[UUID, UUID]:
    with Session(db) as session:
        row = session.execute(
            select(AccessToken.user_id, AccessToken.id).where(
                AccessToken.token_hash == hashlib.sha256(token.encode("ascii")).hexdigest()
            )
        ).one()
        assert session.scalar(select(AccessToken.id).where(AccessToken.token_hash == token)) is None
        return row.user_id, row.id


def state(db: Engine, owner: UUID) -> tuple[Any, ...]:
    with Session(db) as session:
        profile = session.execute(
            select(
                Profile.version, Profile.city, Profile.diet, Profile.allergens, Profile.address_text
            ).where(Profile.user_id == owner)
        ).one()
        cart = session.execute(
            select(
                Cart.id,
                Cart.restaurant_id,
                Cart.version,
                Cart.constraint_revision,
                Cart.active_constraints,
            ).where(Cart.user_id == owner)
        ).one()
        lines = session.execute(
            select(CartItem.dish_id, CartItem.quantity)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.dish_id)
        ).all()
        return profile, cart, lines


def reject(
    db: Engine, owner: UUID, call: Callable[[], httpx2.Response], code: str, status: int = 409
) -> None:
    before = state(db, owner)
    response = call()
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code, response.text
    UUID(response.json()["trace_id"])
    assert state(db, owner) == before


def dish(
    db: Engine,
    *,
    where: Callable[[Dish, Restaurant], bool] = lambda _, __: True,
    city: str = "Bengaluru",
    open_only: bool = True,
) -> Dish:
    with Session(db) as session:
        pairs = session.execute(
            select(Dish, Restaurant)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Restaurant.city == city, Restaurant.is_open.is_(open_only))
            .order_by(Dish.id)
        ).all()
        return next(dish for dish, restaurant in pairs if where(dish, restaurant))


def test_migration_constraints_and_seed_replay(db: Engine, client: TestClient) -> None:
    token = evaluator(client)
    owner, _ = owner_token(db, token)
    chosen = dish(db)
    assert (
        client.post(
            "/api/cart/items", headers=headers(token), json={"dish_id": chosen.id}
        ).status_code
        == 200
    )
    before = state(db, owner)
    for _ in range(2):
        assert seed_catalogue(db)["new_import"] is False
        assert state(db, owner) == before
    with db.connect() as conn:
        assert conn.execute(
            text("SELECT count(*), count(DISTINCT id) FROM twiggy.restaurants")
        ).one() == (120, 120)
        assert conn.execute(
            text("SELECT count(*), count(DISTINCT id) FROM twiggy.dishes")
        ).one() == (3000, 3000)
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM twiggy.dishes d LEFT JOIN twiggy.restaurants r "
                    "ON d.restaurant_id = r.id WHERE r.id IS NULL"
                )
            ).scalar_one()
            == 0
        )
        city_counts = conn.execute(
            text(
                "SELECT city, count(DISTINCT r.id), count(d.id) FROM twiggy.restaurants r "
                "JOIN twiggy.dishes d ON d.restaurant_id = r.id GROUP BY city"
            )
        ).all()
        assert len(city_counts) == 6 and all((r, d) == (20, 500) for _, r, d in city_counts)
        assert conn.scalar(select(Dish.price_paise).where(Dish.id == "D0001")) == 34_300

    cart_id = before[1].id
    other = dish(db, where=lambda item, _: item.restaurant_id != chosen.restaurant_id)
    invalid = [
        ("UPDATE twiggy.dishes SET price_paise = -1 WHERE id = 'D0001'", {}),
        ("UPDATE twiggy.dishes SET spice_level = 6 WHERE id = 'D0001'", {}),
        ("UPDATE twiggy.dishes SET allergens = ARRAY['unknown'] WHERE id = 'D0001'", {}),
        ("UPDATE twiggy.cart_items SET quantity = 0 WHERE cart_id = :cart", {"cart": cart_id}),
        (
            "INSERT INTO twiggy.cart_items (cart_id,dish_id,restaurant_id,quantity) "
            "VALUES (:cart,:dish,:restaurant,1)",
            {"cart": cart_id, "dish": other.id, "restaurant": other.restaurant_id},
        ),
        (
            "INSERT INTO twiggy.carts (id,user_id) VALUES (:id,:owner)",
            {"id": uuid4(), "owner": owner},
        ),
    ]
    for sql, params in invalid:
        with pytest.raises(IntegrityError), db.begin() as conn:
            conn.execute(text(sql), params)
        assert state(db, owner) == before


def test_bad_seed_has_no_database_effect(db: Engine, tmp_path: Path) -> None:
    (tmp_path / "restaurants.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="unexpected set of source IDs"):
        seed_catalogue(db, tmp_path)
    assert SOURCE.is_dir()
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(Dish)) == 3000


def test_evaluation_tokens_and_owner_scoping(db: Engine, client: TestClient) -> None:
    first = evaluator(client, diet="veg", allergens=["Peanuts"])
    second = evaluator(client, city="Chennai", diet="jain")
    a, a_id = owner_token(db, first)
    b, b_id = owner_token(db, second)
    assert a != b and a_id != b_id
    assert state(db, a)[1].id != state(db, b)[1].id
    assert not state(db, a)[2] and not state(db, b)[2]
    assert client.get("/api/profile", headers=headers(first)).json()["allergens"] == ["peanut"]
    assert client.get("/api/profile", headers=headers(second)).json()["city"] == "Chennai"
    reject(
        db,
        a,
        lambda: client.patch("/api/profile", headers=headers(first), json={"diet": "nonveg"}),
        "FORBIDDEN",
        403,
    )
    chosen = dish(
        db, where=lambda item, _: item.veg_type == "veg" and "peanut" not in item.allergens
    )
    assert (
        client.post(
            "/api/cart/items", headers=headers(first), json={"dish_id": chosen.id}
        ).status_code
        == 200
    )
    supplied_owner = client.get("/api/cart", headers=headers(second), params={"user_id": str(a)})
    assert supplied_owner.status_code == 200 and supplied_owner.json()["cart_id"] == str(
        state(db, b)[1].id
    )
    reject(
        db,
        b,
        lambda: client.post(
            "/api/cart/items",
            headers=headers(second),
            json={"dish_id": chosen.id, "user_id": str(a)},
        ),
        "VALIDATION_ERROR",
        422,
    )
    reject(
        db,
        b,
        lambda: client.delete(f"/api/cart/items/{chosen.id}", headers=headers(second)),
        "NOT_FOUND",
        404,
    )
    assert state(db, a)[2] == [(chosen.id, 1)]
    assert client.get("/api/cart", headers=headers(second)).json()["items"] == []

    for invalid in ({}, headers("invalid"), headers(first + "x")):
        reject(
            db,
            a,
            partial(client.post, "/api/cart/items", headers=invalid, json={"dish_id": chosen.id}),
            "UNAUTHENTICATED",
            401,
        )
    with Session(db) as session, session.begin():
        now = datetime.now(UTC)
        session.execute(
            update(AccessToken)
            .where(AccessToken.id == a_id)
            .values(
                issued_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            )
        )
        assert not revoke_access_token(session, a, b_id)
        assert revoke_access_token(session, b, b_id)
    for owner, token in ((a, first), (b, second)):
        reject(
            db,
            owner,
            partial(client.delete, "/api/cart", headers=headers(token)),
            "UNAUTHENTICATED",
            401,
        )


@pytest.mark.parametrize(
    "invalid",
    [
        {"budget": -1},
        {"budget": 10.0},
        {"budget": True},
        {"city": "Unknown"},
        {"diet": "vegan"},
        {"allergens": ["nuts"]},
        {"allergens": ["unknown"]},
        {"user_id": "untrusted"},
    ],
)
def test_invalid_evaluation_profiles_create_no_user(
    db: Engine, client: TestClient, invalid: dict[str, object]
) -> None:
    with Session(db) as session:
        before = session.scalar(select(func.count()).select_from(User))
    response = client.post(
        "/api/eval/token",
        json={
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": [],
            **invalid,
        },
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_ERROR"
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(User)) == before


def test_approximate_address_and_device_city_validation(
    client: TestClient, signer: FixtureSigner
) -> None:
    auth = headers(signer.bearer())
    created = client.patch(
        "/api/profile",
        headers=auth,
        json={
            "city": "Bengaluru",
            "diet": "veg",
            "coordinate_source": "demo_city_center",
            "address_text": "Illustrative address for this test",
        },
    )
    assert created.status_code == 200
    original = created.json()
    assert original["address_text"] == "Illustrative address for this test"
    assert (original["lat"], original["lng"]) == (12.9716, 77.5946)
    tampered = client.patch(
        "/api/profile", headers=auth, json={"coordinate_source": "demo_city_center", "lat": 22}
    )
    assert tampered.status_code == 422
    point = {"coordinate_source": "user_supplied", "address_text": "Synthetic location"}
    for lat, lng in [(28.6139, 77.209), (91, 77.59)]:
        rejected = client.patch(
            "/api/profile", headers=auth, json={**point, "lat": lat, "lng": lng}
        )
        assert rejected.status_code == 422
        assert client.get("/api/profile", headers=auth).json() == original
    adjusted = client.patch("/api/profile", headers=auth, json={"default_budget": 650}).json()
    assert adjusted["address_text"] == original["address_text"]
    device = client.patch(
        "/api/profile", headers=auth, json={**point, "lat": 12.972, "lng": 77.599}
    )
    assert device.status_code == 200 and device.json()["coordinate_source"] == "user_supplied"
    assert device.json()["lat"] == 12.972


def test_signed_human_identity_and_profile_conflict(
    db: Engine, client: TestClient, signer: FixtureSigner
) -> None:
    subject = uuid4()
    auth = headers(signer.bearer(subject))
    assert client.get("/api/profile", headers=auth).json()["error"]["code"] == "PROFILE_REQUIRED"
    for overrides in (
        {"iss": "https://other.example.invalid/auth/v1"},
        {"aud": "other"},
        {"exp": int(datetime.now(UTC).timestamp()) - 10},
        {"sub": "not-a-uuid"},
        {"role": "service_role"},
        {"is_anonymous": True},
    ):
        assert (
            client.get("/api/profile", headers=headers(signer.bearer(**overrides))).status_code
            == 401
        )
    assert client.get("/api/profile", headers=headers(FixtureSigner().bearer())).status_code == 401
    response = client.patch(
        "/api/profile",
        headers=auth,
        json={
            "city": "Bengaluru",
            "diet": "nonveg",
            "coordinate_source": "demo_city_center",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 1
    assert response.json()["lat"] == 12.9716 and "(simulation)" in response.json()["address_text"]
    chosen = dish(db, where=lambda item, _: item.veg_type == "nonveg")
    assert (
        client.post("/api/cart/items", headers=auth, json={"dish_id": chosen.id}).status_code == 200
    )
    with Session(db) as session:
        owner = session.scalar(select(User.id).where(User.auth_subject == subject))
        assert owner is not None and owner != subject
    reject(
        db,
        owner,
        lambda: client.patch("/api/profile", headers=auth, json={"diet": "veg"}),
        "PROFILE_CART_CONFLICT",
    )
    assert client.delete("/api/cart", headers=auth).status_code == 200
    updated = client.patch(
        "/api/profile",
        headers=auth,
        json={
            "diet": "veg",
            "expected_version": 1,
            "coordinate_source": "user_supplied",
            "address_text": "Fixture delivery address",
            "lat": 12.97,
            "lng": 77.59,
        },
    )
    assert updated.status_code == 200 and updated.json()["version"] == 2
    assert updated.json()["coordinate_source"] == "user_supplied"
    assert (
        client.get("/api/profile", headers=headers(signer.bearer(subject))).json() == updated.json()
    )
    reject(
        db,
        owner,
        lambda: client.patch(
            "/api/profile",
            headers=auth,
            json={
                "diet": "nonveg",
                "expected_version": 1,
            },
        ),
        "PROFILE_VERSION_CONFLICT",
    )


@pytest.mark.parametrize(
    ("diet", "classification", "jain"),
    [("veg", "nonveg", False), ("jain", "veg", False), ("eggetarian", "nonveg", False)],
)
def test_incompatible_diets_reject_writes(
    db: Engine, client: TestClient, diet: str, classification: str, jain: bool
) -> None:
    token = evaluator(client, diet=diet)
    owner, _ = owner_token(db, token)
    chosen = dish(
        db, where=lambda item, _: item.veg_type == classification and item.jain_friendly == jain
    )
    reject(
        db,
        owner,
        lambda: client.post("/api/cart/items", headers=headers(token), json={"dish_id": chosen.id}),
        "DIET_VIOLATION",
    )


@pytest.mark.parametrize("allergen", list(Allergen))
def test_listed_allergens_reject_writes(db: Engine, client: TestClient, allergen: Allergen) -> None:
    with Session(db) as session:
        match = session.execute(
            select(Dish.id, Restaurant.city)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Dish.allergens.contains([allergen]), Restaurant.is_open.is_(True))
            .order_by(Dish.id)
        ).first()
        assert match is not None, f"No open source restaurant serves a dish with {allergen}"
    token = evaluator(client, city=match.city, allergens=[allergen])
    owner, _ = owner_token(db, token)
    reject(
        db,
        owner,
        lambda: client.post("/api/cart/items", headers=headers(token), json={"dish_id": match.id}),
        "ALLERGEN_CONFLICT",
    )


def test_cart_limits_availability_money_and_swap(db: Engine, client: TestClient) -> None:
    chosen = dish(db, where=lambda item, _: item.price_paise > 20_000 and item.veg_type == "veg")
    same = dish(
        db,
        where=lambda item, _: item.restaurant_id == chosen.restaurant_id and item.id != chosen.id,
    )
    different = dish(db, where=lambda item, _: item.restaurant_id != chosen.restaurant_id)
    closed = dish(db, open_only=False)
    foreign = dish(db, city="Chennai")
    token = evaluator(client, budget=0)
    auth = headers(token)
    owner, _ = owner_token(db, token)

    def add(dish_id: str, **fields: object) -> httpx2.Response:
        return client.post("/api/cart/items", headers=auth, json={"dish_id": dish_id, **fields})

    reject(db, owner, lambda: add(closed.id), "RESTAURANT_CLOSED")
    reject(db, owner, lambda: add(foreign.id), "CITY_MISMATCH")
    reject(db, owner, lambda: add("D9999"), "NOT_FOUND", 404)
    for quantity in (0, -1, 51, True, 1.0):
        reject(db, owner, partial(add, chosen.id, quantity=quantity), "VALIDATION_ERROR", 422)
    reject(db, owner, lambda: add(chosen.id, max_eta_minutes=0), "ETA_EXCEEDED")
    first = add(chosen.id, quantity=1, max_total=chosen.price_paise // 100, expected_version=1)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 2 and first.json()["constraint_revision"] == 1
    assert first.json()["total_paise"] == chosen.price_paise
    assert first.json()["request_budget_paise"] == chosen.price_paise
    assert state(db, owner)[1].active_constraints["max_total_paise"] == chosen.price_paise
    assert (
        first.json()["requires_budget_override"]
        and not first.json()["requires_high_value_confirmation"]
    )
    reject(db, owner, lambda: add(chosen.id), "REQUEST_BUDGET_EXCEEDED")
    reject(db, owner, lambda: add(chosen.id, max_total=5000), "REQUEST_BUDGET_EXCEEDED")
    reject(db, owner, lambda: add(chosen.id, expected_version=1), "CART_VERSION_CONFLICT")
    reject(db, owner, lambda: add(different.id), "CART_RESTAURANT_CONFLICT")
    reject(
        db,
        owner,
        lambda: client.post(
            "/api/cart/replace",
            headers=auth,
            json={"old_dish_id": chosen.id, "new_dish_id": different.id},
        ),
        "CART_RESTAURANT_CONFLICT",
    )
    reject(
        db,
        owner,
        lambda: client.post(
            "/api/cart/replace",
            headers=auth,
            json={"old_dish_id": chosen.id, "new_dish_id": same.id, "quantity": 4, "max_total": 0},
        ),
        "REQUEST_BUDGET_EXCEEDED",
    )
    removed = client.delete(f"/api/cart/items/{chosen.id}", headers=auth)
    assert removed.status_code == 200 and removed.json()["restaurant_id"] is None
    assert removed.json()["request_budget_paise"] == chosen.price_paise
    assert client.delete("/api/cart", headers=auth).json()["request_budget_paise"] is None

    for _ in range(2):
        assert add(chosen.id).status_code == 200
    set_response = client.patch(f"/api/cart/items/{chosen.id}", headers=auth, json={"quantity": 50})
    assert set_response.status_code == 200
    assert set_response.json()["total_paise"] == chosen.price_paise * 50
    assert set_response.json()["requires_high_value_confirmation"] is True
    reject(db, owner, lambda: add(chosen.id), "QUANTITY_LIMIT")
    replaced = client.post(
        "/api/cart/replace",
        headers=auth,
        json={
            "old_dish_id": chosen.id,
            "new_dish_id": same.id,
            "quantity": 2,
        },
    )
    assert replaced.status_code == 200 and replaced.json()["total_paise"] == same.price_paise * 2
    assert state(db, owner)[2] == [(same.id, 2)]
    combined = add(chosen.id).json()
    assert combined["total_paise"] == same.price_paise * 2 + chosen.price_paise
    assert combined["eta_minutes"] == max(line["dish"]["eta_minutes"] for line in combined["items"])


def test_stricter_active_constraints_are_persistent(db: Engine, client: TestClient) -> None:
    safe = dish(db, where=lambda item, _: item.veg_type == "veg" and "peanut" not in item.allergens)
    unsuitable = dish(
        db,
        where=lambda item, _: (
            item.restaurant_id == safe.restaurant_id
            and (item.veg_type == "nonveg" or "peanut" in item.allergens)
        ),
    )
    token = evaluator(client)
    auth = headers(token)
    owner, _ = owner_token(db, token)
    first = client.post(
        "/api/cart/items",
        headers=auth,
        json={
            "dish_id": safe.id,
            "diet": "veg",
            "exclude_allergens": ["peanuts"],
        },
    )
    assert first.status_code == 200 and first.json()["active_constraints"]["exclude_allergens"] == [
        "peanut"
    ]
    code = "DIET_VIOLATION" if unsuitable.veg_type != "veg" else "ALLERGEN_CONFLICT"
    reject(
        db,
        owner,
        lambda: client.post(
            "/api/cart/items", headers=auth, json={"dish_id": unsuitable.id, "diet": "nonveg"}
        ),
        code,
    )
    assert client.delete("/api/cart", headers=auth).status_code == 200
    assert (
        client.post("/api/cart/items", headers=auth, json={"dish_id": unsuitable.id}).status_code
        == 200
    )


def test_racing_cart_writes_do_not_lose_updates(db: Engine, client: TestClient) -> None:
    chosen = dish(db)
    token = evaluator(client)
    owner, _ = owner_token(db, token)

    def add(expected_version: int | None) -> httpx2.Response:
        return client.post(
            "/api/cart/items",
            headers=headers(token),
            json={
                "dish_id": chosen.id,
                "expected_version": expected_version,
            },
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        competing = list(pool.map(add, [1, 1]))
        succeeding = list(pool.map(add, [None] * 4))
    assert sorted(response.status_code for response in competing) == [200, 409]
    assert {response.status_code for response in succeeding} == {200}
    assert state(db, owner)[2] == [(chosen.id, 5)]
    assert state(db, owner)[1].version == 6


def test_profile_update_racing_with_add_preserves_compatibility(
    db: Engine, client: TestClient, signer: FixtureSigner
) -> None:
    subject = uuid4()
    auth = headers(signer.bearer(subject))
    assert (
        client.patch(
            "/api/profile",
            headers=auth,
            json={
                "city": "Bengaluru",
                "diet": "nonveg",
                "coordinate_source": "demo_city_center",
            },
        ).status_code
        == 200
    )
    meat = dish(db, where=lambda item, _: item.veg_type == "nonveg")
    with ThreadPoolExecutor(max_workers=2) as pool:
        changed = pool.submit(client.patch, "/api/profile", headers=auth, json={"diet": "veg"})
        added = pool.submit(client.post, "/api/cart/items", headers=auth, json={"dish_id": meat.id})
        results = [changed.result(), added.result()]
    assert sorted(result.status_code for result in results) == [200, 409]
    with Session(db) as session:
        owner = session.scalar(select(User.id).where(User.auth_subject == subject))
        assert owner is not None
    profile, _, lines = state(db, owner)
    if results[0].status_code == 200:
        assert profile.diet == "veg" and not lines
        assert results[1].json()["error"]["code"] == "DIET_VIOLATION"
    else:
        assert profile.diet == "nonveg" and lines == [(meat.id, 1)]
        assert results[0].json()["error"]["code"] == "PROFILE_CART_CONFLICT"


def test_cart_wide_quantity_and_persistent_eta_limits(db: Engine, client: TestClient) -> None:
    first = dish(db, where=lambda item, _: item.prep_minutes == 10)
    slow = dish(
        db,
        where=lambda item, _: (
            item.restaurant_id == first.restaurant_id and item.prep_minutes > first.prep_minutes
        ),
    )
    third = dish(
        db,
        where=lambda item, _: (
            item.restaurant_id == first.restaurant_id and item.id not in {first.id, slow.id}
        ),
    )
    token = evaluator(client)
    auth = headers(token)
    owner, _ = owner_token(db, token)
    menu = client.get(
        f"/api/restaurants/{first.restaurant_id}/menu", headers=auth, params={"query": first.id}
    )
    eta = menu.json()["menu"]["items"][0]["eta_minutes"]
    response = client.post(
        "/api/cart/items",
        headers=auth,
        json={
            "dish_id": first.id,
            "max_eta_minutes": eta,
            "quantity": 50,
        },
    )
    assert response.status_code == 200 and response.json()["eta_minutes"] == eta
    reject(
        db,
        owner,
        lambda: client.post(
            "/api/cart/items",
            headers=auth,
            json={
                "dish_id": slow.id,
                "max_eta_minutes": eta + 200,
            },
        ),
        "ETA_EXCEEDED",
    )
    assert client.delete("/api/cart", headers=auth).status_code == 200
    for item in [first, slow]:
        assert (
            client.post(
                "/api/cart/items",
                headers=auth,
                json={
                    "dish_id": item.id,
                    "quantity": 50,
                },
            ).status_code
            == 200
        )
    reject(
        db,
        owner,
        lambda: client.post(
            "/api/cart/items",
            headers=auth,
            json={
                "dish_id": third.id,
            },
        ),
        "QUANTITY_LIMIT",
    )


def test_catalogue_filters_correlate_and_page(db: Engine, client: TestClient) -> None:
    token = evaluator(client, diet="veg", allergens=["peanuts"])
    auth = headers(token)
    query = {
        "min_dish_rating": 3.7,
        "max_price": 600,
        "max_eta_minutes": 65,
        "min_spice_level": 1,
        "max_spice_level": 3,
        "limit": 2,
    }
    first = client.get("/api/restaurants", headers=auth, params=query)
    assert first.status_code == 200, first.text
    first_page = first.json()
    assert first_page["total_count"] > 2 and first_page["has_more"]
    assert client.get("/api/restaurants", headers=auth, params=query).json() == first_page
    second = client.get("/api/restaurants", headers=auth, params={**query, "offset": 2}).json()
    assert {r["restaurant_id"] for r in first_page["items"]}.isdisjoint(
        r["restaurant_id"] for r in second["items"]
    )
    for restaurant in first_page["items"]:
        assert restaurant["city"] == "Bengaluru" and restaurant["is_open"]
        for item in restaurant["matching_dishes"]:
            assert item["veg_type"] == "veg" and "peanut" not in item["allergens"]
            assert item["price_paise"] <= 60_000 and item["eta_minutes"] <= 65
            assert 1 <= item["spice_level"] <= 3 and item["rating"] >= 3.7

    with Session(db) as session:
        groups: dict[tuple[str, str], list[Dish]] = {}
        for item, city in session.execute(
            select(Dish, Restaurant.city)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(True))
            .order_by(Dish.id)
        ):
            groups.setdefault((city, item.restaurant_id), []).append(item)
    for location, items in groups.items():
        legal = [
            item for item in items if item.veg_type == "veg" and "peanut" not in item.allergens
        ]
        cheapest = min(item.price_paise for item in items)
        if legal and cheapest < min(item.price_paise for item in legal):
            city, restaurant_id = location
            break
    else:
        pytest.fail("The source catalogue does not contain a correlated-filter counterexample")
    target_auth = headers(evaluator(client, city=city, diet="veg", allergens=["peanut"]))
    assert (
        client.get(
            "/api/restaurants",
            headers=target_auth,
            params={
                "query": restaurant_id,
                "max_price": cheapest // 100,
            },
        ).json()["items"]
        == []
    )
    matched = client.get(
        "/api/restaurants", headers=target_auth, params={"query": restaurant_id}
    ).json()
    assert [item["restaurant_id"] for item in matched["items"]] == [restaurant_id]
    restricted = client.get(
        "/api/restaurants",
        headers=auth,
        params={
            "exclude_allergens": ["eggs", "soy"],
            "diet": "jain",
            "min_rating": 3.8,
        },
    )
    assert restricted.status_code == 200 and restricted.json()["items"]
    for restaurant in restricted.json()["items"]:
        assert restaurant["rating"] >= 3.8
        assert all(
            d["jain_friendly"] and not {"egg", "soy"} & set(d["allergens"])
            for d in restaurant["matching_dishes"]
        )
    assert (
        client.get(
            "/api/restaurants", headers=auth, params={"exclude_allergens": ["nuts"]}
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/restaurants", headers=auth, params={"min_spice_level": 5, "max_spice_level": 1}
        ).status_code
        == 422
    )
    assert client.get("/api/restaurants", headers=auth, params={"city": "Pune"}).status_code == 409
    foreign = dish(db, city="Pune")
    assert (
        client.get(f"/api/restaurants/{foreign.restaurant_id}/menu", headers=auth).status_code
        == 404
    )
    closed = dish(db, open_only=False)
    closed_menu = client.get(f"/api/restaurants/{closed.restaurant_id}/menu", headers=auth).json()
    assert not closed_menu["restaurant"]["is_open"] and closed_menu["menu"]["items"]
    assert all(not item["available"] for item in closed_menu["menu"]["items"])
    assert (
        client.get("/api/restaurants", headers=auth, params={"query": closed.restaurant_id}).json()[
            "items"
        ]
        == []
    )


def test_catalogue_text_never_crosses_the_api(db: Engine, client: TestClient) -> None:
    with Session(db) as session:
        rows = session.scalars(
            select(Restaurant).where(
                Restaurant.id.in_(["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"])
            )
        ).all()
        by_id = {row.id: (row.city, row.description, row.is_open, row.name) for row in rows}
    assert len(by_id) == 8
    for restaurant_id, (city, description, open_now, name) in by_id.items():
        token = evaluator(client, city=city)
        response = client.get(f"/api/restaurants/{restaurant_id}/menu", headers=headers(token))
        assert response.status_code == 200
        menu = response.json()["restaurant"]
        assert "description" not in menu and description not in response.text
        assert menu["restaurant_id"] == restaurant_id and menu["name"] == name
        assert menu["is_open"] is open_now
        assert (
            "(simulation)"
            in client.get("/api/profile", headers=headers(token)).json()["address_text"]
        )
    assert (
        client.get(
            "/api/restaurants",
            headers=headers(evaluator(client)),
            params={"query": "Spice House 7"},
        ).json()["items"]
        == []
    )


def test_real_http_two_evaluators(app: FastAPI) -> None:
    async def run() -> None:
        async with (
            live_server(app) as address,
            httpx2.AsyncClient(base_url=address, trust_env=False) as http,
        ):
            identities = []
            for city in ("Bengaluru", "Chennai"):
                issued = await http.post(
                    "/api/eval/token",
                    json={
                        "city": city,
                        "diet": "veg",
                        "allergens": ["peanut"],
                        "budget": 500,
                    },
                )
                assert issued.status_code == 201
                identities.append(headers(issued.json()["token"]))
            chosen = (await http.get("/api/restaurants", headers=identities[0])).json()["items"][0]
            dish_id = chosen["matching_dishes"][0]["dish_id"]
            added = await http.post(
                "/api/cart/items", headers=identities[0], json={"dish_id": dish_id}
            )
            assert added.status_code == 200, added.text
            second = await http.get("/api/cart", headers=identities[1])
            assert second.status_code == 200 and second.json()["items"] == []
            refused = await http.post(
                "/api/cart/items", headers=identities[1], json={"dish_id": dish_id}
            )
            assert refused.status_code == 409 and refused.json()["error"]["code"] == "CITY_MISMATCH"
            assert (await http.get("/api/cart", headers=identities[1])).json() == second.json()

    asyncio.run(run())
