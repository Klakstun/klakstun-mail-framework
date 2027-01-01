"""Mailbox storage: one ``mails`` table in the same SQLite file as accounts.

Rows are owned by a user and sorted into folders. Incoming mail arrives
through ``POST /inbound`` (called by the Cloudflare Email Worker); outgoing
mail is written by ``POST /send``; drafts stay local until sent.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone

from . import users

_LOCK = users._DB_LOCK

FOLDERS = ("inbox", "sent", "drafts", "spam", "trash")


def init_db() -> None:
    with _LOCK, users._connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                folder TEXT NOT NULL DEFAULT 'inbox',
                sender TEXT NOT NULL DEFAULT '',
                recipients TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                body_html TEXT NOT NULL DEFAULT '',
                is_read INTEGER NOT NULL DEFAULT 0,
                received_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_mails_user_folder "
            "ON mails (user_id, folder, received_at DESC)"
        )
        conn.commit()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "folder": row["folder"],
        "sender": row["sender"],
        "recipients": row["recipients"],
        "subject": row["subject"],
        "body": row["body"],
        "body_html": row["body_html"],
        "is_read": bool(row["is_read"]),
        "received_at": row["received_at"],
    }


def add_mail(
    user_id: int,
    *,
    folder: str = "inbox",
    sender: str = "",
    recipients: str = "",
    subject: str = "",
    body: str = "",
    body_html: str = "",
    received_at: str | None = None,
    is_read: bool = False,
) -> dict:
    if folder not in FOLDERS:
        raise ValueError(f"unknown folder: {folder}")
    stamp = received_at or _now_iso()
    with _LOCK, users._connect() as conn:
        cur = conn.execute(
            "INSERT INTO mails (user_id, folder, sender, recipients, subject, body, "
            "body_html, is_read, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                folder,
                sender,
                recipients,
                subject,
                body,
                body_html,
                1 if is_read else 0,
                stamp,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM mails WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)


def list_mails(user_id: int, folder: str = "inbox", limit: int = 50, offset: int = 0) -> list[dict]:
    with _LOCK, users._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM mails WHERE user_id = ? AND folder = ? "
            "ORDER BY received_at DESC, id DESC LIMIT ? OFFSET ?",
            (user_id, folder, limit, offset),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def get_mail(user_id: int, mail_id: int) -> dict | None:
    with _LOCK, users._connect() as conn:
        row = conn.execute(
            "SELECT * FROM mails WHERE id = ? AND user_id = ?", (mail_id, user_id)
        ).fetchone()
        return _row_to_dict(row) if row else None


def set_read(user_id: int, mail_id: int, is_read: bool) -> bool:
    with _LOCK, users._connect() as conn:
        cur = conn.execute(
            "UPDATE mails SET is_read = ? WHERE id = ? AND user_id = ?",
            (1 if is_read else 0, mail_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0


def move_mail(user_id: int, mail_id: int, folder: str) -> bool:
    if folder not in FOLDERS:
        raise ValueError(f"unknown folder: {folder}")
    with _LOCK, users._connect() as conn:
        cur = conn.execute(
            "UPDATE mails SET folder = ? WHERE id = ? AND user_id = ?",
            (folder, mail_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0


def update_mail(user_id: int, mail_id: int, **fields) -> bool:
    """Update allowed fields on a mail. Returns False if nothing matched."""
    allowed = {"folder", "sender", "recipients", "subject", "body", "body_html", "is_read"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return False
    if "folder" in updates and updates["folder"] not in FOLDERS:
        raise ValueError(f"unknown folder: {updates['folder']}")

    cols = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [mail_id, user_id]
    with _LOCK, users._connect() as conn:
        cur = conn.execute(
            f"UPDATE mails SET {cols} WHERE id = ? AND user_id = ?", values
        )
        conn.commit()
        return cur.rowcount > 0


def search_mails(user_id: int, query: str, limit: int = 50) -> list[dict]:
    """Case-insensitive substring search over subject, sender, recipients, body."""
    q = (query or "").strip()
    if not q:
        return []
    like = f"%{q.lower()}%"
    with _LOCK, users._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM mails WHERE user_id = ? AND ("
            "lower(subject) LIKE ? OR lower(sender) LIKE ? "
            "OR lower(recipients) LIKE ? OR lower(body) LIKE ?) "
            "ORDER BY received_at DESC, id DESC LIMIT ?",
            (user_id, like, like, like, like, min(max(limit, 1), 200)),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def delete_mail(user_id: int, mail_id: int) -> bool:
    with _LOCK, users._connect() as conn:
        cur = conn.execute("DELETE FROM mails WHERE id = ? AND user_id = ?", (mail_id, user_id))
        conn.commit()
        return cur.rowcount > 0


def folder_counts(user_id: int) -> dict[str, int]:
    with _LOCK, users._connect() as conn:
        rows = conn.execute(
            "SELECT folder, COUNT(*) AS n FROM mails WHERE user_id = ? GROUP BY folder",
            (user_id,),
        ).fetchall()
    counts = {name: 0 for name in FOLDERS}
    for row in rows:
        counts[row["folder"]] = row["n"]
    return counts


def unread_count(user_id: int) -> int:
    with _LOCK, users._connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM mails WHERE user_id = ? AND folder = 'inbox' AND is_read = 0",
            (user_id,),
        ).fetchone()
        return int(row["n"]) if row else 0
