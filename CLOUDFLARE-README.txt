MAYRA Cloudflare deployment files

Upload these files/folders into the ROOT of your existing GitHub repository:
- src/worker.py
- pyproject.toml
- wrangler.jsonc

Then in Cloudflare Workers Builds:
- Build command: leave blank
- Deploy command: uv run pywrangler deploy
- Root directory: /

IMPORTANT COMPATIBILITY WARNING:
Your current app.py imports database.py, which uses sqlite3 and writes a local
SQLite file during app startup. Cloudflare Workers do not provide a persistent
local disk. These three files configure the Python Worker entrypoint, but they
do NOT migrate SQLite storage to Cloudflare D1. A full working deployment
requires adapting the database layer to D1 (or another supported remote store)
before relying on the service. Do not delete or stop the existing Render
service until the Cloudflare version passes health, webhook, and storage tests.

Keep VERIFY_TOKEN, APP_SECRET, and ADMIN_API_KEY out of GitHub. Add them only
as Cloudflare Worker secrets after the database compatibility work is done.

