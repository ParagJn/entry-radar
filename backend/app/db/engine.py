"""Engine factory: URL normalisation, SQLite foreign-key pragma, NullPool for Postgres."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from .. import config

_lock = threading.Lock()
_engine: Engine | None = None
_engine_url: str | None = None


def normalize_url(url: str) -> str:
    """Hosts hand out postgres:// or postgresql://; SQLAlchemy needs the psycopg 3 driver name."""
    url = (url or "").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def current_url() -> str:
    return normalize_url(config.database_url())


def make_engine(url: str, *, for_migrations: bool = False) -> Engine:
    url = normalize_url(url)
    parsed = make_url(url)
    dialect = parsed.get_backend_name()
    kwargs: dict = {}
    if dialect == "sqlite":
        if parsed.database and parsed.database != ":memory:":
            Path(parsed.database).expanduser().parent.mkdir(parents=True, exist_ok=True)
        # FastAPI runs sync endpoints in a thread pool, so connections hop between threads.
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    else:
        kwargs["poolclass"] = NullPool  # serverless-safe: no connection outlives a request
    if for_migrations:
        kwargs["poolclass"] = NullPool
    engine = create_engine(url, **kwargs)
    if dialect == "sqlite":

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            # Alembic batch mode rebuilds tables; foreign keys must be off then or ON DELETE actions fire.
            cur.execute(f"PRAGMA foreign_keys={'OFF' if for_migrations else 'ON'}")
            cur.close()

    return engine


def get_engine() -> Engine:
    """One engine per process; rebuilt if DATABASE_URL changes (tests do this)."""
    global _engine, _engine_url
    url = current_url()
    with _lock:
        if _engine is None or _engine_url != url:
            if _engine is not None:
                _engine.dispose()
            _engine = make_engine(url)
            _engine_url = url
        return _engine


def reset_engine() -> None:
    global _engine, _engine_url
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine, _engine_url = None, None


@contextmanager
def connection() -> Iterator[Connection]:
    """One transaction: commits on success, rolls back on error."""
    with get_engine().begin() as conn:
        yield conn
