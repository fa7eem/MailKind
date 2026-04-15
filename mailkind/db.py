"""SQLite storage. Zero-config: one file on disk, no server."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  message_id   TEXT,
  uid          INTEGER,
  folder       TEXT NOT NULL,
  direction    TEXT NOT NULL CHECK (direction IN ('in','out')),
  from_addr    TEXT,
  from_name    TEXT,
  to_addrs     TEXT,          -- JSON array
  subject      TEXT,
  body         TEXT,
  sent_at      TEXT NOT NULL, -- ISO-8601 UTC
  category     TEXT,
  confidence   REAL,
  starred      INTEGER NOT NULL DEFAULT 0,
  archived     INTEGER NOT NULL DEFAULT 0,
  raw_headers  TEXT            -- JSON
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_msgid
  ON messages (message_id) WHERE message_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_messages_category ON messages (category);
CREATE INDEX IF NOT EXISTS idx_messages_sent     ON messages (sent_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_from     ON messages (from_addr);
CREATE INDEX IF NOT EXISTS idx_messages_folder_dir ON messages (folder, direction);

CREATE TABLE IF NOT EXISTS senders (
  email           TEXT PRIMARY KEY,
  display_name    TEXT,
  first_seen_at   TEXT,
  last_seen_at    TEXT,
  message_count   INTEGER DEFAULT 0,
  reply_count     INTEGER DEFAULT 0,   -- we've replied this many times → likely important
  notes           TEXT
);

CREATE TABLE IF NOT EXISTS imap_state (
  folder       TEXT PRIMARY KEY,
  last_uid     INTEGER NOT NULL DEFAULT 0,
  last_synced  TEXT
);
"""


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as con:
        con.executescript(SCHEMA)


@contextmanager
def connect(path: Path):
    con = sqlite3.connect(path, isolation_level=None)  # autocommit
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    try:
        yield con
    finally:
        con.close()


# ── Helpers used by sync / classify / web ──────────────────────

def insert_message(cur, *, direction, from_addr, from_name, to_addrs,
                   subject, body, sent_at, message_id=None, uid=None,
                   folder="INBOX", category=None, confidence=None,
                   raw_headers=None) -> int:
    cur.execute(
        """INSERT INTO messages
           (message_id, uid, folder, direction, from_addr, from_name,
            to_addrs, subject, body, sent_at, category, confidence, raw_headers)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (message_id) DO NOTHING""",
        (message_id, uid, folder, direction, from_addr, from_name,
         json.dumps(to_addrs or []), subject, body, sent_at,
         category, confidence,
         json.dumps(raw_headers or {})),
    )
    return cur.lastrowid or 0


def upsert_sender(cur, email: str, display_name: str, when_iso: str,
                  is_out: bool = False) -> None:
    cur.execute(
        """INSERT INTO senders (email, display_name, first_seen_at,
                                last_seen_at, message_count, reply_count)
           VALUES (?, ?, ?, ?, 1, ?)
           ON CONFLICT (email) DO UPDATE SET
             display_name  = COALESCE(excluded.display_name, senders.display_name),
             last_seen_at  = MAX(senders.last_seen_at, excluded.last_seen_at),
             message_count = senders.message_count + 1,
             reply_count   = senders.reply_count + ?""",
        (email, display_name, when_iso, when_iso, 1 if is_out else 0,
         1 if is_out else 0),
    )


def get_imap_last_uid(cur, folder: str) -> int:
    row = cur.execute(
        "SELECT last_uid FROM imap_state WHERE folder = ?", (folder,)
    ).fetchone()
    return row["last_uid"] if row else 0


def set_imap_last_uid(cur, folder: str, last_uid: int) -> None:
    cur.execute(
        """INSERT INTO imap_state (folder, last_uid, last_synced)
           VALUES (?, ?, datetime('now'))
           ON CONFLICT (folder) DO UPDATE SET
             last_uid = excluded.last_uid,
             last_synced = excluded.last_synced""",
        (folder, last_uid),
    )
