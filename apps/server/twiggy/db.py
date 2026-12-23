from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool, QueuePool

from twiggy.config import Settings
from twiggy.models import CatalogueSeed, Dish, Restaurant
from twiggy.values import DISH_COUNT, RESTAURANT_COUNT, SEED_VERSION

SCHEMA_REVISION = "0004_p04_genie"


def create_database_engine(settings: Settings) -> Engine | None:
    if settings.database_url is None:
        return None
    # Reuse direct local connections across REST, MCP and SSE heartbeat work.
    # Production uses the configured database host's pooling strategy.
    pool_options = (
        {"poolclass": NullPool}
        if settings.app_env == "production"
        else {
            "poolclass": QueuePool,
            "pool_size": 5,
            "max_overflow": 2,
            "pool_timeout": 3,
            "pool_pre_ping": True,
        }
    )
    return create_engine(
        settings.database_url.get_secret_value(),
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=2000"},
        hide_parameters=True,
        **pool_options,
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
