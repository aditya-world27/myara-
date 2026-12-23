"""Cloudflare Python Worker entrypoint for the existing MAYRA Flask app."""
from app import app
from workers import wsgi

# Expose the existing Flask WSGI application to Cloudflare Workers.
Default = wsgi.entrypoint(app)
