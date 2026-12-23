"""Password hashing (salted PBKDF2-SHA256, stdlib only) and the logged-in-doctor dependency."""
import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User

ITERATIONS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
    except ValueError:
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iters)).hex()
    return hmac.compare_digest(check, digest)


class LoginRequired(Exception):
    """Raised by pages when no doctor is logged in; main.py turns it into a redirect to /login."""


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    return db.get(User, uid) if uid else None


def require_user(user: User | None = Depends(current_user_optional)) -> User:
    if not user:
        raise LoginRequired()
    return user


def require_user_api(user: User | None = Depends(current_user_optional)) -> User:
    if not user:
        raise HTTPException(401, "Login required")
    return user
