from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


@lru_cache
def engine():
    url = settings().sqlalchemy_url
    options = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    database = create_engine(url, pool_pre_ping=True, **options)
    if url.startswith("sqlite"):
        @event.listens_for(database, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
    return database


def session() -> Session:
    return sessionmaker(bind=engine(), expire_on_commit=False)()


def db_session():
    with session() as db:
        yield db
