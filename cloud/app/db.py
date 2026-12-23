"""Database setup. One DATABASE_URL switches SQLite (dev) / Postgres (Vercel, Neon) / RDS for MySQL / GaussDB."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import DATABASE_URL, ON_VERCEL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
# Serverless: don't keep idle connections between invocations
pool = {"poolclass": NullPool} if ON_VERCEL and not DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args, **pool)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)
    Base.metadata.create_all(engine)
