import argparse
import json
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from twiggy.catalogue.source import SOURCE, audited_catalogue
from twiggy.config import Settings
from twiggy.db import create_database_engine
from twiggy.models import CatalogueSeed, Dish, Restaurant
from twiggy.values import DISH_COUNT, PAISE_PER_RUPEE, RESTAURANT_COUNT, SEED_VERSION


def seed_catalogue(engine: Engine, source: Path = SOURCE) -> dict[str, object]:
    restaurants, dishes, hashes, _ = audited_catalogue(source)
    dish_values = []
    for row in dishes.values():
        values = row.copy()
        values["price_paise"] = values.pop("price") * PAISE_PER_RUPEE
        dish_values.append(values)

    with Session(engine) as session, session.begin():
        session.execute(text("SELECT pg_advisory_xact_lock(13658, 1)"))
        provenance = session.get(CatalogueSeed, SEED_VERSION)
        if provenance is not None:
            previous_json = {
                name: digest
                for name, digest in provenance.file_sha256.items()
                if name.endswith(".json")
            }
            current_json = {
                name: digest for name, digest in hashes.items() if name.endswith(".json")
            }
            if previous_json != current_json:
                raise ValueError("Canonical JSON changed for an already imported dataset version")
        import_rows(session, Restaurant, list(restaurants.values()))
        import_rows(session, Dish, dish_values)
        if provenance is None:
            session.add(
                CatalogueSeed(
                    version=SEED_VERSION,
                    file_sha256=hashes,
                    restaurant_count=RESTAURANT_COUNT,
                    dish_count=DISH_COUNT,
                )
            )
    return {
        "version": SEED_VERSION,
        "restaurants": RESTAURANT_COUNT,
        "dishes": DISH_COUNT,
        "new_import": provenance is None,
    }


def import_rows[T: (Restaurant, Dish)](
    session: Session, model: type[T], rows: list[dict[str, Any]]
) -> None:
    session.execute(insert(model).on_conflict_do_nothing(index_elements=["id"]), rows)
    stored = {stored_row.id: stored_row for stored_row in session.scalars(select(model))}
    if len(stored) != len(rows) or any(
        row["id"] not in stored
        or any(getattr(stored[row["id"]], field) != value for field, value in row.items())
        for row in rows
    ):
        raise ValueError(
            f"Database contents differ from the supplied {model.__tablename__} dataset"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the audited Twiggy catalogue.")
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    engine = create_database_engine(Settings())
    if engine is None:
        parser.error("Set DATABASE_URL before importing the catalogue")
    try:
        print(json.dumps(seed_catalogue(engine, args.source)))
    except OSError, ValueError, TypeError, SQLAlchemyError:
        parser.exit(1, "Seed failed. Check source audit, migration and catalogue integrity.\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
