import os

# Cloudflare only lets the app write temporary files under /tmp.
os.environ["DATABASE_PATH"] = "/tmp/mayra.sqlite3"

from app import app
from workers import wsgi

Default = wsgi.entrypoint(app)
