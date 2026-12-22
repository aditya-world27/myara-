from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


DEFAULT_SETTINGS = {
    "bot_enabled": "0",
    "emergency_stop": "1",
    "outbound_approval": "0",
    "new_contacts_policy": "pending",
}


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS contacts (
                    phone TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending', 'allowed', 'blocked')),
                    first_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    direction TEXT NOT NULL CHECK(direction IN ('inbound', 'outbound')),
                    message_type TEXT NOT NULL,
                    body TEXT NOT NULL DEFAULT '',
                    message_timestamp INTEGER,
                    contact_status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_messages_phone ON messages(phone, created_at DESC);
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))

    def get_or_create_contact(self, phone: str) -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT status FROM contacts WHERE phone = ?", (phone,)).fetchone()
            if row:
                conn.execute("UPDATE contacts SET last_seen = CURRENT_TIMESTAMP WHERE phone = ?", (phone,))
                return str(row["status"])
            policy = conn.execute("SELECT value FROM settings WHERE key='new_contacts_policy'").fetchone()
            status = "blocked" if policy and policy["value"] == "blocked" else "pending"
            conn.execute("INSERT INTO contacts(phone, status) VALUES (?, ?)", (phone, status))
            return status

    def save_message(
        self,
        message_id: str,
        phone: str,
        direction: str,
        message_type: str,
        body: str,
        timestamp: int | None,
        contact_status: str,
    ) -> bool:
        with self.connect() as conn:
            cursor = conn.execute(
                """INSERT OR IGNORE INTO messages
                   (message_id, phone, direction, message_type, body, message_timestamp, contact_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (message_id, phone, direction, message_type, body, timestamp, contact_status),
            )
            return cursor.rowcount == 1

    def list_messages(self, limit: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT message_id, phone, direction, message_type, body,
                          message_timestamp, contact_status, created_at
                   FROM messages ORDER BY id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_contacts(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT phone, status, first_seen, last_seen FROM contacts ORDER BY last_seen DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def set_contact_status(self, phone: str, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO contacts(phone, status) VALUES (?, ?)
                   ON CONFLICT(phone) DO UPDATE SET status=excluded.status, last_seen=CURRENT_TIMESTAMP""",
                (phone, status),
            )

    def get_settings(self) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            result = {row["key"]: row["value"] for row in rows}
        for key in ("bot_enabled", "emergency_stop", "outbound_approval"):
            result[key] = result.get(key, "0") == "1"
        return result

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            messages = conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"]
            inbound = conn.execute("SELECT COUNT(*) AS n FROM messages WHERE direction='inbound'").fetchone()["n"]
            contacts = conn.execute("SELECT COUNT(*) AS n FROM contacts").fetchone()["n"]
            pending = conn.execute("SELECT COUNT(*) AS n FROM contacts WHERE status='pending'").fetchone()["n"]
            blocked = conn.execute("SELECT COUNT(*) AS n FROM contacts WHERE status='blocked'").fetchone()["n"]
        return {
            "total_messages": int(messages),
            "inbound_messages": int(inbound),
            "outbound_messages": int(messages) - int(inbound),
            "contacts": int(contacts),
            "pending_contacts": int(pending),
            "blocked_contacts": int(blocked),
        }
