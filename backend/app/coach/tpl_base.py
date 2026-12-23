"""Shared pieces for the deterministic templates."""
from __future__ import annotations

from . import GLOSSARY_TERMS


def g(d, *path, default=None):
    cur = d
    for p in path:
        if isinstance(cur, dict):
            cur = cur.get(p)
        elif isinstance(cur, list) and isinstance(p, int) and -len(cur) <= p < len(cur):
            cur = cur[p]
        else:
            return default
        if cur is None:
            return default
    return cur


def note(note_id: str, headline: str, body: str, takeaway: str, numbers=None, story=None, quiz=None, terms=None) -> dict:
    return {
        "id": note_id, "origin": "template", "headline": headline[:90], "body": body,
        "numbers": [n for n in (numbers or []) if n and n.get("value") and n.get("meaning")][:6],
        "story": list(story or []), "takeaway": takeaway,
        "quiz": quiz, "terms": [t for t in dict.fromkeys(terms or []) if t in GLOSSARY_TERMS][:6],
    }


def item(label: str, value: str | None, meaning: str | None) -> dict | None:
    if not value or not meaning:
        return None
    return {"label": label, "value": value, "meaning": meaning}


def quiz(question: str, answer: str) -> dict:
    return {"question": question, "answer": answer}


PRACTICE = "To practise an idea with pretend money, use the Journal tab."
PAST = "A back-test only describes the past; it does not predict what comes next."
