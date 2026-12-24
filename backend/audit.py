"""
Immutable append-only audit logger with concurrency-safe request buffering.

Uses contextvars.ContextVar so concurrent requests under Fluid Compute /
uvicorn never share or corrupt pending audit buffers.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

from backend import database

_batch_buffer: ContextVar[list[tuple] | None] = ContextVar("_batch_buffer", default=None)
_batch_id_ctx: ContextVar[str | None] = ContextVar("_batch_id_ctx", default=None)


@contextmanager
def batch_audit_context(batch_id: str | None = None):
    """Context manager: buffer all log() calls in this execution context and flush once on exit."""
    buf: list[tuple] = []
    buf_token = _batch_buffer.set(buf)
    bid_token = _batch_id_ctx.set(batch_id)
    try:
        yield
        _flush(buf)
    finally:
        _batch_buffer.reset(buf_token)
        _batch_id_ctx.reset(bid_token)


def _flush(buf: list[tuple]) -> None:
    if not buf:
        return
    database.ensure_initialized()
    with database.get_conn() as conn:
        conn.executemany(
            "INSERT INTO audit_log (batch_id, mandate_id, timestamp, stage, action, reason, amount, extra) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            buf,
        )
        conn.commit()
    buf.clear()


def log(
    mandate_id: str,
    stage: str,
    action: str,
    reason: str,
    amount: float = None,
    extra: dict = None,
):
    """Append one row to the audit trail. Never update or delete."""
    row = (
        _batch_id_ctx.get(),
        mandate_id,
        datetime.now(timezone.utc).isoformat(),
        stage,
        action,
        reason,
        amount,
        json.dumps(extra or {}),
    )
    buf = _batch_buffer.get()
    if buf is not None:
        buf.append(row)
        return

    database.ensure_initialized()
    with database.get_conn() as conn:
        conn.execute(
            "INSERT INTO audit_log (batch_id, mandate_id, timestamp, stage, action, reason, amount, extra) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            row,
        )
        conn.commit()


def get_trail(
    mandate_id: str | None = None,
    batch_id: str | None = None,
    stage: str | None = None,
    limit: int = 1000,
    offset: int = 0,
) -> list[dict]:
    database.ensure_initialized()
    safe_limit = max(1, min(limit, 5000))
    safe_offset = max(0, offset)

    clauses: list[str] = []
    params: list = []

    if mandate_id:
        clauses.append("mandate_id = ?")
        params.append(mandate_id)
    if batch_id and batch_id != "all":
        clauses.append("batch_id = ?")
        params.append(batch_id)
    if stage:
        clauses.append("stage = ?")
        params.append(stage)

    where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    sql = (
        f"SELECT id, batch_id, mandate_id, timestamp, stage, action, reason, amount, extra "
        f"FROM audit_log {where_sql}ORDER BY id ASC LIMIT ? OFFSET ?"
    )
    params.extend([safe_limit, safe_offset])

    with database.get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def clear() -> None:
    database.ensure_initialized()
    with database.get_conn() as conn:
        conn.execute("DELETE FROM audit_log")
        conn.commit()
