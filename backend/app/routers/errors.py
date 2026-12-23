"""Plain-English error bodies: every error is {"detail": "<one sentence>"}."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

_NAMES = {
    "entry_price": "entry price", "stop_price": "stop price", "target_price": "target price",
    "exit_price": "exit price", "entry_date": "entry date", "exit_date": "exit date", "exit_reason": "exit reason",
    "quantity": "quantity", "symbol": "symbol", "note": "note", "notes": "notes", "limit": "limit",
}


def friendly_message(errors: list[dict]) -> str:
    if not errors:
        return "Something in that request does not look right."
    e = errors[0]
    loc = [p for p in e.get("loc", ()) if p not in ("body", "query", "path")]
    field = str(loc[-1]) if loc else ""
    name = _NAMES.get(field, field.replace("_", " "))
    kind, msg = e.get("type", ""), str(e.get("msg", ""))
    if kind == "value_error":  # our own validators already wrote a plain sentence
        return msg.removeprefix("Value error, ")
    if kind == "missing":
        return f"Please fill in the {name}."
    if kind.startswith("date") or "date" in kind:
        return f"The {name} should be a date like 2026-12-21."
    if kind in ("float_parsing", "int_parsing", "float_type", "int_type"):
        return f"The {name} should be a number."
    if kind in ("greater_than_equal", "less_than_equal", "greater_than", "less_than"):
        return f"The {name} is out of range."
    if kind in ("json_invalid", "model_attributes_type", "model_type"):
        return "That request was not valid JSON."
    return f"Please check the {name}." if name else "Something in that request does not look right."


def install(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": friendly_message(list(exc.errors()))})
