import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_ICA_ENDPOINT = "https://api.servicesessentials.ibm.com"


def env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def ica_endpoint() -> str:
    return env("IBM_ICA_ENDPOINT", DEFAULT_ICA_ENDPOINT)


def ica_key() -> str:
    return env("IBM_ICA_API_KEY")


def ica_model() -> str:
    return env("IBM_ICA_MODEL_ID", "claude-sonnet-5-5")


def ica_insecure_tls() -> bool:
    return env("IBM_ICA_INSECURE_TLS").lower() in ("1", "true", "yes")


def ica_configured() -> bool:
    return bool(ica_endpoint() and ica_key())


# --- Database (see DATABASE.md) -------------------------------------------------------------
DEFAULT_HISTORY_LIMIT = 50
DEFAULT_SCREEN_HISTORY_LIMIT = 50


def default_database_url() -> str:
    return f"sqlite:///{ROOT / 'data' / 'entry_radar.db'}"


def database_url() -> str:
    """Any SQLAlchemy URL. Blank means the local SQLite file in <project>/data/."""
    return env("DATABASE_URL") or default_database_url()


def db_auto_migrate() -> bool:
    return env("DB_AUTO_MIGRATE", "true").lower() not in ("0", "false", "no", "off")


def history_limit() -> int:
    try:
        return max(1, int(env("HISTORY_LIMIT", str(DEFAULT_HISTORY_LIMIT))))
    except ValueError:
        return DEFAULT_HISTORY_LIMIT


def screen_history_limit() -> int:
    """How many saved screens to keep per owner (oldest are removed)."""
    try:
        return max(1, int(env("SCREEN_HISTORY_LIMIT", str(DEFAULT_SCREEN_HISTORY_LIMIT))))
    except ValueError:
        return DEFAULT_SCREEN_HISTORY_LIMIT
