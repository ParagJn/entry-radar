import pytest

from app.data.symbols import resolve

OK = [
    ("NSE:KROSS", "KROSS.NS"),
    ("nse:kross", "KROSS.NS"),
    ("NSE: KROSS", "KROSS.NS"),
    ("BOM:500325", "500325.BO"),
    ("BSE:RELIANCE", "RELIANCE.BO"),
    ("NASDAQ:AAPL", "AAPL"),
    ("NYSE:IBM", "IBM"),
    ("NYSEAMERICAN:XYZ", "XYZ"),
    ("NYSEARCA:SPY", "SPY"),
    ("NYSE:BRK.B", "BRK-B"),
    ("KROSS.NS", "KROSS.NS"),
    ("kross.ns", "KROSS.NS"),
    ("RELIANCE.BO", "RELIANCE.BO"),
    ("AAPL", "AAPL"),
    ("  aapl  ", "AAPL"),
    ("KROSS", "KROSS"),
    ("M&M.NS", "M&M.NS"),
    ("BAJAJ-AUTO.NS", "BAJAJ-AUTO.NS"),
    ("^NSEI", "^NSEI"),
]

BAD = ["", "   ", "FOO:BAR", "NSE:", ":KROSS", "NSE:A:B", "AA PL$", "<script>", "a" * 40, "NSE:KR OSS$"]


@pytest.mark.parametrize("q,expected", OK)
def test_resolve_ok(q, expected):
    assert resolve(q) == expected


@pytest.mark.parametrize("q", BAD)
def test_resolve_rejects_junk(q):
    with pytest.raises(ValueError):
        resolve(q)
