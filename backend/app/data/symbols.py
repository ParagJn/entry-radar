"""Map Google-style and Yahoo-style tickers to a Yahoo Finance symbol."""
import re

# Google Finance exchange prefix -> Yahoo suffix ("" = bare symbol).
EXCHANGE_SUFFIX = {
    "NSE": ".NS",
    "BOM": ".BO",
    "BSE": ".BO",
    "NASDAQ": "",
    "NYSE": "",
    "NYSEAMERICAN": "",
    "NYSEARCA": "",
    "NYSEMKT": "",
    "LON": ".L",
    "LSE": ".L",
    "TSE": ".TO",
    "TSX": ".TO",
    "HKG": ".HK",
    "SGX": ".SI",
    "ETR": ".DE",
    "EPA": ".PA",
    "TYO": ".T",
}
US_EXCHANGES = {"NASDAQ", "NYSE", "NYSEAMERICAN", "NYSEARCA", "NYSEMKT"}

_SYMBOL_RE = re.compile(r"^[\^A-Z0-9][A-Z0-9.&=_\-]{0,19}$")


def resolve(q: str) -> str:
    """Return the Yahoo symbol for a user-typed ticker. Raises ValueError for junk."""
    if not isinstance(q, str):
        raise ValueError("Enter a ticker, for example NSE:KROSS or AAPL.")
    s = re.sub(r"\s+", "", q).upper()
    if not s:
        raise ValueError("Enter a ticker, for example NSE:KROSS or AAPL.")
    if ":" in s:
        prefix, _, code = s.partition(":")
        if prefix not in EXCHANGE_SUFFIX or not code or ":" in code:
            raise ValueError(
                f"'{q.strip()}' is not a ticker I can read. Use Yahoo style (KROSS.NS) or Google style (NSE:KROSS)."
            )
        if prefix in US_EXCHANGES:
            code = re.sub(r"\.([A-Z])$", r"-\1", code)  # Google BRK.B -> Yahoo BRK-B
        s = code + EXCHANGE_SUFFIX[prefix]
    if not _SYMBOL_RE.match(s):
        raise ValueError(
            f"'{q.strip()}' is not a ticker I can read. Use Yahoo style (KROSS.NS) or Google style (NSE:KROSS)."
        )
    return s
