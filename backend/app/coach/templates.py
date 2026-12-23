"""Deterministic notes for every section id, built only from the digest. These are the fallback AND the quality bar."""
from __future__ import annotations

import logging

from . import KIND_ANALYSIS, SECTION_IDS
from . import tpl_analysis, tpl_lab
from .tpl_base import note

log = logging.getLogger("entry_radar")


def _generic(note_id: str) -> dict:
    return note(note_id, "A quick explanation",
                "The numbers next to this note are computed from past prices. Read each one as a fact about the past, not a prediction. "
                "Use the Glossary for any word you do not know.",
                "Numbers describe what already happened.")


def build_all(kind: str, digest: dict) -> dict[str, dict]:
    """Every section id for the kind, always. A bug in one template can never remove or break the others."""
    makers = (tpl_analysis if kind == KIND_ANALYSIS else tpl_lab).builders(digest)
    out: dict[str, dict] = {}
    for nid in SECTION_IDS[kind]:
        try:
            out[nid] = makers[nid]()
        except Exception:  # defensive: the endpoint must never fail for valid input
            log.exception("Coach template %s failed", nid)
            out[nid] = _generic(nid)
    return out
