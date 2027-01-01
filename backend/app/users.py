"""User account storage backed by SQLite.

Accounts are stored in a local SQLite database file. The path comes from
``DATABASE_PATH`` (defaults to ``mail.db`` next to the app), so the
database never lives inside the source tree by accident.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

_DB_LOCK = threading.Lock()

# Session lifetime. Override with SESSION_TTL_SECONDS (e.g. 3600 for one hour).
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60
# How often an active session's last_used_at is refreshed (seconds).
SESSION_TOUCH_INTERVAL = 5 * 60

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _now_iso_add(seconds: int) -> str:
    return (_now() + timedelta(seconds=seconds)).isoformat()


def _session_ttl() -> int:
    raw = os.getenv("SESSION_TTL_SECONDS", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return SESSION_TTL_SECONDS
    return max(60, value)



DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "mail.db"


def _db_path() -> Path:
    raw = os.getenv("DATABASE_PATH", "").strip()
    return Path(raw) if raw else DEFAULT_DB_PATH


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create the schema if it does not exist yet."""
    with _DB_LOCK, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_used_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        )
        _migrate_sessions(conn)
        conn.commit()


def _migrate_sessions(conn: sqlite3.Connection) -> None:
    """Add columns that older session tables are missing."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
    if "expires_at" not in columns:
        conn.execute("ALTER TABLE sessions ADD COLUMN expires_at TEXT")
        conn.execute(
            "UPDATE sessions SET expires_at = ? WHERE expires_at IS NULL",
            (_now_iso_add(SESSION_TTL_SECONDS),),
        )
    if "last_used_at" not in columns:
        conn.execute("ALTER TABLE sessions ADD COLUMN last_used_at TEXT")


@dataclass(frozen=True)
class User:
    id: int
    username: str
    email: str
    created_at: str


def _row_to_user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        email=row["email"],
        created_at=row["created_at"],
    )


def get_user_by_username(username: str) -> sqlite3.Row | None:
    with _DB_LOCK, _connect() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()


def get_user_by_email(email: str) -> sqlite3.Row | None:
    with _DB_LOCK, _connect() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()


def create_user(username: str, email: str, password_hash: str) -> User:
    now = datetime.now(timezone.utc).isoformat()
    with _DB_LOCK, _connect() as conn:
        try:
            conn.execute(
                "INSERT INTO users (username, email, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (username, email, password_hash, now),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError("username or email already exists") from None
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        return _row_to_user(row)


def create_session(user_id: int, token: str) -> None:
    now = _now_iso()
    with _DB_LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at, last_used_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (token, user_id, now, _now_iso_add(_session_ttl()), now),
        )
        conn.commit()


def get_user_by_token(token: str) -> sqlite3.Row | None:
    """Return the user for a live session token, or None if missing/expired."""
    now = _now()
    with _DB_LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT u.*, s.expires_at, s.last_used_at FROM users u "
            "JOIN sessions s ON s.user_id = u.id WHERE s.token = ?",
            (token,),
        ).fetchone()
        if row is None:
            return None

        expires_at = row["expires_at"]
        if expires_at is None:
            conn.execute(
                "UPDATE sessions SET expires_at = ? WHERE token = ?",
                (_now_iso_add(_session_ttl()), token),
            )
            conn.commit()
        else:
            try:
                expired = datetime.fromisoformat(expires_at) <= now
            except ValueError:
                expired = True
            if expired:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None

        last_used = row["last_used_at"]
        if last_used is None or (now - datetime.fromisoformat(last_used)).total_seconds() >= SESSION_TOUCH_INTERVAL:
            conn.execute(
                "UPDATE sessions SET last_used_at = ? WHERE token = ?",
                (now.isoformat(), token),
            )
            conn.commit()

        return row


def purge_expired_sessions() -> int:
    """Delete sessions past their expiry; returns the number removed."""
    with _DB_LOCK, _connect() as conn:
        cur = conn.execute(
            "DELETE FROM sessions WHERE expires_at IS NOT NULL AND expires_at <= ?",
            (_now_iso(),),
        )
        conn.commit()
        return cur.rowcount


def delete_session(token: str) -> None:
    with _DB_LOCK, _connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()


def public_user(row: sqlite3.Row) -> dict:
    """Shape a DB row into the public JSON representation."""
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "created_at": row["created_at"],
    }
