"""Tables. Portable on purpose: UUID string ids, no native enums, JSON with a JSONB variant on Postgres,
tz-aware UTC timestamps written by the app. See DATABASE.md."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")

SOURCES = ("yahoo", "csv")
SCREEN_SOURCES = ("ai", "manual")
SIGNAL_STATUSES = ("pending", "open", "closed")
TRADE_STATUSES = ("open", "closed")
EXIT_REASONS = ("target", "stop", "trail", "time", "manual")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


analyses = sa.Table(
    "analyses",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(32), nullable=False),
    sa.Column("source", sa.String(8), nullable=False),
    sa.Column("range_start", sa.Date, nullable=False),
    sa.Column("range_end", sa.Date, nullable=False),
    sa.Column("n_days", sa.Integer, nullable=False),
    sa.Column("last_close", sa.Float, nullable=False),
    sa.Column("stance", sa.String(16), nullable=False),
    sa.Column("state", sa.String(16), nullable=False),
    sa.Column("risk_score", sa.Integer, nullable=False),
    sa.Column("risk_label", sa.String(16), nullable=False),
    sa.Column("has_delivery", sa.Boolean, nullable=False),
    sa.Column("has_deals", sa.Boolean, nullable=False),
    sa.Column("narrated", sa.Boolean, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(_in("source", SOURCES), name="source"),
    sa.Index("ix_analyses_owner_created", "owner_id", "created_at"),
    sa.Index("ix_analyses_owner_symbol_created", "owner_id", "symbol", "created_at"),
)

analysis_payloads = sa.Table(
    "analysis_payloads",
    metadata,
    sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("schema_version", sa.Integer, nullable=False),
    sa.Column("result", JSONType, nullable=False),
)

watchlist_items = sa.Table(
    "watchlist_items",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(32), nullable=False),
    sa.Column("note", sa.Text, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint("owner_id", "symbol", name="uq_watchlist_items_owner_symbol"),
)

paper_trades = sa.Table(
    "paper_trades",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(32), nullable=False),
    sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True),
    sa.Column("rule_id", sa.String(16), nullable=True),
    sa.Column("setup", JSONType, nullable=True),
    sa.Column("entry_date", sa.Date, nullable=False),
    sa.Column("entry_price", sa.Float, nullable=False),
    sa.Column("stop_price", sa.Float, nullable=True),
    sa.Column("target_price", sa.Float, nullable=True),
    sa.Column("quantity", sa.Float, nullable=True),
    sa.Column("status", sa.String(8), nullable=False),
    sa.Column("exit_date", sa.Date, nullable=True),
    sa.Column("exit_price", sa.Float, nullable=True),
    sa.Column("exit_reason", sa.String(16), nullable=True),
    sa.Column("notes", sa.Text, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(_in("status", TRADE_STATUSES), name="status"),
    sa.CheckConstraint(
        "exit_reason IS NULL OR " + _in("exit_reason", EXIT_REASONS),
        name="exit_reason",
    ),
    sa.CheckConstraint(
        "status = 'open' OR (exit_date IS NOT NULL AND exit_price IS NOT NULL AND exit_reason IS NOT NULL)",
        name="closed_has_exit",
    ),
    sa.CheckConstraint("entry_price > 0", name="entry_price_positive"),
    sa.CheckConstraint("exit_price IS NULL OR exit_price > 0", name="exit_price_positive"),
    sa.Index("ix_paper_trades_owner_status", "owner_id", "status"),
    sa.Index("ix_paper_trades_owner_symbol", "owner_id", "symbol"),
)


# --- Live mode: real-money ledger + tax settings (LIVE.md). Money is integer paise, quantity whole shares. ----------
TXN_SIDES = ("buy", "sell")
PRICE_SOURCES = ("yahoo", "manual")

live_txns = sa.Table(
    "live_txns",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(32), nullable=False),
    sa.Column("side", sa.String(4), nullable=False),
    sa.Column("txn_date", sa.Date, nullable=False),
    sa.Column("quantity", sa.Integer, nullable=False),
    sa.Column("price_paise", sa.BigInteger, nullable=False),
    sa.Column("fees_paise", sa.BigInteger, nullable=False),
    sa.Column("stt_paise", sa.BigInteger, nullable=False),
    sa.Column("rule_id", sa.String(16), nullable=True),
    sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True),
    sa.Column("stop_paise", sa.BigInteger, nullable=True),
    sa.Column("target_paise", sa.BigInteger, nullable=True),
    sa.Column("setup", JSONType, nullable=True),
    sa.Column("notes", sa.Text, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(_in("side", TXN_SIDES), name="side"),
    sa.CheckConstraint("quantity > 0", name="quantity_positive"),
    sa.CheckConstraint("price_paise > 0", name="price_positive"),
    sa.CheckConstraint("fees_paise >= 0", name="fees_non_negative"),
    sa.CheckConstraint("stt_paise >= 0", name="stt_non_negative"),
    sa.CheckConstraint("stop_paise IS NULL OR stop_paise > 0", name="stop_positive"),
    sa.CheckConstraint("target_paise IS NULL OR target_paise > 0", name="target_positive"),
    sa.CheckConstraint(
        "side = 'buy' OR (rule_id IS NULL AND analysis_id IS NULL AND stop_paise IS NULL "
        "AND target_paise IS NULL AND setup IS NULL)",
        name="sell_has_no_plan",
    ),
    sa.Index("ix_live_txns_owner_symbol_date", "owner_id", "symbol", "txn_date"),
    sa.Index("ix_live_txns_owner_date", "owner_id", "txn_date"),
)

price_quotes = sa.Table(
    "price_quotes",
    metadata,
    sa.Column("symbol", sa.String(32), primary_key=True),
    sa.Column("price_paise", sa.BigInteger, nullable=False),
    sa.Column("as_of", sa.Date, nullable=False),
    sa.Column("source", sa.String(8), nullable=False),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    # the close of the trading day before `as_of`, so a holding can show what it gained or lost in the latest session (migration 0005)
    sa.Column("prev_price_paise", sa.BigInteger, nullable=True),
    sa.Column("prev_as_of", sa.Date, nullable=True),
    sa.CheckConstraint(_in("source", PRICE_SOURCES), name="source"),
    sa.CheckConstraint("price_paise > 0", name="price_positive"),
    sa.CheckConstraint("prev_price_paise IS NULL OR prev_price_paise > 0", name="prev_price_positive"),
)

tax_settings = sa.Table(
    "tax_settings",
    metadata,
    sa.Column("owner_id", sa.String(64), primary_key=True),
    sa.Column("holding_months", sa.Integer, nullable=False),
    sa.Column("stcg_rate_bp", sa.Integer, nullable=False),
    sa.Column("ltcg_rate_bp", sa.Integer, nullable=False),
    sa.Column("ltcg_exemption_paise", sa.BigInteger, nullable=False),
    sa.Column("cess_bp", sa.Integer, nullable=False),
    sa.Column("surcharge_bp", sa.Integer, nullable=False),
    sa.Column("confirmed_on", sa.Date, nullable=True),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)

tax_carry_forward = sa.Table(
    "tax_carry_forward",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("fy", sa.Integer, nullable=False),
    sa.Column("stcl_paise", sa.BigInteger, nullable=False),
    sa.Column("ltcl_paise", sa.BigInteger, nullable=False),
    sa.CheckConstraint("stcl_paise >= 0", name="stcl_non_negative"),
    sa.CheckConstraint("ltcl_paise >= 0", name="ltcl_non_negative"),
    sa.UniqueConstraint("owner_id", "fy", name="uq_tax_carry_forward_owner_fy"),
)


# --- saved screens (the Screener tab's history): one light row for the list, the full response in its own table ----
screen_runs = sa.Table(
    "screen_runs",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("prompt", sa.Text, nullable=True),
    sa.Column("title", sa.String(80), nullable=False),
    sa.Column("source", sa.String(8), nullable=False),
    sa.Column("universe_label", sa.String(80), nullable=False),
    sa.Column("matched", sa.Integer, nullable=False),
    sa.Column("screened", sa.Integer, nullable=False),
    sa.Column("requested", sa.Integer, nullable=False),
    sa.Column("n_symbols", sa.Integer, nullable=False),
    sa.Column("prices_used", sa.Boolean, nullable=False),
    sa.Column("as_of", sa.Date, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(_in("source", SCREEN_SOURCES), name="source"),
    sa.Index("ix_screen_runs_owner_created", "owner_id", "created_at"),
)

screen_run_payloads = sa.Table(
    "screen_run_payloads",
    metadata,
    sa.Column("run_id", sa.String(36), sa.ForeignKey("screen_runs.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("schema_version", sa.Integer, nullable=False),
    sa.Column("response", JSONType, nullable=False),
    sa.Column("tv_symbols", JSONType, nullable=False),
)


# --- the signal ledger: every signal the daily scan produced, and what happened to it afterwards -----------------
signals = sa.Table(
    "signals",
    metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner_id", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(32), nullable=False),
    sa.Column("name", sa.String(120), nullable=True),
    sa.Column("rule_id", sa.String(8), nullable=False),
    sa.Column("rule_name", sa.String(40), nullable=False),
    sa.Column("signal_date", sa.Date, nullable=False),
    sa.Column("ref_price", sa.Float, nullable=False),
    sa.Column("stop", sa.Float, nullable=True),
    sa.Column("targets", JSONType, nullable=False),
    sa.Column("ceiling", sa.Float, nullable=True),
    sa.Column("bt_n", sa.Integer, nullable=False),
    sa.Column("bt_win_rate", sa.Float, nullable=True),
    sa.Column("bt_thin", sa.Boolean, nullable=False),
    sa.Column("status", sa.String(8), nullable=False),
    sa.Column("entry_date", sa.Date, nullable=True),
    sa.Column("entry_price", sa.Float, nullable=True),
    sa.Column("exit_date", sa.Date, nullable=True),
    sa.Column("exit_price", sa.Float, nullable=True),
    sa.Column("exit_reason", sa.String(8), nullable=True),
    sa.Column("ret_pct", sa.Float, nullable=True),
    sa.Column("last_close", sa.Float, nullable=True),
    sa.Column("last_date", sa.Date, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint(_in("status", SIGNAL_STATUSES), name="status"),
    sa.CheckConstraint("ref_price > 0", name="ref_price_positive"),
    sa.UniqueConstraint("owner_id", "symbol", "rule_id", "signal_date", name="uq_signals_owner_symbol_rule_date"),
    sa.Index("ix_signals_owner_status", "owner_id", "status"),
    sa.Index("ix_signals_owner_date", "owner_id", "signal_date"),
)
