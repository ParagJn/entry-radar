"""FastAPI dependencies shared by the routers."""
from __future__ import annotations

from typing import Annotated, Iterator

from fastapi import Depends
from sqlalchemy import Connection

from .db import connection

LOCAL_OWNER = "local"


def current_owner() -> str:
    """Who is asking. Always the single local user today; when login arrives, only this function changes."""
    return LOCAL_OWNER


def get_conn() -> Iterator[Connection]:
    """One database transaction per request: commit on success, roll back if the request errors."""
    with connection() as conn:
        yield conn


# scope="function" makes FastAPI commit before the response is sent, so a follow-up request always sees the write.
Conn = Annotated[Connection, Depends(get_conn, scope="function")]
Owner = Annotated[str, Depends(current_owner)]
