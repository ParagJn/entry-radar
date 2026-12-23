"""Pydantic models for the small endpoints. The analysis result itself is a plain dict (see PLAN.md)."""
from pydantic import BaseModel


class HealthOut(BaseModel):
    ica_configured: bool
    model: str


class ResolveOut(BaseModel):
    input: str
    yahoo_symbol: str


class ErrorOut(BaseModel):
    detail: str
