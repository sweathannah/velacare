import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL") or "sqlite:///./mamashield.db"
SESSION_SECRET = os.environ.get("SESSION_SECRET") or "dev-only-session-secret"
KIT_API_KEY = os.environ.get("KIT_API_KEY") or "dev-kit-key"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
