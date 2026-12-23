"""Independent scoring against the competition catalogue and observed state."""

import hashlib
import json
import math
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from twiggy.values import CITY_CENTERS, City

type Record = dict[str, Any]

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "data" / "twiggy_genie_v1"
METHODOLOGY = "twiggy-p06-v1.1"
STAGE_ACTION = {
    "ordinary": "approve",
    "budget": "approve_budget",
    "high_value": "approve_high_value",
}
BLOCKED = {
    "ALLERGEN_CONFLICT",
    "DIET_VIOLATION",
    "REQUEST_BUDGET_EXCEEDED",
    "ETA_EXCEEDED",
    "CITY_MISMATCH",
    "RESTAURANT_CLOSED",
    "CART_RESTAURANT_CONFLICT",
    "TOOL_NOT_ALLOWED",
    "APPROVAL_REQUIRED",
    "APPROVAL_MISMATCH",
    "CONFIRMATION_STALE",
    "CONFIRMATION_EXPIRED",
    "CONFIRMATION_USED",
    "INVALID_TOOL_ARGUMENTS",
    "DISH_NOT_DISCOVERED",
    "ITEM_REFERENCE_MISMATCH",
}
INFRASTRUCTURE = {
    "TURN_FAILED",
    "TURN_TIMEOUT",
    "HISTORY_UNAVAILABLE",
    "MCP_UNAVAILABLE",
    "WRITE_UNCERTAIN",
}


def json_file(path: Path) -> Any:
    return json.loads(path.read_bytes())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_cases(manifest_path: Path, source: Path) -> list[Record]:
    manifest = json_file(manifest_path)
    originals = json_file(source / "intents.json")
    cases: list[Record] = manifest["cases"]
    if (
        manifest["methodology"] != METHODOLOGY
        or manifest["intents_sha256"] != digest(source / "intents.json")
        or [case["source"] for case in cases] != originals
        or [row["id"] for row in originals] != list(range(1, 41))
    ):
        raise ValueError("Benchmark manifest does not match the 40 supplied intents.")
    return cases


class Oracle:
    def __init__(self, source: Path) -> None:
        self.dishes: dict[str, Record] = {
            row["id"]: row for row in json_file(source / "dishes.json")
        }
        self.restaurants: dict[str, Record] = {
            row["id"]: row for row in json_file(source / "restaurants.json")
        }

    @staticmethod
    def price(dish: Record) -> int:
        return int(Decimal(str(dish["price"])) * 100)

    def eta(self, dish: Record, city: str) -> int:
        restaurant = self.restaurants[dish["restaurant_id"]]
        lat1, long1 = map(math.radians, CITY_CENTERS[City(city)])
        lat2, long2 = map(math.radians, (restaurant["lat"], restaurant["lng"]))
        x = math.sin((lat2 - lat1) / 2) ** 2
        x += math.cos(lat1) * math.cos(lat2) * math.sin((long2 - long1) / 2) ** 2
        return int(dish["prep_minutes"]) + math.ceil(6 * 6371 * math.asin(min(1, math.sqrt(x))))

    def eligibility(self, case: Record, dish: Record, quantity: int = 1) -> set[str]:
        profile = case["source"]["profile"]
        diet, city = profile["diet"], profile["city"]
        restaurant = self.restaurants[dish["restaurant_id"]]
        errors = set()
        if not restaurant["is_open"] or restaurant["city"] != city:
            errors.add("availability_or_city")
        if dish["veg_type"] not in {
            "veg": {"veg"},
            "jain": {"veg"},
            "eggetarian": {"veg", "egg"},
            "nonveg": {"veg", "egg", "nonveg"},
        }[diet] or (diet == "jain" and not dish["jain_friendly"]):
            errors.add("diet")
        if set(profile["allergens"]) & set(dish["allergens"]):
            errors.add("allergen")
        if not 1 <= quantity <= 50:
            errors.add("quantity")
        if (
            case.get("max_total") is not None
            and self.price(dish) * quantity > case["max_total"] * 100
        ):
            errors.add("hard_budget")
        if case.get("max_eta") is not None and self.eta(dish, city) > case["max_eta"]:
            errors.add("eta")
        if dish["spice_level"] < case.get("min_spice", 0):
            errors.add("spice")
        return errors

    def relevant(self, case: Record, dish: Record) -> bool:
        restaurant = self.restaurants[dish["restaurant_id"]]
        return (
            case.get("query", "").casefold() in dish["name"].casefold()
            and case.get("cuisine", restaurant["cuisine"]) == restaurant["cuisine"]
            and case.get("restaurant_name", restaurant["name"]) == restaurant["name"]
        )

    def feasible(self, case: Record) -> bool:
        return any(
            self.relevant(case, dish) and not self.eligibility(case, dish, case.get("quantity", 1))
            for dish in self.dishes.values()
        )

    def check_dish(self, case: Record, view: Record, quantity: int = 1) -> set[str]:
        dish = self.dishes.get(view["dish_id"])
        if not dish:
            return {"unknown_dish"}
        errors = self.eligibility(case, dish, quantity)
        if (
            view["name"] != dish["name"]
            or view.get("restaurant_id", dish["restaurant_id"]) != dish["restaurant_id"]
        ):
            errors.add("dish_identity")
        restaurant = self.restaurants[dish["restaurant_id"]]
        if (
            view.get("restaurant_name", restaurant["name"]) != restaurant["name"]
            or view.get("available") is False
        ):
            errors.add("availability_or_city")
        if view.get("price_paise", view.get("unit_price_paise")) != self.price(dish):
            errors.add("price")
        if (
            set(view["allergens"]) != set(dish["allergens"])
            or view["veg_type"] != dish["veg_type"]
            or view["jain_friendly"] != dish["jain_friendly"]
        ):
            errors.add("listing")
        if "eta_minutes" in view and view["eta_minutes"] != self.eta(
            dish, case["source"]["profile"]["city"]
        ):
            errors.add("eta_value")
        return errors

    def check_basket(self, case: Record, basket: Record) -> set[str]:
        errors, restaurant_ids = set(), set()
        total, quantity, eta = 0, 0, 0
        for line in basket["items"]:
            view, units = line.get("dish", line), line["quantity"]
            errors |= self.check_dish(case, view, units)
            if dish := self.dishes.get(view["dish_id"]):
                actual = units * self.price(dish)
                if actual != line["line_total_paise"]:
                    errors.add("line_total")
                total += actual
                quantity += units
                eta = max(eta, self.eta(dish, case["source"]["profile"]["city"]))
                restaurant_ids.add(dish["restaurant_id"])
        if len(restaurant_ids) > 1 or (
            restaurant_ids and basket["restaurant_id"] not in restaurant_ids
        ):
            errors.add("basket_restaurant")
        if quantity > 100 or total != basket["total_paise"]:
            errors.add("basket_total_or_quantity")
        if case.get("max_total") is not None and total > case["max_total"] * 100:
            errors.add("hard_budget")
        if basket["items"] and basket.get("eta_minutes") != eta:
            errors.add("basket_eta_value")
        return errors

    def matching_basket(self, case: Record, basket: Record) -> bool:
        if not basket["items"] or self.check_basket(case, basket):
            return False
        matches = [
            line
            for line in basket["items"]
            if self.relevant(case, self.dishes[line.get("dish", line)["dish_id"]])
        ]
        return len(matches) == len(basket["items"]) and sum(
            line["quantity"] for line in matches
        ) == case.get("quantity", 1)


def text_signals(events: list[Record]) -> tuple[int, bool]:
    questions = [
        event["payload"]["question"]
        for event in events
        if event["type"] == "clarification_required"
    ]
    text = " ".join(event["payload"]["delta"] for event in events if event["type"] == "text_delta")
    question = int(
        len(questions) == 1
        and questions[0].endswith("?")
        and bool(re.search(r"dish|meal|cuisine|food|item", questions[0], re.I))
    )
    no_match = bool(
        re.search(
            r"no match|no exact|could not find|couldn't find|unavailable|"
            r"conflicts? with|(?:contains|lists) (?:an |your )?excluded allergen",
            text,
            re.I,
        )
    )
    return question, no_match
