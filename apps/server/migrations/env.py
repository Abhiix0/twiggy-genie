from typing import Any

from alembic import context
from alembic.runtime.environment import NameFilterParentNames, NameFilterType
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Dialect
from sqlalchemy.pool import NullPool

from twiggy import genie_models as _genie_models  # noqa: F401
from twiggy import quota_models as _quota_models  # noqa: F401
from twiggy.config import Settings
from twiggy.models import SCHEMA
from twiggy.order_models import Base


def include_name(
    name: str | None, object_type: NameFilterType, parent_names: NameFilterParentNames
) -> bool:
    if object_type == "schema":
        return name == SCHEMA
    return parent_names.get("schema_name") == SCHEMA


def run_migrations() -> None:
    database_url = Settings().database_url
    if database_url is None:
        raise RuntimeError("Set DATABASE_URL before running migrations")
    url = database_url.get_secret_value()

    if context.is_offline_mode():
        context.configure(
            url=url, literal_binds=True, transactional_ddl=True, version_table_schema="public"
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )

    @event.listens_for(engine, "do_connect")
    def establish_schema(
        dialect: Dialect, _: object, args: list[Any], kwargs: dict[str, Any]
    ) -> Any:
        # Set this before SQLAlchemy caches current_schema() for drift inspections.
        connection = dialect.connect(*args, **kwargs)
        connection.execute("SET search_path TO public").close()
        connection.commit()
        return connection

    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                transactional_ddl=True,
                version_table_schema="public",
                target_metadata=Base.metadata,
                include_schemas=True,
                include_name=include_name,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
