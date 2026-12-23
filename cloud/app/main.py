"""MamaShield cloud platform: doctor signup/login, QR scan, referral records, kit sync API.

Run locally (from the cloud/ folder):  uvicorn app.main:app --reload
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import COOKIE_SECURE, SESSION_SECRET
from app.db import init_db
from app.routes import api, auth, pages
from app.security import LoginRequired

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()  # creates tables if missing (swap for Alembic migrations later)
    yield


app = FastAPI(title="MamaShield Cloud", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, https_only=COOKIE_SECURE,
                   same_site="lax", max_age=12 * 3600)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.include_router(auth.router)
app.include_router(pages.router)
app.include_router(api.router)


@app.exception_handler(LoginRequired)
async def to_login(_: Request, __: LoginRequired):
    return RedirectResponse("/login", status_code=303)
