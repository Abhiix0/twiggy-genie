from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from twiggy.config import Settings
from twiggy.models import CatalogueSeed, Dish, Restaurant
from twiggy.values import DISH_COUNT, RESTAURANT_COUNT, SEED_VERSION

SCHEMA_REVISION = "0002_p01_commerce"


def create_database_engine(settings: Settings) -> Engine | None:
    if settings.database_url is None:
        return None
    return create_engine(
        settings.database_url.get_secret_value(),
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=2000"},
        poolclass=NullPool,
        hide_parameters=True,
    )


def database_is_ready(engine: Engine | None) -> bool:
    if engine is None:
        return False
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT version_num FROM public.alembic_version"))
            if result.scalars().all() != [SCHEMA_REVISION]:
                return False
            recorded = connection.execute(
                select(CatalogueSeed.restaurant_count, CatalogueSeed.dish_count).where(
                    CatalogueSeed.version == SEED_VERSION
                )
            ).one_or_none()
            return (
                recorded == (RESTAURANT_COUNT, DISH_COUNT)
                and connection.scalar(select(func.count()).select_from(Restaurant))
                == RESTAURANT_COUNT
                and connection.scalar(select(func.count()).select_from(Dish)) == DISH_COUNT
            )
    except SQLAlchemyError:
        return False
