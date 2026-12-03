from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        '''
        CREATE TABLE IF NOT EXISTS boards (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          active TEXT NOT NULL DEFAULT '否'
        );
        CREATE TABLE IF NOT EXISTS probes (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          name TEXT NOT NULL,
          celsius REAL NOT NULL,
          alive TEXT NOT NULL DEFAULT '是',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tier_state (
          board_id INTEGER PRIMARY KEY,
          tier TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS budget (
          board_id INTEGER PRIMARY KEY,
          points_left INTEGER NOT NULL,
          points_cap INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cool_state (
          board_id INTEGER PRIMARY KEY,
          remain_sec INTEGER NOT NULL,
          forced TEXT NOT NULL DEFAULT '否',
          fan TEXT NOT NULL DEFAULT '怠速'
        );
        CREATE TABLE IF NOT EXISTS rules (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          up_celsius REAL NOT NULL,
          down_celsius REAL NOT NULL,
          cool_seconds INTEGER NOT NULL,
          write_cost INTEGER NOT NULL,
          frozen TEXT NOT NULL DEFAULT '否',
          half_listen TEXT NOT NULL DEFAULT '起档'
        );
        CREATE TABLE IF NOT EXISTS write_log (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          result TEXT NOT NULL,
          tier_seen TEXT NOT NULL,
          budget_after INTEGER,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS load_log (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          action TEXT NOT NULL,
          delta_c REAL NOT NULL,
          result TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inflight (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          state TEXT NOT NULL,
          tier_at_start TEXT NOT NULL,
          at TEXT NOT NULL,
          listen TEXT NOT NULL DEFAULT '起档',
          payload_len INTEGER NOT NULL DEFAULT 0,
          tier_mid TEXT NOT NULL DEFAULT '',
          tier_at_settle TEXT NOT NULL DEFAULT '',
          budget_before INTEGER,
          budget_after INTEGER,
          landed_sample TEXT NOT NULL DEFAULT '',
          cost INTEGER NOT NULL DEFAULT 0,
          detail TEXT NOT NULL DEFAULT '',
          scenario TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS half_ledger (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          inflight_id INTEGER NOT NULL,
          scenario TEXT NOT NULL DEFAULT '',
          payload TEXT NOT NULL,
          payload_len INTEGER NOT NULL DEFAULT 0,
          listen TEXT NOT NULL,
          tier_at_start TEXT NOT NULL,
          tier_mid TEXT NOT NULL DEFAULT '',
          tier_at_settle TEXT NOT NULL DEFAULT '',
          outcome TEXT NOT NULL,
          landing_sample TEXT NOT NULL DEFAULT '',
          budget_before INTEGER,
          budget_after INTEGER,
          cost INTEGER NOT NULL DEFAULT 0,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS store_kv (
          board_id INTEGER NOT NULL,
          key TEXT NOT NULL,
          value TEXT NOT NULL,
          PRIMARY KEY(board_id, key)
        );
        '''
    )
    # 旧库原地补列：半烫收口需要起档名、中途档名、收口档名、落点原文与预算拓印。
    _ensure_columns(conn)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    additions = {
        "rules": [
            ("half_listen", "TEXT NOT NULL DEFAULT '起档'"),
        ],
        "inflight": [
            ("listen", "TEXT NOT NULL DEFAULT '起档'"),
            ("payload_len", "INTEGER NOT NULL DEFAULT 0"),
            ("tier_mid", "TEXT NOT NULL DEFAULT ''"),
            ("tier_at_settle", "TEXT NOT NULL DEFAULT ''"),
            ("budget_before", "INTEGER"),
            ("budget_after", "INTEGER"),
            ("landed_sample", "TEXT NOT NULL DEFAULT ''"),
            ("cost", "INTEGER NOT NULL DEFAULT 0"),
            ("detail", "TEXT NOT NULL DEFAULT ''"),
            ("scenario", "TEXT NOT NULL DEFAULT ''"),
        ],
    }
    for table, cols in additions.items():
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, decl in cols:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
