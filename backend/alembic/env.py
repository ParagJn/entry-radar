"""Alembic environment. URL comes from app.config (or cfg.attributes['url'] when run from code)."""
from alembic import context

from app.db.engine import current_url, make_engine
from app.db.schema import metadata

config = context.config
# Deliberately no logging.config.fileConfig: it would silence the app's own loggers when run in-process.

target_metadata = metadata


def _url() -> str:
    return config.attributes.get("url") or current_url()


def _opts(url: str) -> dict:
    return {
        "target_metadata": target_metadata,
        "compare_type": True,
        "render_as_batch": url.startswith("sqlite"),  # SQLite cannot ALTER most things; batch rebuilds the table
    }


def run_migrations_offline() -> None:
    url = _url()
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"}, **_opts(url))
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _url()
    engine = make_engine(url, for_migrations=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **_opts(url))
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
