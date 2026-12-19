"""SQLite storage for tracked items (food, medicine, personal care...)."""
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    expiry_date TEXT NOT NULL,          -- YYYY-MM-DD
    added_at    TEXT NOT NULL,          -- ISO timestamp, local time
    removed_at  TEXT,                   -- NULL while the item is in the fridge
    removed_reason TEXT,                -- 'used' or 'tossed'
    category    TEXT NOT NULL DEFAULT 'food'  -- food | medicine | personal care | household | other
);
CREATE INDEX IF NOT EXISTS idx_items_active ON items(removed_at, expiry_date);
"""


def init() -> None:
    import os
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(items)")}
        if "category" not in cols:  # databases created before categories existed
            conn.execute("ALTER TABLE items ADD COLUMN category TEXT NOT NULL DEFAULT 'food'")


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(config.TZ).isoformat(timespec="seconds")


def active_items() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE removed_at IS NULL ORDER BY expiry_date, name"
        ).fetchall()
    return [dict(r) for r in rows]


def add_item(name: str, expiry: date, category: str = "food") -> dict:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO items (name, expiry_date, added_at, category) VALUES (?, ?, ?, ?)",
            (name.strip(), expiry.isoformat(), _now(), category),
        )
        row = conn.execute("SELECT * FROM items WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def update_item(item_id: int, name: str, expiry: date, category: str = "food") -> dict | None:
    with connect() as conn:
        conn.execute(
            "UPDATE items SET name = ?, expiry_date = ?, category = ? WHERE id = ?",
            (name.strip(), expiry.isoformat(), category, item_id),
        )
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return dict(row) if row else None


def remove_item(item_id: int, reason: str) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE items SET removed_at = ?, removed_reason = ? WHERE id = ? AND removed_at IS NULL",
            (_now(), reason, item_id),
        )
    return cur.rowcount > 0


def undo_remove(item_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE items SET removed_at = NULL, removed_reason = NULL WHERE id = ?",
            (item_id,),
        )
    return cur.rowcount > 0
