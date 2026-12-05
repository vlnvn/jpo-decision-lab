"""Vercel entrypoint. The deployment filesystem is read-only except /tmp,
so the SQLite workspace lives there and is reset whenever an instance cold-starts."""
import os

os.environ.setdefault("JPO_DATABASE", "/tmp/jpo.sqlite3")

from server import database as dbs  # noqa: E402
from server.app import app  # noqa: E402,F401

dbs.initialize()
