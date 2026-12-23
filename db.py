import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

_path = "data.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscribers (
  chat_id       TEXT PRIMARY KEY,
  name          TEXT NOT NULL DEFAULT '',
  subscriptions TEXT NOT NULL DEFAULT '[]',
  updated_at    TEXT NOT NULL,
  mode          TEXT NOT NULL DEFAULT 'instant'
);
CREATE TABLE IF NOT EXISTS bookmarks (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id    TEXT NOT NULL,
  title      TEXT NOT NULL,
  link       TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (chat_id, link)
);
CREATE TABLE IF NOT EXISTS notices (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  category   TEXT NOT NULL,
  article_id TEXT NOT NULL,
  title      TEXT NOT NULL,
  link       TEXT NOT NULL,
  UNIQUE (category, article_id)
);
CREATE TABLE IF NOT EXISTS digest_queue (
  chat_id   TEXT NOT NULL,
  notice_id INTEGER NOT NULL,
  UNIQUE (chat_id, notice_id)
);
"""

MODES = ("instant", "daily")


def _now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect():
    # One short-lived connection per call: the crawl thread, polling thread and API never share one.
    # Closed even when a query raises, so a failing disk cannot leak open file handles.
    conn = sqlite3.connect(_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:  # commit on success, roll back on error
            yield conn
    finally:
        conn.close()


def init_db(path):
    global _path
    _path = path
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        # Databases created before /mode existed lack the column; CREATE TABLE IF NOT EXISTS does not add it.
        if "mode" not in [r["name"] for r in conn.execute("PRAGMA table_info(subscribers)")]:
            conn.execute("ALTER TABLE subscribers ADD COLUMN mode TEXT NOT NULL DEFAULT 'instant'")


def list_subscribers():
    with _connect() as conn:
        rows = conn.execute("SELECT chat_id, name, subscriptions, mode FROM subscribers").fetchall()
    return [
        {"chat_id": r["chat_id"], "name": r["name"], "subscriptions": json.loads(r["subscriptions"]), "mode": r["mode"]}
        for r in rows
    ]


def get_mode(chat_id):
    """Return the subscriber's alert mode, or None if they have not picked any board yet."""
    with _connect() as conn:
        row = conn.execute("SELECT mode FROM subscribers WHERE chat_id = ?", (chat_id,)).fetchone()
    return row["mode"] if row else None


def set_mode(chat_id, mode):
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    with _connect() as conn:
        cur = conn.execute("UPDATE subscribers SET mode = ?, updated_at = ? WHERE chat_id = ?", (mode, _now(), chat_id))
    return cur.rowcount == 1


def queue_digest(chat_id, notice_id):
    with _connect() as conn:
        conn.execute("INSERT OR IGNORE INTO digest_queue (chat_id, notice_id) VALUES (?, ?)", (chat_id, notice_id))


def list_digests():
    """Queued notices per chat, in the order they were queued."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT q.chat_id, n.id AS notice_id, n.category, n.title, n.link "
            "FROM digest_queue q JOIN notices n ON n.id = q.notice_id ORDER BY q.rowid"
        ).fetchall()
    digests = {}
    for r in rows:
        digests.setdefault(r["chat_id"], []).append(
            {"notice_id": r["notice_id"], "category": r["category"], "title": r["title"], "link": r["link"]}
        )
    return digests


def clear_digest(chat_id, notice_ids):
    # Delete only what was sent, so a notice queued while the digest was going out waits for the next one.
    with _connect() as conn:
        conn.executemany(
            "DELETE FROM digest_queue WHERE chat_id = ? AND notice_id = ?", [(chat_id, n) for n in notice_ids]
        )


def get_subscriptions(chat_id):
    with _connect() as conn:
        row = conn.execute("SELECT subscriptions FROM subscribers WHERE chat_id = ?", (chat_id,)).fetchone()
    return json.loads(row["subscriptions"]) if row else []


def set_subscriptions(chat_id, name, categories):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO subscribers (chat_id, name, subscriptions, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET name = excluded.name, "
            "subscriptions = excluded.subscriptions, updated_at = excluded.updated_at",
            (chat_id, name, json.dumps(categories), _now()),
        )


def list_bookmarks(chat_id):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, title, link, created_at FROM bookmarks WHERE chat_id = ? ORDER BY created_at DESC, id DESC",
            (chat_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_bookmark(chat_id, title, link):
    with _connect() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO bookmarks (chat_id, title, link, created_at) VALUES (?, ?, ?, ?)",
            (chat_id, title, link, _now()),
        )
    return cur.rowcount == 1


def delete_bookmark(chat_id, bookmark_id):
    with _connect() as conn:
        cur = conn.execute("DELETE FROM bookmarks WHERE id = ? AND chat_id = ?", (bookmark_id, chat_id))
    return cur.rowcount == 1


def remember_notice(category, article_id, title, link):
    with _connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO notices (category, article_id, title, link) VALUES (?, ?, ?, ?)",
            (category, str(article_id), title, link),
        )
        row = conn.execute(
            "SELECT id FROM notices WHERE category = ? AND article_id = ?", (category, str(article_id))
        ).fetchone()
    return row["id"]


def parse_id(text):
    # ASCII digits only and short enough for SQLite INTEGER; str.isdigit() also accepts "²".
    return int(text) if re.fullmatch(r"[0-9]{1,18}", text or "") else None


def parse_bookmark_data(data):
    prefix, _, value = (data or "").partition(":")
    return parse_id(value) if prefix == "bm" else None


def bookmark_notice(chat_id, notice_id):
    with _connect() as conn:
        notice = conn.execute("SELECT title, link FROM notices WHERE id = ?", (notice_id,)).fetchone()
    if notice is None:
        return "missing"
    return "added" if add_bookmark(chat_id, notice["title"], notice["link"]) else "exists"


def count_rows():
    with _connect() as conn:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("subscribers", "bookmarks")}
    return counts


def delete_user(chat_id):
    """Remove everything stored for a chat (subscription, scraps, queued digest). Return True if anything existed."""
    with _connect() as conn:
        removed = sum(
            conn.execute(f"DELETE FROM {table} WHERE chat_id = ?", (chat_id,)).rowcount
            for table in ("subscribers", "bookmarks", "digest_queue")
        )
    return removed > 0
