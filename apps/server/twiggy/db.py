from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from twiggy.config import Settings

INITIAL_REVISION = "0001_p00_baseline"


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
            result = connection.execute(text("SELECT version_num FROM alembic_version"))
            return result.scalars().all() == [INITIAL_REVISION]
    except SQLAlchemyError:
        return False
