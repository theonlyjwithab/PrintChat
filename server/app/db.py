"""SQLite-Zugriff. Fertige Bilder liegen verschlüsselt in `images` und verschwinden
in derselben Transaktion, in der ein Auftrag abgeschlossen wird."""
import sqlite3
import threading
from contextlib import contextmanager

from . import config

# Weckt den Versand der Benachrichtigungen.
changed = threading.Event()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  is_admin INTEGER NOT NULL DEFAULT 0,
  password_hash TEXT,
  invite_hash TEXT UNIQUE,
  invite_expires INTEGER,
  created INTEGER NOT NULL,
  notify_printed INTEGER NOT NULL DEFAULT 1,
  notify_received INTEGER NOT NULL DEFAULT 1,
  notify_printer INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  key_hash TEXT NOT NULL UNIQUE,
  public_key BLOB NOT NULL,
  last_seen INTEGER,
  state TEXT,
  problem TEXT,
  info TEXT NOT NULL DEFAULT '{}',
  blocked TEXT,
  retry_at INTEGER,
  cartridge_start INTEGER,
  update_build INTEGER,
  update_offers INTEGER NOT NULL DEFAULT 0,
  update_error TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  client_ref TEXT NOT NULL,
  state TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  not_before INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL,
  updated INTEGER NOT NULL,
  UNIQUE (sender_id, recipient_id, client_ref)
);
CREATE INDEX IF NOT EXISTS jobs_recipient ON jobs (recipient_id, state, created);
CREATE TABLE IF NOT EXISTS images (
  job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  sealed BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS firmware (
  build INTEGER PRIMARY KEY,
  version TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  signature TEXT NOT NULL,
  public_key TEXT NOT NULL,
  created INTEGER NOT NULL,
  data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subs (
  endpoint TEXT PRIMARY KEY,
  p256dh TEXT NOT NULL,
  auth TEXT NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY,
  endpoint TEXT NOT NULL REFERENCES push_subs(endpoint) ON DELETE CASCADE,
  payload TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  next_try INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL
);
"""


def connect():
    con = sqlite3.connect(config.DATA_DIR / "printchat.db", timeout=15, isolation_level=None,
                          check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    # Gelöschte Inhalte mit Nullen überschreiben, kein WAL mit alten Seiten.
    con.execute("PRAGMA secure_delete = ON")
    return con


def init():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = connect()
    con.execute("PRAGMA journal_mode = DELETE")
    con.executescript(SCHEMA)
    later = {"devices": ("blocked TEXT", "retry_at INTEGER", "cartridge_start INTEGER", "update_build INTEGER",
                         "update_offers INTEGER NOT NULL DEFAULT 0", "update_error TEXT"),
             "users": ("notify_printed INTEGER NOT NULL DEFAULT 1", "notify_printer INTEGER NOT NULL DEFAULT 1",
                       "notify_received INTEGER NOT NULL DEFAULT 1")}
    for table, columns in later.items():  # später dazugekommen
        have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    con.close()


@contextmanager
def tx():
    """Schreibtransaktion: alles oder nichts, immer nur eine gleichzeitig."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
        changed.set()
    finally:
        con.close()


@contextmanager
def read():
    con = connect()
    try:
        yield con
    finally:
        con.close()
