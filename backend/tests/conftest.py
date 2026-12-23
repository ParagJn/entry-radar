"""Shared test setup: every test gets its own throw-away SQLite database, so nothing touches the real data/ folder."""
import pytest

from app import db


@pytest.fixture(autouse=True)
def _temp_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("DB_AUTO_MIGRATE", "true")
    monkeypatch.delenv("HISTORY_LIMIT", raising=False)
    db.reset_engine()
    yield
    db.reset_engine()
