import hashlib
import hmac
import json

from app import create_app


def signed(payload: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def make_client(tmp_path):
    secret = "unit-test-secret"
    app = create_app({
        "TESTING": True,
        "VERIFY_TOKEN": "verify-test",
        "APP_SECRET": secret,
        "ADMIN_API_KEY": "admin-test-key",
        "DATABASE_PATH": str(tmp_path / "test.sqlite3"),
    })
    return app.test_client(), secret


def test_health(tmp_path):
    client, _ = make_client(tmp_path)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_meta_get_verification(tmp_path):
    client, _ = make_client(tmp_path)
    response = client.get(
        "/webhook?hub.mode=subscribe&hub.verify_token=verify-test&hub.challenge=abc123"
    )
    assert response.status_code == 200
    assert response.text == "abc123"


def test_rejects_bad_signature(tmp_path):
    client, _ = make_client(tmp_path)
    response = client.post("/webhook", data=b'{"entry":[]}', headers={"X-Hub-Signature-256": "sha256=bad"})
    assert response.status_code == 403


def test_saves_private_and_ignores_group(tmp_path):
    client, secret = make_client(tmp_path)
    payload = {
        "entry": [{"changes": [{"value": {"messages": [
            {"id": "wamid.private1", "from": "919999000001", "type": "text", "timestamp": "1800000000", "text": {"body": "hello"}},
            {"id": "wamid.group1", "from": "919999000002", "group_id": "120363000000000000@g.us", "type": "text", "text": {"body": "group text"}},
        ]}}]}]
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    response = client.post(
        "/webhook",
        data=raw,
        content_type="application/json",
        headers={"X-Hub-Signature-256": signed(raw, secret)},
    )
    assert response.status_code == 200
    messages = client.get("/api/admin/messages", headers={"Authorization": "Bearer admin-test-key"}).get_json()["messages"]
    assert len(messages) == 1
    assert messages[0]["body"] == "hello"
    assert messages[0]["contact_status"] == "pending"


def test_admin_can_approve_contact(tmp_path):
    client, secret = make_client(tmp_path)
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid.private2", "from": "919999000003", "type": "text", "text": {"body": "hi"}}
    ]}}]}]}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    client.post("/webhook", data=raw, content_type="application/json", headers={"X-Hub-Signature-256": signed(raw, secret)})
    response = client.post(
        "/api/admin/contacts/919999000003",
        json={"status": "allowed"},
        headers={"Authorization": "Bearer admin-test-key"},
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "allowed"
