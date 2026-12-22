# MAYRA WhatsApp — separate project starter

This is a **new, separate repository** for the MAYRA WhatsApp assistant. It does not modify the old Render service or old GitHub repository.

## What this first phase includes

- Flask health endpoint and Meta webhook verification (`GET /webhook`).
- Meta `X-Hub-Signature-256` validation for webhook POST requests.
- Private-chat filtering: events containing a `group_id` (or a group-style sender) are ignored.
- SQLite message/contact storage and duplicate-message protection.
- New contacts start as `pending`; an admin can allow, block, or keep them pending.
- Admin API for status, message history, contacts, and basic safety controls.
- Emergency stop is ON by default. Bot replies and outbound sending are **not implemented in this phase**, so this starter cannot send WhatsApp messages or create Meta message charges.

## Safe defaults

Initial controls are: `bot_enabled=false`, `emergency_stop=true`, `outbound_approval=false`, and `new_contacts_policy=pending`. Do not turn on paid billing or add a payment method to make this starter work. Do not add any real token to source files or GitHub.

## Run locally (Kali/Linux)

```bash
cd mayra-whatsapp-starter
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set a private `VERIFY_TOKEN`, Meta `APP_SECRET`, and a long random `ADMIN_API_KEY`. Export those values before running (or load them with your preferred local environment manager); `.env` is intentionally not auto-loaded by the app.

```bash
export VERIFY_TOKEN='your-private-verify-token'
export APP_SECRET='your-meta-app-secret'
export ADMIN_API_KEY='your-long-random-admin-key'
export DATABASE_PATH='./data/mayra.sqlite3'
python app.py
```

Check `http://127.0.0.1:10000/health`.

## Render deployment

Create a **new GitHub repository** and upload the contents of this folder. In Render, create a new Web Service from that new repository. The included `render.yaml` is a starting blueprint. Add `VERIFY_TOKEN`, `APP_SECRET`, and `ADMIN_API_KEY` as Render environment variables; never commit them.

Important: this starter uses SQLite. The included Render `/tmp` database is ephemeral and can be wiped when the service restarts/redeploys. It is suitable for a first webhook smoke test, not long-term message history. Before relying on it, we must attach a no-cost persistent database option that has been checked for current pricing/limits. Do not put personal/customer chats into this test deployment.

## Meta webhook setup

After Render gives the new service a public HTTPS URL, set Meta's callback URL to:

`https://YOUR-NEW-RENDER-SERVICE.onrender.com/webhook`

Use the same `VERIFY_TOKEN` value in Meta and Render. Subscribe to the WhatsApp `messages` webhook field. Meta requires a public HTTPS endpoint and sends a verification request with `hub.mode`, `hub.verify_token`, and `hub.challenge`. POST signatures are checked with the app secret.

## Admin API

Send the header `Authorization: Bearer YOUR_ADMIN_API_KEY`.

- `GET /api/admin/status`
- `GET /api/admin/messages`
- `GET /api/admin/contacts`
- `POST /api/admin/contacts/919XXXXXXXXX` with `{"status":"allowed"}` or `blocked` or `pending`
- `POST /api/admin/control` with JSON such as `{"bot_enabled":false,"emergency_stop":true}`

The admin API is a backend foundation; no web or Android UI is included yet. The next phase is to verify this webhook on the new Render service, then add a free-tier AI adapter only after confirming that the selected provider account has billing disabled and an available free quota. There will be no paid-provider fallback.

## Tests

```bash
pip install pytest
pytest -q
```
