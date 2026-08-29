import sqlite3
from contextlib import contextmanager
from pathlib import Path

from backend import config

DB_FILE = Path(__file__).resolve().parent.parent / config.DB_PATH


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mandate_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                stage TEXT NOT NULL,
                action TEXT NOT NULL,
                reason TEXT NOT NULL,
                amount REAL,
                extra TEXT
            )
        """)
        conn.commit()


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
