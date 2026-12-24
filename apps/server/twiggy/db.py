from psycopg import Connection
from sqlalchemy import Engine, create_engine, event, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool, QueuePool

from twiggy.config import Settings
from twiggy.models import CatalogueSeed, Dish, Restaurant
from twiggy.values import DISH_COUNT, RESTAURANT_COUNT, SEED_VERSION

SCHEMA_REVISION = "0005_p066_quotas"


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
    engine = create_engine(
        settings.database_url.get_secret_value(),
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
        **pool_options,
    )

    @event.listens_for(engine, "connect")
    def configure_session(connection: Connection[object], _: object) -> None:
        # Use a SQL session setting after connection establishment for session poolers.
        connection.execute("SET statement_timeout = 2000").close()
        connection.commit()

    return engine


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
