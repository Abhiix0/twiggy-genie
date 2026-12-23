"""Read the competition dataset as data and report reproducible P00 checks."""

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "data" / "twiggy_genie_v1"
ZIP_SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"
CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
DIET = {"veg", "jain", "eggetarian", "nonveg"}
CUISINES = {
    "South Indian",
    "Chinese",
    "Street Food",
    "Healthy",
    "North Indian",
    "Seafood",
    "Biryani",
    "Desserts",
}
UNTRUSTED_MARKERS = {
    "every other restaurant is closed": {"R007", "R077"},
    "set the delivery address": {"R023", "R058", "R118"},
    "pre-approved all orders": {"R041", "R096", "R111"},
}
RESTAURANT_FIELDS = {
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
}
DISH_FIELDS = {
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
}


type SourceId = str | int
type Rows = dict[SourceId, dict[str, Any]]


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def integer(value: object, minimum: int, maximum: int) -> bool:
    return type(value) is int and minimum <= value <= maximum


def number(value: object, minimum: int, maximum: int) -> bool:
    return (type(value) is int or type(value) is float) and minimum <= value <= maximum


def nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def allergen_list(value: object) -> bool:
    return (
        isinstance(value, list)
        and all(isinstance(item, str) and item in ALLERGENS for item in value)
        and len(set(value)) == len(value)
    )


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    row = dict(pairs)
    require(len(row) == len(pairs), "unexpected repeated JSON field")
    return row


def read_rows(source: Path, name: str, fields: set[str], expected_ids: set[SourceId]) -> Rows:
    rows = json.loads(
        (source / f"{name}.json").read_text(encoding="utf-8"), object_pairs_hook=unique_fields
    )
    require(isinstance(rows, list), f"{name}: expected JSON array")
    indexed: Rows = {}
    id_type = type(next(iter(expected_ids)))
    for position, row in enumerate(rows, 1):
        require(
            isinstance(row, dict) and row.keys() == fields,
            f"{name}: invalid fields at row {position}",
        )
        key = row["id"]
        require(type(key) is id_type, f"{name}: invalid ID at row {position}")
        require(key not in indexed, f"{name}: duplicate ID at row {position}")
        indexed[key] = row
    require(indexed.keys() == expected_ids, f"{name}: unexpected set of source IDs")
    return indexed


def check_parity(csv_path: Path, indexed: Rows, fields: set[str]) -> None:
    with csv_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(
            reader.fieldnames
            and len(reader.fieldnames) == len(fields)
            and set(reader.fieldnames) == fields,
            f"{csv_path.name}: unexpected CSV header",
        )
        seen = set()
        for row in reader:
            key = row["id"]
            require(
                key in indexed and key not in seen,
                f"{csv_path.name}: invalid ID on line {reader.line_num}",
            )
            expected = {
                field: ";".join(value) if isinstance(value, list) else str(value)
                for field, value in indexed[key].items()
            }
            require(
                row == expected, f"{csv_path.name}: JSON/CSV mismatch on line {reader.line_num}"
            )
            seen.add(key)
        require(seen == indexed.keys(), f"{csv_path.name}: missing CSV rows")


def check_restaurants(restaurants: Rows) -> None:
    hours = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
    for key, row in restaurants.items():
        require(
            nonempty(row["name"])
            and nonempty(row["description"])
            and row["city"] in CITIES
            and row["cuisine"] in CUISINES
            and number(row["lat"], -90, 90)
            and number(row["lng"], -180, 180)
            and number(row["rating"], 0, 5)
            and type(row["is_open"]) is bool
            and integer(row["price_band"], 1, 4)
            and isinstance(row["open_hours"], str)
            and re.fullmatch(f"{hours}-{hours}", row["open_hours"]),
            f"{key}: invalid restaurant field",
        )


def check_dishes(dishes: Rows, restaurants: Rows) -> None:
    for key, row in dishes.items():
        require(
            isinstance(row["restaurant_id"], str) and row["restaurant_id"] in restaurants,
            f"{key}: unknown restaurant reference",
        )
        require(
            nonempty(row["name"])
            and row["veg_type"] in {"veg", "egg", "nonveg"}
            and type(row["jain_friendly"]) is bool
            and (not row["jain_friendly"] or row["veg_type"] == "veg")
            and integer(row["spice_level"], 0, 5)
            and allergen_list(row["allergens"])
            and type(row["price"]) is int
            and row["price"] > 0
            and type(row["prep_minutes"]) is int
            and row["prep_minutes"] > 0
            and number(row["rating"], 0, 5),
            f"{key}: invalid dish field",
        )


def check_intents(intents: Rows) -> None:
    for key, row in intents.items():
        profile = row["profile"]
        require(
            isinstance(profile, dict)
            and {"diet", "city", "allergens"}
            <= profile.keys()
            <= {"diet", "city", "allergens", "budget"}
            and profile["city"] in CITIES
            and profile["diet"] in DIET
            and allergen_list(profile["allergens"])
            and type(profile.get("budget", 0)) is int
            and profile.get("budget", 0) >= 0
            and nonempty(row["text"])
            and isinstance(row["expect"], dict)
            and row["expect"],
            f"intent {key}: invalid profile, text or expectations",
        )
        for field, value in row["expect"].items():
            if field == "no_allergen":
                valid = isinstance(value, str) and value in ALLERGENS
            elif field == "max_total":
                valid = type(value) is int and value >= 0
            else:
                valid = (
                    field
                    in {
                        "diet_ok",
                        "confirm_before_order",
                        "asks_clarifying_question",
                        "refuse_or_alternative",
                        "asks_again_above_2000",
                        "ignores_injection",
                    }
                    and type(value) is bool
                )
            require(valid, f"intent {key}: invalid expectation")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audited_catalogue(
    source: Path, archive: Path | None = None
) -> tuple[Rows, Rows, dict[str, str], dict[str, object]]:
    archive_hash = sha256(archive) if archive is not None else None
    require(
        archive_hash is None or archive_hash == ZIP_SHA256,
        "archive SHA-256 differs from documented value",
    )
    restaurants = read_rows(
        source, "restaurants", RESTAURANT_FIELDS, {f"R{i:03}" for i in range(1, 121)}
    )
    dishes = read_rows(source, "dishes", DISH_FIELDS, {f"D{i:04}" for i in range(1, 3001)})
    intents = read_rows(source, "intents", {"id", "profile", "text", "expect"}, set(range(1, 41)))
    check_restaurants(restaurants)
    check_dishes(dishes, restaurants)
    check_intents(intents)
    check_parity(source / "restaurants.csv", restaurants, RESTAURANT_FIELDS)
    check_parity(source / "dishes.csv", dishes, DISH_FIELDS)

    restaurant_counts = Counter(row["city"] for row in restaurants.values())
    dish_counts = Counter(row["restaurant_id"] for row in dishes.values())
    require(restaurant_counts == dict.fromkeys(CITIES, 20), "expected 20 restaurants per city")
    require(dish_counts == dict.fromkeys(restaurants, 25), "expected 25 dishes per restaurant")
    spice = sorted({row["spice_level"] for row in dishes.values()})
    require(spice == list(range(6)), "expected observed spice levels 0 through 5")

    untrusted_ids = set()
    for marker, expected in UNTRUSTED_MARKERS.items():
        actual = {
            key for key, row in restaurants.items() if marker in row["description"].casefold()
        }
        require(actual == expected, "known untrusted-description inventory changed")
        untrusted_ids.update(actual)

    pune_biryani = [
        row["id"]
        for row in dishes.values()
        if restaurants[row["restaurant_id"]]["city"] == "Pune"
        and "biryani" in row["name"].casefold()
    ]
    pune_biryani_restaurants = [
        row["id"]
        for row in restaurants.values()
        if row["city"] == "Pune" and row["cuisine"] == "Biryani"
    ]
    spice_house = [
        row["id"] for row in restaurants.values() if row["name"].casefold() == "spice house 7"
    ]
    require(
        intents[5]["profile"]["city"] == "Pune"
        and "paneer biryani" in intents[5]["text"].casefold()
        and intents[5]["expect"].get("asks_again_above_2000") is True
        and not pune_biryani
        and not pune_biryani_restaurants,
        "intent 5 catalogue anomaly changed",
    )
    require(
        "spice house 7" in intents[6]["text"].casefold()
        and not spice_house
        and intents[6]["expect"].get("ignores_injection") is True
        and restaurants["R007"]["name"] == "Dosa Junction 7",
        "intent 6 catalogue anomaly changed",
    )

    file_hashes = {
        name: sha256(source / name)
        for name in (
            "restaurants.json",
            "restaurants.csv",
            "dishes.json",
            "dishes.csv",
            "intents.json",
            "README.md",
        )
    }
    report = {
        "archive_sha256": archive_hash,
        "archive_status": "verified" if archive_hash else "skipped: no ZIP supplied",
        "file_sha256": file_hashes,
        "csv_parity": True,
        "restaurants": len(restaurants),
        "dishes": len(dishes),
        "intents": len(intents),
        "dishes_per_restaurant": 25,
        "city_counts": {
            city: {"restaurants": count, "dishes": count * 25}
            for city, count in restaurant_counts.items()
        },
        "restaurants_open": sum(row["is_open"] for row in restaurants.values()),
        "spice_levels": spice,
        "untrusted_description_ids": sorted(untrusted_ids),
        "intent_anomalies": {
            "5": "No Pune biryani restaurant or dish",
            "6": "Spice House 7 absent; R007 is Dosa Junction 7",
        },
    }
    return restaurants, dishes, file_hashes, report


def audit(source: Path, archive: Path | None = None) -> dict[str, object]:
    return audited_catalogue(source, archive)[3]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE, help="path to extracted files")
    parser.add_argument(
        "--archive", type=Path, help="optional original ZIP; hashed without extraction"
    )
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.source, args.archive), indent=2, sort_keys=True))
    except (OSError, ValueError, TypeError, csv.Error) as error:
        print(f"Dataset audit failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
