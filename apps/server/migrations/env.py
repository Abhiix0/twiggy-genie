from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from twiggy.config import Settings


def run_migrations() -> None:
    database_url = Settings().database_url
    if database_url is None:
        raise RuntimeError("Set DATABASE_URL before running migrations")
    url = database_url.get_secret_value()

    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, transactional_ddl=True)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
