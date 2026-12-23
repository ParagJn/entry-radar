"""Verifier + generation loop + cache + endpoint, all with httpx.MockTransport (no network)."""
import asyncio
import copy
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from coach_fixtures import INJECT, SECRET, analysis_for, lab_for
from app import main
from app.coach import ANALYSIS_IDS, GROUP_A, GROUP_B, LAB_IDS, service
from app.coach import digest as D
from app.coach import templates as T
from app.coach import verify as V
from app.llm import ica


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    service.clear_cache()
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    yield
    service.clear_cache()


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setenv("IBM_ICA_MODEL_ID", "claude-sonnet-5-5")


@pytest.fixture(scope="module")
def a():
    return analysis_for()


@pytest.fixture(scope="module")
def digest(a):
    return D.build("analysis", a)


def run(coro):
    return asyncio.run(coro)


def http_of(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def reply(content):
    return {"choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}}]}


def as_ai(notes: dict, ids) -> dict:
    """Template notes reshaped like an AI reply (they already pass the verifier)."""
    keep = ("headline", "body", "numbers", "story", "takeaway", "quiz", "terms")
    return {"notes": {i: {k: notes[i][k] for k in keep} for i in ids}}


def requested_ids(req) -> list[str]:
    user = json.loads(req.content)["messages"][1]["content"]
    ids = []
    for line in user.splitlines():
        if line.startswith("- "):
            head = line[2:].split(":")[0].split(" ")[0]
            if head in ANALYSIS_IDS or head in LAB_IDS:
                ids.append(head)
        if line.startswith("Glossary names"):
            break
    return ids


def good_handler(digest, kind="analysis", hook=None):
    templ = T.build_all(kind, digest)

    def handler(req):
        ids = requested_ids(req)
        if hook:
            out = hook(req, ids, templ)
            if out is not None:
                return out
        return httpx.Response(200, json=reply(as_ai(templ, ids)))
    return handler


# ----------------------------------------------------------------------------- verifier
def tnote(digest, nid="verdict"):
    return T.build_all("analysis", digest)[nid]


def test_verifier_accepts_template_and_allowed_small(digest):
    n = copy.deepcopy(tnote(digest))
    n["body"] += " A third, or 1/3, is two of three parts left: 2/3."
    assert V.verify_note(n, digest, D.digest_dates(digest)) == []


def test_verifier_rejects_invented_number_banned_and_dates(digest):
    dates = D.digest_dates(digest)
    base = tnote(digest)
    for patch, needle in [
        ({"body": base["body"] + " It could reach 4711.5 soon."}, "4711.5"),
        ({"body": base["body"] + " This is guaranteed."}, "banned"),
        ({"body": base["body"] + " The stock will rise."}, "banned"),
        ({"body": base["body"] + " You should buy it."}, "banned"),
        ({"body": base["body"] + " It happened on 1999-01-02."}, "date"),
        ({"body": base["body"] + " It happened on Feb 29."}, "date"),
        ({"body": base["body"] + " Value is None."}, "None"),
        ({"body": base["body"] + " See <b>this</b>."}, "markup"),
        ({"takeaway": "Try 7777 shares."}, "7777"),
    ]:
        n = {**base, **patch}
        probs = V.verify_note(n, digest, dates)
        assert probs and any(needle in p for p in probs), (needle, probs)


def test_verifier_checks_every_text_field(digest):
    dates = D.digest_dates(digest)
    base = tnote(digest)
    for patch in [{"numbers": [{"label": "x", "value": "9123.4", "meaning": "m"}]},
                  {"numbers": [{"label": "x", "value": "1", "meaning": "it is 8123.4 now"}]},
                  {"quiz": {"question": "Is it 5123.4?", "answer": "a"}}, {"quiz": {"question": "q", "answer": "6123.4"}},
                  {"headline": "Price 3123.4"}]:
        assert V.verify_note({**base, **patch}, digest, dates), patch


def test_coerce_note_schema_problems():
    ok = {"headline": "h", "body": "b", "takeaway": "t", "numbers": [], "story": [], "quiz": None, "terms": ["Support", "Nope"]}
    assert V.coerce_note(ok, "verdict")["terms"] == ["Support"]
    for bad in [None, [], {**ok, "body": ""}, {**ok, "body": 5}, {**ok, "headline": "x" * 200},
                {**ok, "numbers": [{"label": "a"}]}, {**ok, "numbers": [{"label": "a", "value": "1", "meaning": "m"}] * 7},
                {**ok, "story": [{"date": "2026-01-01", "text": "t"}]},  # story on a non-story note
                {**ok, "quiz": "q"}, {**ok, "terms": "x"}]:
        with pytest.raises(V.NoteError):
            V.coerce_note(bad, "verdict")
    story = [{"date": f"2026-01-0{i}", "text": "t"} for i in range(1, 4)]
    assert len(V.coerce_note({**ok, "story": story}, "chart_story")["story"]) == 3
    for bad_story in [story[:2], story[::-1], [{"date": "Jan 1", "text": "t"}] * 3]:
        with pytest.raises(V.NoteError):
            V.coerce_note({**ok, "story": bad_story}, "chart_story")


# ----------------------------------------------------------------------------- generation
def test_unconfigured_all_templates_no_http_call(digest):
    calls = []
    out = run(service.generate("analysis", digest, http_of(lambda r: calls.append(r) or httpx.Response(200, json=reply("{}")))))
    assert calls == []
    assert out["source"] == "template" and out["model"] is None and list(out["notes"]) == ANALYSIS_IDS
    assert out["warnings"] == [service.W_OFF] and out["worked_example"] == digest["worked_example"]
    assert all(n["origin"] == "template" for n in out["notes"].values())


def test_good_ai_reply_accepted_per_group(configured, digest):
    seen = []
    out = run(service.generate("analysis", digest, http_of(good_handler(digest, hook=lambda r, ids, t: seen.append(ids)))))
    assert len(seen) == 2
    assert {tuple(sorted(s)) for s in seen} == {tuple(sorted(GROUP_A)), tuple(sorted(GROUP_B))}
    assert out["source"] == "ai" and out["model"] == "claude-sonnet-5-5" and out["warnings"] == []
    assert all(n["origin"] == "ai" for n in out["notes"].values()) and list(out["notes"]) == ANALYSIS_IDS


def test_invented_number_retries_only_that_note_then_template_and_mixed(configured, digest):
    calls = []

    def hook(req, ids, templ):
        calls.append(ids)
        reply_notes = as_ai(templ, ids)
        if "risk" in ids:
            reply_notes["notes"]["risk"]["body"] += " It may reach 98765.4."
        return httpx.Response(200, json=reply(reply_notes))

    out = run(service.generate("analysis", digest, http_of(good_handler(digest, hook=hook))))
    assert calls.count(["risk"]) == 1  # the retry asked ONLY for the failing note
    assert sum(1 for c in calls if "verdict" in c) == 1  # the good notes were not re-asked
    assert out["notes"]["risk"]["origin"] == "template" and "98765.4" not in json.dumps(out)
    assert out["notes"]["verdict"]["origin"] == "ai"
    assert out["source"] == "mixed" and out["model"] == "claude-sonnet-5-5" and out["warnings"]


def test_retry_succeeds_when_second_reply_is_good(configured, digest):
    n_calls = {"risk": 0}

    def hook(req, ids, templ):
        body = as_ai(templ, ids)
        if "risk" in ids:
            n_calls["risk"] += 1
            if n_calls["risk"] == 1:
                body["notes"]["risk"]["body"] = "This is guaranteed to work."
            else:
                assert "rejected" in json.loads(req.content)["messages"][1]["content"]
        return httpx.Response(200, json=reply(body))

    out = run(service.generate("analysis", digest, http_of(good_handler(digest, hook=hook))))
    assert n_calls["risk"] == 2 and out["source"] == "ai" and out["notes"]["risk"]["origin"] == "ai"


def test_missing_note_and_malformed_note_fall_back_per_note(configured, digest):
    def hook(req, ids, templ):
        body = as_ai(templ, ids)
        if "entries" in ids:
            del body["notes"]["entries"]
            body["notes"]["exits"]["body"] = ""
        return httpx.Response(200, json=reply(body))

    out = run(service.generate("analysis", digest, http_of(good_handler(digest, hook=hook))))
    assert out["notes"]["entries"]["origin"] == "template" and out["notes"]["exits"]["origin"] == "template"
    assert out["notes"]["trade_log"]["origin"] == "ai" and out["source"] == "mixed"


def test_malformed_json_llmerror_and_http_errors_give_templates(configured, digest):
    for h in [lambda r: httpx.Response(200, json=reply("not json at all")),
              lambda r: httpx.Response(500, json={"error": {"message": f"boom {SECRET}"}}),
              lambda r: httpx.Response(401, json={"error": "nope"}),
              lambda r: httpx.Response(200, json={"unexpected": True})]:
        service.clear_cache()
        out = run(service.generate("analysis", digest, http_of(h)))
        assert out["source"] == "template" and out["model"] is None and list(out["notes"]) == ANALYSIS_IDS
        assert out["warnings"] and SECRET not in json.dumps(out)


def test_timeout_path_returns_templates(configured, digest, monkeypatch):
    monkeypatch.setattr(service, "TOTAL_TIMEOUT", 0.05)

    async def slow(*a, **k):
        await asyncio.sleep(5)

    monkeypatch.setattr(ica, "chat", slow)
    out = run(service.generate("analysis", digest, http_of(lambda r: httpx.Response(200))))
    assert out["source"] == "template" and service.W_SLOW in out["warnings"]


def test_cache_hit_avoids_second_call_and_only_ai_is_cached(configured, digest):
    n = {"c": 0}

    def hook(req, ids, templ):
        n["c"] += 1

    http = http_of(good_handler(digest, hook=hook))
    first = run(service.generate("analysis", digest, http))
    assert n["c"] == 2 and first["source"] == "ai"
    again = run(service.generate("analysis", digest, http))
    assert n["c"] == 2 and again["source"] == "ai" and again["notes"] == first["notes"]
    service.clear_cache()
    bad = http_of(lambda r: httpx.Response(500, json={"error": "x"}))
    assert run(service.generate("analysis", digest, bad))["source"] == "template"
    assert len(service._cache) == 0
    assert service.cache_key("analysis", digest, "m1") != service.cache_key("analysis", digest, "m2")


def test_cache_is_lru_32(configured, digest):
    for i in range(40):
        service._cache[str(i)] = {"source": "ai"}
        while len(service._cache) > service.CACHE_SIZE:
            service._cache.popitem(last=False)
    assert len(service._cache) == 32


def test_prompt_has_no_injected_text_and_key_never_sent_in_body(configured, a):
    evil = copy.deepcopy(a)
    evil["meta"]["symbol"] = "AB" + INJECT
    evil["current"]["headline"] = INJECT
    d = D.build("analysis", evil)
    bodies = []
    run(service.generate("analysis", d, http_of(good_handler(d, hook=lambda r, ids, t: bodies.append(r.content.decode())))))
    assert bodies
    for b in bodies:
        assert "ignore previous" not in b and "BUY NOW" not in b and SECRET not in b


def test_lab_single_group(configured, a):
    lab = lab_for(a)
    d = D.build("lab", a, lab, 2)
    seen = []
    out = run(service.generate("lab", d, http_of(good_handler(d, "lab", hook=lambda r, ids, t: seen.append(ids)))))
    assert len(seen) == 1 and set(seen[0]) == set(LAB_IDS)
    assert out["source"] == "ai" and out["worked_example"] is None and list(out["notes"]) == LAB_IDS


# ----------------------------------------------------------------------------- endpoint
@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


def test_endpoint_template_path_analysis_and_lab(client, a):
    r = client.post("/api/coach", json={"kind": "analysis", "analysis": a})
    assert r.status_code == 200
    j = r.json()
    json.dumps(j, allow_nan=False)
    assert j["kind"] == "analysis" and j["source"] == "template" and j["model"] is None
    assert j["generated_for"] == {"symbol": "KROSS.NS", "as_of": a["current"]["date"]}
    assert list(j["notes"]) == ANALYSIS_IDS and j["warnings"] == [service.W_OFF]
    assert j["worked_example"]["budget"] == 30000 and j["worked_example"]["currency"] == "\u20b9"
    for n in j["notes"].values():
        assert set(n) == {"id", "origin", "headline", "body", "numbers", "story", "takeaway", "quiz", "terms"}
    lab = lab_for(a)
    r = client.post("/api/coach", json={"kind": "lab", "analysis": a, "lab": lab, "lab_tries": 4, "level": "beginner"})
    assert r.status_code == 200
    j = r.json()
    assert j["kind"] == "lab" and list(j["notes"]) == LAB_IDS and j["worked_example"] is None
    assert "4 settings" in j["notes"]["lab_real"]["body"]
    assert client.post("/api/coach", json={"kind": "lab", "lab": lab}).status_code == 200


def test_endpoint_ai_path_uses_app_http_client(client, a, configured):
    d = D.build("analysis", a)
    client.app.state.http = http_of(good_handler(d))
    r = client.post("/api/coach", json={"kind": "analysis", "analysis": a})
    assert r.status_code == 200 and r.json()["source"] == "ai" and SECRET not in r.text


def test_endpoint_survives_ai_failure_without_leaking_key(client, a, configured):
    client.app.state.http = http_of(lambda r: httpx.Response(500, json={"error": {"message": f"x {SECRET}"}}))
    r = client.post("/api/coach", json={"kind": "analysis", "analysis": a})
    assert r.status_code == 200 and r.json()["source"] == "template" and SECRET not in r.text


@pytest.mark.parametrize("body,needle", [
    ({"kind": "nope", "analysis": {}}, "kind"),
    ({"analysis": {}}, "kind"),
    ({"kind": "analysis"}, "analysis"),
    ({"kind": "analysis", "analysis": []}, "analysis"),
    ({"kind": "analysis", "analysis": {"series": []}}, "analysis"),
    ({"kind": "lab"}, "lab"),
    ({"kind": "lab", "lab": {"summary": {}}}, "lab"),
    ({"kind": "lab", "lab": {"summary": {}, "equity": []}, "analysis": 5}, "analysis"),
    ({"kind": "analysis", "analysis": {"series": [], "current": {}}, "level": "expert"}, "level"),
    ({"kind": "analysis", "analysis": {"series": [], "current": {}}, "lab_tries": -1}, "tries"),
    ({"kind": "analysis", "analysis": {"series": [], "current": {}}, "lab_tries": "4"}, "tries"),
    ({"kind": "analysis", "analysis": {"series": [], "current": {}}, "lab_tries": True}, "tries"),
])
def test_endpoint_422_plain_sentences(client, body, needle):
    r = client.post("/api/coach", json=body)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, str) and needle in detail.lower() and detail.endswith(".")


def test_endpoint_422_for_bad_json_and_oversize(client):
    r = client.post("/api/coach", content=b"{nope", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"] == "That request was not valid JSON."
    r = client.post("/api/coach", content=b"[1,2]", headers={"content-type": "application/json"})
    assert r.status_code == 422
    big = b'{"kind":"analysis","pad":"' + b"x" * (6 * 1024 * 1024 + 10) + b'"}'
    r = client.post("/api/coach", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 422 and "6 MB" in r.json()["detail"]


def test_endpoint_minimal_valid_analysis_is_200(client):
    r = client.post("/api/coach", json={"kind": "analysis", "analysis": {"series": [], "current": {}}})
    assert r.status_code == 200 and list(r.json()["notes"]) == ANALYSIS_IDS
    text = json.dumps(r.json())
    assert "None" not in text and "NaN" not in text


def test_existing_routes_still_present():
    paths = set(main.app.openapi()["paths"])
    assert {"/api/analyze", "/api/backtest/lab", "/api/coach"} <= paths
