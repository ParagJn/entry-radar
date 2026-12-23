"""IBM ICA chat-completions gateway client (same style as job-search-app)."""
import json
import re
import ssl

import certifi
import httpx

from .. import config

TIMEOUT = httpx.Timeout(120.0, connect=10.0)


class LlmError(RuntimeError):
    pass


def _chat_url(endpoint: str) -> str:
    base = endpoint.strip().rstrip("/")
    if base.endswith("/v1/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _error_text(resp: httpx.Response) -> str:
    """Short reason from the gateway's parsed error fields (never the raw body, never the key)."""
    parts: list[str] = []
    try:
        body = resp.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        for field in ("code", "type", "message"):
            value = error.get(field)
            if isinstance(value, (str, int)) and str(value).strip():
                parts.append(str(value).strip())
    elif isinstance(error, str):
        parts.append(error.strip())
    elif isinstance(body, dict) and isinstance(body.get("message"), str):
        parts.append(body["message"].strip())
    detail = " - ".join(dict.fromkeys(parts))
    text = " ".join((f"AI gateway HTTP {resp.status_code}" + (f": {detail}" if detail else "")).split())[:300]
    key = config.ica_key()
    return text.replace(key, "***") if key else text


def make_client() -> httpx.AsyncClient:
    verify: ssl.SSLContext | bool
    if config.ica_insecure_tls():
        verify = False
    else:
        verify = ssl.create_default_context(cafile=certifi.where())
    return httpx.AsyncClient(timeout=TIMEOUT, verify=verify)


async def chat(http: httpx.AsyncClient, system: str, user: str, max_tokens: int = 1200) -> str:
    if not config.ica_configured():
        raise LlmError("IBM_ICA_API_KEY is not set in .env")
    payload = {
        "model": config.ica_model(),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": max_tokens,
    }  # no temperature: some Claude models on the gateway reject it with a 400
    headers = {"Authorization": f"Bearer {config.ica_key()}", "Content-Type": "application/json"}
    try:
        resp = await http.post(_chat_url(config.ica_endpoint()), json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise LlmError(f"could not reach the AI gateway ({type(exc).__name__})") from None
    if resp.status_code in (401, 403):
        raise LlmError("the AI gateway rejected the key or model (check IBM_ICA_API_KEY / IBM_ICA_MODEL_ID)")
    if resp.status_code >= 400:
        raise LlmError(_error_text(resp))
    try:
        text = resp.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LlmError("the AI gateway returned an unexpected response") from None
    if isinstance(text, list):
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    return (text or "").strip()


def parse_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply, tolerating code fences."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LlmError("the AI reply was not valid JSON")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        raise LlmError("the AI reply was not valid JSON") from None
    return data if isinstance(data, dict) else {}
