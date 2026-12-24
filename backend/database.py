"""
Dual-backend persistence layer:
- Production (Vercel + Neon Postgres): uses PostgreSQL when DATABASE_URL /
  DATABASE_URL_POOLED / POSTGRES_URL is configured.
- Local dev / tests / ephemeral fallback: uses SQLite, automatically routing
  relative DB paths to the OS temp directory when the deployment filesystem
  is read-only (e.g., Vercel Functions before Neon is connected).
"""
from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from backend import config

logger = logging.getLogger(__name__)

_initialized_targets: set[str] = set()
_init_lock = threading.Lock()


def get_database_url() -> str:
    return (
        os.getenv("DATABASE_URL_POOLED")
        or os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or config.DATABASE_URL
        or ""
    ).strip()


def is_postgres() -> bool:
    return bool(get_database_url())


def resolve_sqlite_path() -> Path:
    raw = os.getenv("DB_PATH", config.DB_PATH).strip() or "mandate_loop.db"
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate

    repo_target = Path(__file__).resolve().parent.parent / candidate
    if config.IS_VERCEL or not os.access(repo_target.parent, os.W_OK):
        return Path(tempfile.gettempdir()) / candidate.name
    return repo_target


DB_FILE = resolve_sqlite_path()


class _PostgresConnAdapter:
    """Thin adapter aligning psycopg3's API with sqlite3's ? placeholder syntax."""

    def __init__(self, conn: Any):
        self._conn = conn

    @staticmethod
    def _adapt(sql: str) -> str:
        return sql.replace("?", "%s")

    def execute(self, sql: str, params: Iterable[Any] = ()):
        return self._conn.execute(self._adapt(sql), tuple(params))

    def executemany(self, sql: str, seq_of_params: Iterable[Iterable[Any]]):
        rows = [tuple(p) for p in seq_of_params]
        if not rows:
            return
        with self._conn.cursor() as cur:
            cur.executemany(self._adapt(sql), rows)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _target_key() -> str:
    if is_postgres():
        return "pg:" + get_database_url()[:32]
    return "sqlite:" + str(resolve_sqlite_path())


@contextmanager
def get_conn():
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row

        raw_conn = psycopg.connect(
            get_database_url(),
            row_factory=dict_row,
            connect_timeout=10,
        )
        adapter = _PostgresConnAdapter(raw_conn)
        try:
            yield adapter
        except Exception:
            adapter.rollback()
            raise
        finally:
            adapter.close()
        return

    db_path = resolve_sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    pg = is_postgres()
    with get_conn() as conn:
        if pg:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id BIGSERIAL PRIMARY KEY,
                    batch_id TEXT,
                    mandate_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount DOUBLE PRECISION,
                    extra TEXT
                )
            """)
            conn.execute("ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS batch_id TEXT")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_mandate ON audit_log (mandate_id, id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_batch ON audit_log (batch_id, id)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS batch_runs (
                    id BIGSERIAL PRIMARY KEY,
                    batch_id TEXT UNIQUE NOT NULL,
                    created_at TEXT NOT NULL,
                    batch_size INTEGER NOT NULL,
                    summary_json TEXT NOT NULL,
                    outcomes_json TEXT NOT NULL
                )
            """)
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT,
                    mandate_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount REAL,
                    extra TEXT
                )
            """)
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(audit_log)").fetchall()
            }
            if "batch_id" not in cols:
                conn.execute("ALTER TABLE audit_log ADD COLUMN batch_id TEXT")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_mandate ON audit_log (mandate_id, id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_batch ON audit_log (batch_id, id)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS batch_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT UNIQUE NOT NULL,
                    created_at TEXT NOT NULL,
                    batch_size INTEGER NOT NULL,
                    summary_json TEXT NOT NULL,
                    outcomes_json TEXT NOT NULL
                )
            """)
        conn.commit()
    _initialized_targets.add(_target_key())


def ensure_initialized() -> None:
    target = _target_key()
    if target in _initialized_targets:
        return
    with _init_lock:
        if target not in _initialized_targets:
            init_db()


def save_batch_run(
    batch_id: str,
    created_at: str,
    batch_size: int,
    summary_json: str,
    outcomes_json: str,
) -> None:
    ensure_initialized()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO batch_runs (batch_id, created_at, batch_size, summary_json, outcomes_json) "
            "VALUES (?, ?, ?, ?, ?)",
            (batch_id, created_at, batch_size, summary_json, outcomes_json),
        )
        conn.commit()


def get_latest_batch_run() -> dict | None:
    ensure_initialized()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT batch_id, created_at, batch_size, summary_json, outcomes_json "
            "FROM batch_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def get_latest_batch_id() -> str | None:
    ensure_initialized()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT batch_id FROM batch_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row["batch_id"] if row else None


def clear_batch_runs() -> None:
    ensure_initialized()
    with get_conn() as conn:
        conn.execute("DELETE FROM batch_runs")
        conn.commit()


def clear_all() -> None:
    ensure_initialized()
    with get_conn() as conn:
        conn.execute("DELETE FROM audit_log")
        conn.execute("DELETE FROM batch_runs")
        conn.commit()


def check_health() -> dict:
    pg = is_postgres()
    durable = pg or not config.IS_VERCEL
    try:
        ensure_initialized()
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
        return {
            "backend": "postgres" if pg else "sqlite",
            "durable": durable,
            "healthy": True,
            "location": "neon_postgres" if pg else str(resolve_sqlite_path().name),
        }
    except Exception as exc:
        logger.exception("Database health check failed")
        return {
            "backend": "postgres" if pg else "sqlite",
            "durable": durable,
            "healthy": False,
            "error": type(exc).__name__,
        }


def get_stats() -> dict:
    ensure_initialized()
    with get_conn() as conn:
        audit_row = conn.execute("SELECT COUNT(*) AS cnt FROM audit_log").fetchone()
        batch_row = conn.execute("SELECT COUNT(*) AS cnt FROM batch_runs").fetchone()
        latest_row = conn.execute(
            "SELECT batch_id, created_at, batch_size FROM batch_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return {
        "audit_log_rows": int(audit_row["cnt"]) if audit_row else 0,
        "batch_runs_count": int(batch_row["cnt"]) if batch_row else 0,
        "latest_batch_id": latest_row["batch_id"] if latest_row else None,
        "latest_batch_at": latest_row["created_at"] if latest_row else None,
        "latest_batch_size": int(latest_row["batch_size"]) if latest_row else None,
    }
