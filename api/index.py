"""Vercel entrypoint. Prefer external PostgreSQL; temporary storage is demo-only."""
import os

# Filesystem Vercel selain /tmp tidak dapat dipakai untuk database mutable. Fallback ini hanya untuk demo, bukan data persisten.
if not os.environ.get("JPO_DATABASE_URL", "").strip():
    os.environ["JPO_EPHEMERAL_STORAGE"] = "1"
    os.environ.setdefault("JPO_DATABASE", "/tmp/jpo.sqlite3")

from server import database as dbs  # noqa: E402
from server.app import app  # noqa: E402,F401

# Bootstrap saat cold start; server.database.initialize tidak menghapus konfigurasi yang telah tersimpan.
dbs.initialize()
