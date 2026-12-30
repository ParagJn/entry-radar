"""The schema must stay portable between SQLite (local) and Postgres (Vercel)."""
from datetime import date

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

from app import db
from app.db import repo
from app.db.engine import normalize_url
from app.db.schema import metadata, paper_trades


def test_every_table_compiles_for_postgres_and_sqlite():
    for dialect in (postgresql.dialect(), sqlite.dialect()):
        for table in metadata.sorted_tables:
            ddl = str(CreateTable(table).compile(dialect=dialect))
            assert "CREATE TABLE" in ddl
            for ix in table.indexes:
                assert "CREATE INDEX" in str(CreateIndex(ix).compile(dialect=dialect))
    assert "JSONB" in str(CreateTable(metadata.tables["analysis_payloads"]).compile(dialect=postgresql.dialect()))
    assert "JSONB" not in str(CreateTable(metadata.tables["analysis_payloads"]).compile(dialect=sqlite.dialect()))


def test_no_integer_primary_keys_no_native_enum_no_naive_timestamps():
    assert {t.name for t in metadata.sorted_tables} == {
        "analyses", "analysis_payloads", "watchlist_items", "paper_trades",
        "live_txns", "price_quotes", "tax_settings", "tax_carry_forward", "screen_runs", "screen_run_payloads", "signals"}
    natural_keys = {("price_quotes", "symbol"), ("tax_settings", "owner_id")}  # natural keys, never autoincrement
    for table in metadata.sorted_tables:
        for pk in table.primary_key.columns:
            assert isinstance(pk.type, sa.String), f"{table.name}.{pk.name}"
            if (table.name, pk.name) not in natural_keys:
                assert pk.type.length == 36, f"{table.name}.{pk.name}"
            assert not isinstance(pk.type, sa.Integer)
        for col in table.columns:
            assert not isinstance(col.type, sa.Enum), f"{table.name}.{col.name}"
            assert not isinstance(col.type, sa.Numeric) or isinstance(col.type, sa.Float), f"{table.name}.{col.name}"
            assert col.server_default is None, f"{table.name}.{col.name} must not use a server default"
            if isinstance(col.type, sa.DateTime):
                assert col.type.timezone, f"{table.name}.{col.name} must be timezone-aware"
        if table.name not in ("analysis_payloads", "screen_run_payloads", "price_quotes"):  # payload tables hang off their parent; price_quotes is shared
            assert isinstance(table.c.owner_id.type, sa.String) and not table.c.owner_id.nullable


def test_foreign_keys_have_explicit_ondelete():
    fks = {(fk.parent.table.name, fk.ondelete) for t in metadata.sorted_tables for fk in t.foreign_keys}
    assert fks == {("analysis_payloads", "CASCADE"), ("paper_trades", "SET NULL"), ("live_txns", "SET NULL"), ("screen_run_payloads", "CASCADE")}


def test_url_normalisation():
    assert normalize_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("postgresql://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert normalize_url("postgresql+psycopg://u@h/db") == "postgresql+psycopg://u@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_postgres_engine_uses_nullpool():
    engine = db.engine.make_engine("postgres://u:p@localhost/db")
    assert isinstance(engine.pool, sa.pool.NullPool)
    assert engine.dialect.name == "postgresql"


def test_sqlite_foreign_keys_pragma_is_on():
    db.upgrade()
    with db.connection() as conn:
        assert conn.execute(sa.text("PRAGMA foreign_keys")).scalar() == 1


def test_migration_matches_schema_py():
    db.upgrade()
    assert db.current_revision() == db.head_revision() == "0004"
    assert db.schema_diff() == []


def test_upgrade_is_idempotent_and_cli_works(capsys):
    from app.db.__main__ import main

    assert main(["upgrade"]) == 0
    assert main(["upgrade"]) == 0
    assert main(["check"]) == 0
    assert main(["current"]) == 0
    assert "0004" in capsys.readouterr().out
    assert main(["nope"]) == 2


def test_check_cli_fails_on_unmigrated_database():
    from app.db.__main__ import main

    assert main(["check"]) == 1


def test_timestamps_come_back_tz_aware_utc():
    db.upgrade()
    with db.connection() as conn:
        t = repo.create_trade(conn, "local", symbol="AAPL", analysis_id=None, rule_id=None, setup=None,
                              entry_date=date(2026, 1, 5), entry_price=10.0, stop_price=None, target_price=None,
                              quantity=None, notes=None)
    assert t["created_at"].tzinfo is not None
    assert paper_trades.c.created_at.type.timezone is True


def test_live_tables_use_integer_paise_never_float_or_numeric():
    for name in ("live_txns", "price_quotes", "tax_settings", "tax_carry_forward"):
        for col in metadata.tables[name].columns:
            assert not isinstance(col.type, (sa.Float, sa.Numeric)), f"{name}.{col.name} must be integer paise"
            if col.name.endswith("_paise"):
                assert isinstance(col.type, sa.BigInteger), f"{name}.{col.name}"


def test_migration_0002_up_and_down_on_sqlite():
    db.upgrade()
    assert db.current_revision() == "0004"
    from alembic import command
    command.downgrade(db.migrate.alembic_config(), "0002")
    with db.connection() as conn:
        names = set(sa.inspect(conn).get_table_names())
    assert {"live_txns", "price_quotes", "tax_settings", "tax_carry_forward"} <= names
    command.downgrade(db.migrate.alembic_config(), "0001")
    assert db.current_revision() == "0001"
    with db.connection() as conn:
        names = set(sa.inspect(conn).get_table_names())
    assert not ({"live_txns", "price_quotes", "tax_settings", "tax_carry_forward"} & names)
    assert "paper_trades" in names
    db.upgrade()
    assert db.schema_diff() == []


def test_live_txns_sell_cannot_carry_a_plan_and_checks_hold():
    import datetime as dt
    db.upgrade()
    from app.db.schema import live_txns
    now = dt.datetime.now(dt.timezone.utc)
    base = dict(owner_id="local", symbol="X.NS", txn_date=dt.date(2026, 1, 1), quantity=1, price_paise=100,
                fees_paise=0, stt_paise=0, created_at=now, updated_at=now)
    for bad in (dict(side="hold"), dict(side="buy", quantity=0), dict(side="buy", price_paise=0),
                dict(side="buy", fees_paise=-1), dict(side="sell", stop_paise=50), dict(side="buy", stop_paise=0)):
        with db.get_engine().connect() as conn:
            try:
                conn.execute(live_txns.insert().values(id="x", **{**base, **bad}))
            except sa.exc.IntegrityError:
                continue
            raise AssertionError(f"database accepted {bad}")


def test_migration_0003_screen_history_up_and_down_keeps_older_data():
    from alembic import command
    db.upgrade()
    with db.connection() as conn:
        names = set(sa.inspect(conn).get_table_names())
        repo.add_watch(conn, "local", "KROSS.NS", "kept")
    assert {"screen_runs", "screen_run_payloads"} <= names
    command.downgrade(db.migrate.alembic_config(), "0003")
    command.downgrade(db.migrate.alembic_config(), "0002")
    assert db.current_revision() == "0002"
    with db.connection() as conn:
        names = set(sa.inspect(conn).get_table_names())
        assert len(repo.list_watchlist(conn, "local")) == 1                      # nothing else was touched
    assert not ({"screen_runs", "screen_run_payloads"} & names) and {"live_txns", "analyses", "watchlist_items"} <= names
    db.upgrade()
    assert db.current_revision() == "0004" and db.schema_diff() == []


def test_screen_history_json_columns_are_jsonb_on_postgres_only():
    for col in ("response", "tv_symbols"):
        assert "JSONB" in str(CreateTable(metadata.tables["screen_run_payloads"]).compile(dialect=postgresql.dialect()))
        assert "JSONB" not in str(CreateTable(metadata.tables["screen_run_payloads"]).compile(dialect=sqlite.dialect()))


def test_migration_0004_signals_up_and_down_keeps_older_data():
    from alembic import command
    db.upgrade()
    with db.connection() as conn:
        assert "signals" in set(sa.inspect(conn).get_table_names())
        repo.add_watch(conn, "local", "KROSS.NS", "kept")
    command.downgrade(db.migrate.alembic_config(), "0003")
    assert db.current_revision() == "0003"
    with db.connection() as conn:
        names = set(sa.inspect(conn).get_table_names())
        assert len(repo.list_watchlist(conn, "local")) == 1
    assert "signals" not in names and {"screen_runs", "screen_run_payloads", "live_txns", "analyses"} <= names
    db.upgrade()
    assert db.current_revision() == "0004" and db.schema_diff() == []


def test_signals_table_rejects_a_bad_status_a_non_positive_price_and_a_duplicate():
    import datetime as dt
    db.upgrade()
    from app.db.schema import signals
    now = dt.datetime.now(dt.timezone.utc)
    base = dict(id="a" * 36, owner_id="local", symbol="X.NS", rule_id="E1", rule_name="n", signal_date=dt.date(2026, 1, 1), ref_price=10.0, targets=[],
                bt_n=0, bt_thin=True, status="pending", created_at=now, updated_at=now)
    with db.connection() as conn:
        conn.execute(signals.insert().values(**base))
    for bad in (dict(id="b" * 36, status="done"), dict(id="c" * 36, ref_price=0), dict(id="d" * 36)):     # last one repeats owner+symbol+rule+date
        try:
            with db.connection() as conn:
                conn.execute(signals.insert().values(**{**base, **bad}))
        except sa.exc.IntegrityError:
            continue
        raise AssertionError(f"accepted {bad}")
