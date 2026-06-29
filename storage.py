"""SQLite persistence for Provenance Guard.

Two tables (see planning.md §7):
  - content    : current state of each submission (one row per content_id)
  - audit_log  : append-only event trail (classifications + appeals)

The schema holds all three signal scores from the start so Milestones 4-5 slot
in without a migration; columns not yet populated are simply NULL.
"""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(__file__), "provenance_guard.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(get_conn()) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS content (
                content_id       TEXT PRIMARY KEY,
                creator_id       TEXT NOT NULL,
                text             TEXT NOT NULL,
                ai_likelihood    REAL,
                confidence       REAL,
                attribution      TEXT,
                llm_score        REAL,
                stylometry_score REAL,
                phrase_score     REAL,
                status           TEXT NOT NULL,
                label            TEXT,
                created_at       TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type       TEXT NOT NULL,
                content_id       TEXT NOT NULL,
                creator_id       TEXT,
                timestamp        TEXT NOT NULL,
                attribution      TEXT,
                ai_likelihood    REAL,
                confidence       REAL,
                llm_score        REAL,
                stylometry_score REAL,
                phrase_score     REAL,
                status           TEXT,
                appeal_reasoning TEXT,
                signals_json     TEXT
            );
            """
        )


def utcnow():
    """ISO-8601 UTC timestamp, e.g. 2026-06-28T14:32:10.123456+00:00."""
    return datetime.now(timezone.utc).isoformat()


# --- content ---------------------------------------------------------------

_CONTENT_COLS = [
    "content_id", "creator_id", "text", "ai_likelihood", "confidence",
    "attribution", "llm_score", "stylometry_score", "phrase_score",
    "status", "label", "created_at",
]


def save_content(record):
    cols = ", ".join(_CONTENT_COLS)
    placeholders = ", ".join("?" for _ in _CONTENT_COLS)
    values = [record.get(c) for c in _CONTENT_COLS]
    with closing(get_conn()) as conn, conn:
        conn.execute(f"INSERT INTO content ({cols}) VALUES ({placeholders})", values)


def get_content(content_id):
    with closing(get_conn()) as conn, conn:
        row = conn.execute(
            "SELECT * FROM content WHERE content_id = ?", (content_id,)
        ).fetchone()
    return dict(row) if row else None


def update_status(content_id, status):
    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            "UPDATE content SET status = ? WHERE content_id = ?",
            (status, content_id),
        )
    return cur.rowcount > 0


# --- audit_log -------------------------------------------------------------

_AUDIT_COLS = [
    "event_type", "content_id", "creator_id", "timestamp", "attribution",
    "ai_likelihood", "confidence", "llm_score", "stylometry_score",
    "phrase_score", "status", "appeal_reasoning", "signals_json",
]


def insert_audit(entry):
    cols = ", ".join(_AUDIT_COLS)
    placeholders = ", ".join("?" for _ in _AUDIT_COLS)
    values = [entry.get(c) for c in _AUDIT_COLS]
    with closing(get_conn()) as conn, conn:
        conn.execute(f"INSERT INTO audit_log ({cols}) VALUES ({placeholders})", values)


def recent_audit(limit=20):
    with closing(get_conn()) as conn, conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]
