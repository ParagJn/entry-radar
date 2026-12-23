import asyncio
import json

import httpx
import pytest

from app import config
from app.llm import ica, narrator

SECRET = "sk-test-SECRET-KEY-123"


def digest_result():
    return {
        "meta": {"symbol": "KROSS.NS", "n_days": 371, "has_delivery": False, "has_deals": False, "end": "2026-12-21"},
        "current": {"date": "2026-12-21", "close": 240.55, "dd20": -15.2, "vol_ratio": 0.67, "state": "QUIET_BASE",
                    "stance": "STARTER", "headline": "Quiet base near support"},
        "risk": {"score": 62, "label": "High", "components": [
            {"name": "Volume concentration", "value": "top 5% of days = 71% of volume", "points": 20}]},
        "flags": [
            {"date": "2026-12-01", "type": "FLUSH", "severity": 2, "title": "Flush", "price": 238.1},
            {"date": "2025-01-01", "type": "IGNITION", "severity": 3, "title": "Old", "price": 999.0},
        ],
        "levels": {"support": [{"price": 239.7, "touches": 3}], "resistance": [{"price": 259, "touches": 4}],
                   "ceiling": {"price": 306}},
        "plan": {"entries": [{"id": "E1", "name": "Support starter", "status": "live", "trigger_price": 239.7, "stop": 232.5,
                              "size": "1/3", "needs": [], "backtest": {"n": 6, "win_rate": 0.5, "median_ret": 1.2,
                              "avg_ret": 2.0, "worst": -7.1, "horizon_days": 10, "thin": True}}],
                 "exits": [{"id": "X1", "name": "Scale out", "targets": [259, 275, 290]}],
                 "stop_rule": "close below 232.5", "time_stop_days": 10},
    }


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setenv("IBM_ICA_MODEL_ID", "claude-sonnet-5-5")


def run(coro):
    return asyncio.run(coro)


def reply(content):
    return {"choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}}]}


GOOD = {
    "summary": "KROSS.NS closed at 240.55, a quiet base with volume at 0.67 times its 20-day average.",
    "bullets": ["Support sits near 239.7 with 3 touches.", "Resistance is 259.", "E1 back-test n=6, thin sample, win rate 50%."],
    "caveats": ["Thin samples limit confidence."],
}


def make_http(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ---- verifier unit tests

def test_verifier_accepts_digest_numbers():
    d = narrator.build_digest(digest_result())
    assert narrator.verify_text(narrator._flatten_narrative(GOOD), d) == []


def test_verifier_rejects_invented_number():
    d = narrator.build_digest(digest_result())
    problems = narrator.verify_text("Price will test 312.4 soon.", d)
    assert any("312.4" in p for p in problems)


def test_verifier_rejects_banned_words():
    d = narrator.build_digest(digest_result())
    for phrase in ["This is guaranteed.", "A sure profit setup.", "The stock will rise.", "The stock is manipulated."]:
        assert narrator.verify_text(phrase, d), phrase


def test_verifier_tolerates_rounding_dates_and_ids():
    d = narrator.build_digest(digest_result())
    assert narrator.verify_text("Close was 240.6 on 2026-12-21 (Dec 21); entry E1 uses the MA20 and MA50.", d) == []


def test_recent_flags_only_window():
    d = narrator.build_digest(digest_result())
    assert d["recent_flag_count"] == 1


# ---- loop

def test_unconfigured_returns_template_no_error(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    monkeypatch.setattr(config, "ROOT", config.ROOT)
    calls = []
    http = make_http(lambda r: calls.append(r) or httpx.Response(200, json=reply(GOOD)))
    n, warn = run(narrator.narrate_ex(digest_result(), http))
    assert calls == []
    assert warn is None
    assert n["model"] is None and n["verified"] is True
    assert any("Thin samples" in c and "delivery" in c for c in n["caveats"])
    assert "240.55" in n["summary"]


def test_good_reply_verified(configured):
    http = make_http(lambda r: httpx.Response(200, json=reply(GOOD)))
    n = run(narrator.narrate(digest_result(), http))
    assert n["verified"] is True and n["model"] == "claude-sonnet-5-5"
    assert n["summary"].startswith("KROSS.NS closed at 240.55")
    assert any("delivery" in c.lower() and "thin" in c.lower() for c in n["caveats"])  # always present


def test_retry_after_invented_number_then_success(configured):
    bad = dict(GOOD, summary="It closed at 240.55 and the target is 411.9.")
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body["messages"][1]["content"])
        return httpx.Response(200, json=reply(bad if len(seen) == 1 else GOOD))

    n, warn = run(narrator.narrate_ex(digest_result(), make_http(handler)))
    assert len(seen) == 2
    assert "rejected" in seen[1] and "411.9" in seen[1]
    assert n["verified"] is True and warn is None


def test_retry_after_banned_word(configured):
    bad = dict(GOOD, summary="This is guaranteed to work at 240.55.")
    seen = []

    def handler(req):
        seen.append(1)
        return httpx.Response(200, json=reply(bad if len(seen) == 1 else GOOD))

    n = run(narrator.narrate(digest_result(), make_http(handler)))
    assert len(seen) == 2 and n["model"] == "claude-sonnet-5-5"


def test_falls_back_after_max_retries(configured):
    bad = dict(GOOD, summary="Target 999.5.")
    seen = []

    def handler(req):
        seen.append(1)
        return httpx.Response(200, json=reply(bad))

    n, warn = run(narrator.narrate_ex(digest_result(), make_http(handler)))
    assert len(seen) == narrator.MAX_RETRIES + 1
    assert n["model"] is None and n["verified"] is True
    assert "999.5" not in json.dumps(n)
    assert warn and "rule-based" in warn


def test_invalid_json_triggers_retry(configured):
    seen = []

    def handler(req):
        seen.append(1)
        return httpx.Response(200, json=reply("not json" if len(seen) == 1 else GOOD))

    n = run(narrator.narrate(digest_result(), make_http(handler)))
    assert len(seen) == 2 and n["model"] == "claude-sonnet-5-5"


def test_ica_401_falls_back_without_leaking_key(configured):
    http = make_http(lambda r: httpx.Response(401, json={"error": {"message": f"bad key {SECRET}"}}))
    n, warn = run(narrator.narrate_ex(digest_result(), http))
    assert n["model"] is None
    assert warn and SECRET not in warn and SECRET not in json.dumps(n)


# ---- ica client

def test_chat_url_normalisation():
    assert ica._chat_url("https://x.io") == "https://x.io/v1/chat/completions"
    assert ica._chat_url("https://x.io/") == "https://x.io/v1/chat/completions"
    assert ica._chat_url("https://x.io/v1") == "https://x.io/v1/chat/completions"
    assert ica._chat_url("https://x.io/v1/chat/completions") == "https://x.io/v1/chat/completions"


def test_chat_sends_bearer_no_temperature(configured):
    captured = {}

    def handler(req):
        captured["auth"] = req.headers["authorization"]
        captured["body"] = json.loads(req.content)
        captured["url"] = str(req.url)
        return httpx.Response(200, json=reply("hi"))

    assert run(ica.chat(make_http(handler), "sys", "user")) == "hi"
    assert captured["auth"] == f"Bearer {SECRET}"
    assert "temperature" not in captured["body"]
    assert captured["url"] == "https://ica.example/v1/chat/completions"


def test_chat_error_mapping_never_leaks(configured):
    for status, body in [(500, {"error": {"message": f"boom {SECRET}", "code": "x"}}), (400, {"error": "bad"}), (502, None)]:
        http = make_http(lambda r, s=status, b=body: httpx.Response(s, json=b) if b else httpx.Response(s, text=f"raw {SECRET}"))
        with pytest.raises(ica.LlmError) as ei:
            run(ica.chat(http, "s", "u"))
        assert SECRET not in str(ei.value)


def test_chat_network_error_and_unconfigured(configured, monkeypatch):
    def boom(req):
        raise httpx.ConnectError(f"cannot connect {SECRET}")

    with pytest.raises(ica.LlmError) as ei:
        run(ica.chat(make_http(boom), "s", "u"))
    assert SECRET not in str(ei.value)
    monkeypatch.delenv("IBM_ICA_API_KEY")
    with pytest.raises(ica.LlmError):
        run(ica.chat(make_http(boom), "s", "u"))
