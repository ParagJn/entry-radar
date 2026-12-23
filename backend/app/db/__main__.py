"""python -m app.db upgrade|current|check"""
from __future__ import annotations

import sys

from sqlalchemy.engine import make_url

from . import current_revision, current_url, head_revision, schema_diff, upgrade


def _safe_url() -> str:
    return make_url(current_url()).render_as_string(hide_password=True)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "upgrade":
        upgrade()
        print(f"Database is at revision {current_revision()} ({_safe_url()})")
        return 0
    if cmd == "current":
        print(f"{current_revision() or '(empty, no migrations applied)'}  head={head_revision()}  {_safe_url()}")
        return 0
    if cmd == "check":
        cur, head = current_revision(), head_revision()
        if cur != head:
            print(f"Database is at {cur}, expected {head}. Run: python -m app.db upgrade", file=sys.stderr)
            return 1
        diff = schema_diff()
        if diff:
            print(f"Database does not match schema.py: {diff}", file=sys.stderr)
            return 1
        print(f"OK: database is at {cur} and matches schema.py")
        return 0
    print("usage: python -m app.db upgrade|current|check", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
