import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

ON_VERCEL = bool(os.environ.get("VERCEL"))


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        if ON_VERCEL:  # read-only filesystem except /tmp; data is lost on every cold start
            logging.getLogger("velacare").warning("DATABASE_URL not set: using throwaway SQLite in /tmp")
            return "sqlite:////tmp/velacare.db"
        return "sqlite:///./velacare.db"
    # Neon / Vercel Postgres / Render give postgres:// URLs; use the psycopg 3 driver
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _database_url()
SESSION_SECRET = os.environ.get("SESSION_SECRET") or "dev-only-session-secret"
KIT_API_KEY = os.environ.get("KIT_API_KEY") or "dev-kit-key"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1" if ON_VERCEL else "0") == "1"
