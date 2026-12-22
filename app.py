"""MAYRA WhatsApp webhook foundation.

Safe defaults: bot replies are not implemented/enabled in this phase. Incoming
webhooks are verified, deduplicated, classified, and stored for the control panel.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request

from database import Database

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mayra.whatsapp")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _is_group_message(message: dict[str, Any]) -> bool:
    """Reject group-context events; private chats only."""
    if message.get("group_id"):
        return True
    sender = str(message.get("from", "")).strip().lower()
    return sender.endswith("@g.us") or sender.startswith("group:")


def _extract_body(message: dict[str, Any]) -> str:
    kind = message.get("type")
    if kind == "text":
        return str((message.get("text") or {}).get("body", ""))
    if kind == "button":
        return str((message.get("button") or {}).get("text", ""))
    if kind == "interactive":
        interactive = message.get("interactive") or {}
        button = interactive.get("button_reply") or {}
        list_reply = interactive.get("list_reply") or {}
        return str(button.get("title") or list_reply.get("title") or "")
    return ""


def verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    if not app_secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        VERIFY_TOKEN=os.getenv("VERIFY_TOKEN", ""),
        APP_SECRET=os.getenv("APP_SECRET", ""),
        ADMIN_API_KEY=os.getenv("ADMIN_API_KEY", ""),
        DATABASE_PATH=os.getenv("DATABASE_PATH", str(Path(__file__).parent / "data" / "mayra.sqlite3")),
    )
    if test_config:
        app.config.update(test_config)

    db = Database(app.config["DATABASE_PATH"])
    db.initialize()
    app.extensions["mayra_db"] = db

    @app.get("/")
    def home():
        return "MAYRA WhatsApp service is running", 200

    @app.get("/health")
    def health():
        return jsonify({"ok": True, "service": "mayra-whatsapp", "phase": "webhook-foundation"}), 200

    @app.get("/webhook")
    def verify_webhook():
        verify_token = app.config.get("VERIFY_TOKEN", "")
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge", "")
        if verify_token and mode == "subscribe" and hmac.compare_digest(token or "", verify_token):
            return challenge, 200, {"Content-Type": "text/plain; charset=utf-8"}
        return "Forbidden", 403

    @app.post("/webhook")
    def receive_webhook():
        raw_body = request.get_data(cache=True)
        if not verify_meta_signature(
            raw_body,
            request.headers.get("X-Hub-Signature-256"),
            app.config.get("APP_SECRET", ""),
        ):
            logger.warning("Rejected webhook: invalid/missing Meta signature")
            return "Forbidden", 403

        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            return "Bad Request", 400

        saved = 0
        ignored_groups = 0
        for entry in payload.get("entry", []) or []:
            for change in entry.get("changes", []) or []:
                value = change.get("value") or {}
                for message in value.get("messages", []) or []:
                    if not isinstance(message, dict):
                        continue
                    if _is_group_message(message):
                        ignored_groups += 1
                        continue

                    sender = str(message.get("from", "")).strip()
                    message_id = str(message.get("id", "")).strip()
                    if not sender or not message_id:
                        continue

                    kind = str(message.get("type", "unknown"))
                    body = _extract_body(message)
                    timestamp = message.get("timestamp")
                    try:
                        timestamp = int(timestamp) if timestamp is not None else None
                    except (TypeError, ValueError):
                        timestamp = None

                    contact_status = db.get_or_create_contact(sender)
                    inserted = db.save_message(
                        message_id=message_id,
                        phone=sender,
                        direction="inbound",
                        message_type=kind,
                        body=body,
                        timestamp=timestamp,
                        contact_status=contact_status,
                    )
                    if inserted:
                        saved += 1

        # Acknowledge valid webhook notifications quickly. Meta retries failed
        # deliveries, so message IDs are unique in SQLite for deduplication.
        logger.info("Webhook accepted: saved=%s ignored_groups=%s", saved, ignored_groups)
        return "OK", 200

    def require_admin():
        expected = app.config.get("ADMIN_API_KEY", "")
        auth = request.headers.get("Authorization", "")
        supplied = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
        if not expected:
            return jsonify({"error": "Admin API is not configured. Set ADMIN_API_KEY."}), 503
        if not supplied or not hmac.compare_digest(supplied, expected):
            return jsonify({"error": "Unauthorized"}), 401
        return None

    @app.get("/api/admin/status")
    def admin_status():
        denied = require_admin()
        if denied:
            return denied
        settings = db.get_settings()
        counts = db.get_counts()
        return jsonify({
            "service": "mayra-whatsapp",
            "phase": "webhook-foundation",
            "controls": settings,
            "counts": counts,
            "meta_configured": bool(app.config.get("VERIFY_TOKEN") and app.config.get("APP_SECRET")),
            "replies_implemented": False,
        })

    @app.get("/api/admin/messages")
    def admin_messages():
        denied = require_admin()
        if denied:
            return denied
        try:
            limit = max(1, min(int(request.args.get("limit", "50")), 200))
        except ValueError:
            limit = 50
        return jsonify({"messages": db.list_messages(limit)})

    @app.get("/api/admin/contacts")
    def admin_contacts():
        denied = require_admin()
        if denied:
            return denied
        return jsonify({"contacts": db.list_contacts()})

    @app.post("/api/admin/contacts/<phone>")
    def update_contact(phone: str):
        denied = require_admin()
        if denied:
            return denied
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        if status not in {"pending", "allowed", "blocked"}:
            return jsonify({"error": "status must be pending, allowed, or blocked"}), 400
        db.set_contact_status(phone, status)
        return jsonify({"ok": True, "phone": phone, "status": status})

    @app.post("/api/admin/control")
    def update_controls():
        denied = require_admin()
        if denied:
            return denied
        data = request.get_json(silent=True) or {}
        allowed = {"bot_enabled", "emergency_stop", "outbound_approval", "new_contacts_policy"}
        unknown = set(data) - allowed
        if unknown:
            return jsonify({"error": "Unknown control(s)", "fields": sorted(unknown)}), 400
        for key, value in data.items():
            if key == "new_contacts_policy":
                if value not in {"pending", "blocked"}:
                    return jsonify({"error": "new_contacts_policy must be pending or blocked"}), 400
                db.set_setting(key, value)
            else:
                if not isinstance(value, bool):
                    return jsonify({"error": f"{key} must be a boolean"}), 400
                db.set_setting(key, "1" if value else "0")
        return jsonify({"ok": True, "controls": db.get_settings()})

    return app


app = create_app()

if __name__ == "__main__":
    # Local development only. Render uses Gunicorn via Procfile.
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")), debug=False)
