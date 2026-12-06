"""Vercel entrypoint. Prefer external PostgreSQL; temporary storage is demo-only."""
import os

if not os.environ.get("JPO_DATABASE_URL", "").strip():
    os.environ["JPO_EPHEMERAL_STORAGE"] = "1"
    os.environ.setdefault("JPO_DATABASE", "/tmp/jpo.sqlite3")

from server import database as dbs  # noqa: E402
from server.app import app  # noqa: E402,F401

dbs.initialize()
