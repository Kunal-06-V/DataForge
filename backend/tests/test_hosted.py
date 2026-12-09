from time import monotonic, sleep

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.core.config import Settings, settings


def test_hosted_tls_and_storage_configuration():
    values = {
        "app_env": "production", "queue_mode": "database",
        "jwt_secret": "a" * 32, "credential_secret": "b" * 32,
        "database_url": "postgresql://example.invalid/dataforge?sslmode=require",
        "public_app_url": "https://frontend.example.invalid", "cors_origins": "",
        "redis_url": "rediss://example.invalid:6379/0",
        "s3_bucket": "dataforge-uploads",
        "aws_endpoint_url_s3": "https://storage.example.invalid",
        "aws_access_key_id": "sample-access", "aws_secret_access_key": "sample-secret",
    }
    config = Settings(_env_file=None, **values)
    assert config.redis_url.endswith("?ssl_cert_reqs=required")
    assert config.object_endpoint == values["aws_endpoint_url_s3"]
    assert config.allowed_origins == ["https://frontend.example.invalid"]
    values["redis_url"] += "?ssl_cert_reqs=none"
    with pytest.raises(ValidationError, match="Redis TLS must verify"):
        Settings(_env_file=None, **values)


def test_database_worker_processes_a_committed_upload(db, monkeypatch):
    from importlib import reload
    from app import main

    monkeypatch.setenv("QUEUE_MODE", "database")
    settings.cache_clear()
    with TestClient(reload(main).app) as client:
        assert client.get("/health").json()["worker"] == "ok"
        account = client.post("/api/v1/auth/register", json={
            "name": "Hosted test", "email": "hosted@example.com", "password": "a-long-password",
        }).json()
        headers = {"Authorization": "Bearer " + account["access_token"]}
        workspace = client.post("/api/v1/workspaces", headers=headers, json={"name": "Hosted"}).json()["id"]
        base = f"/api/v1/workspaces/{workspace}"
        upload = client.post(base + "/datasets", headers=headers, files={"file": ("sample.csv", b"id\n42\n")})
        assert upload.status_code == 202
        body = upload.json()
        job_url = base + "/jobs/" + body["job"]["id"]
        deadline = monotonic() + 12
        while monotonic() < deadline:
            job = client.get(job_url, headers=headers).json()
            if job["status"] in {"success", "failed", "cancelled"}:
                break
            sleep(0.1)
        assert job["status"] == "success", job
        response = client.get(base + "/datasets/" + body["dataset"]["id"] + "/preview", headers=headers)
        assert response.json()["rows"] == [{"id": "42"}]
