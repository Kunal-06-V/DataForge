import os
import secrets

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    monkeypatch.setenv("CREDENTIAL_SECRET", secrets.token_urlsafe(48))
    url = os.getenv("DATAFORGE_TEST_DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", url or f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("S3_BUCKET", "")
    monkeypatch.setenv("SMTP_HOST", "")
    from app.core.config import settings
    from app.core.db import engine, session
    from app.models import Base

    settings.cache_clear()
    engine.cache_clear()
    database = engine()
    if url:
        from sqlalchemy import inspect
        if inspect(database).get_table_names():
            pytest.fail("DATAFORGE_TEST_DATABASE_URL must point to an empty disposable database")
    Base.metadata.create_all(database)
    try:
        with session() as connection:
            yield connection
    finally:
        Base.metadata.drop_all(database)
        database.dispose()
        engine.cache_clear()
        settings.cache_clear()


@pytest.fixture
def client(db):
    from importlib import reload
    from fastapi.testclient import TestClient
    from app import main

    with TestClient(reload(main).app) as browser:
        yield browser


@pytest.fixture
def account(client):
    def create(name):
        token = client.post("/api/v1/auth/register", json={
            "name": name.title(), "email": f"{name}@example.com", "password": "a-long-password",
        }).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        workspace = client.post("/api/v1/workspaces", headers=headers, json={"name": name}).json()["id"]
        return headers, workspace
    return create
