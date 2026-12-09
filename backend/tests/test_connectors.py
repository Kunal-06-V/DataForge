import os

import pytest
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.core.security import decrypt
from app.models import DataSource
from app.services.sources import address, rest_rows, Rest
from uuid import UUID


def test_postgres_connector_reads_actual_records(client, account, db, monkeypatch):
    url = os.getenv("DATAFORGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set DATAFORGE_TEST_DATABASE_URL to verify the PostgreSQL connector")
    database = make_url(url)
    monkeypatch.setenv("PRIVATE_POSTGRES_HOSTS", database.host)
    settings.cache_clear()
    headers, workspace = account("connector-owner")
    root = f"/api/v1/workspaces/{workspace}"
    config = {
        "name": "PostgreSQL timezone reference",
        "kind": "postgres",
        "config": {
            "host": database.host, "port": database.port or 5432, "database": database.database,
            "username": database.username, "password": database.password, "sslmode": "require",
            "schema_name": "pg_catalog", "table": "pg_timezone_names",
        },
    }
    if database.host in {"localhost", "127.0.0.1", "::1"}:
        config["config"]["sslmode"] = "disable"
    result = client.post(root + "/sources/test", headers=headers, json=config)
    assert result.status_code == 200, result.text
    assert result.json()["sample_records"] == 1

    response = client.post(root + "/sources", headers=headers, json=config)
    assert response.status_code == 201, response.text
    source_id = response.json()["id"]
    assert "password" not in response.text and "username" not in response.text
    record = db.get(DataSource, UUID(source_id))
    assert decrypt(record.encrypted_config)["password"] == database.password

    sync = client.post(f"{root}/sources/{source_id}/sync", headers=headers)
    job = client.get(root + "/jobs/" + sync.json()["id"], headers=headers).json()
    assert job["status"] == "success", job
    dataset_id = job["result"]["dataset_id"]
    rows = client.get(f"{root}/datasets/{dataset_id}/preview", headers=headers).json()
    assert "name" in rows["columns"] and rows["total"] > 100


def test_rest_pagination_pins_address_and_passes_tls_hostname(monkeypatch):
    from contextlib import contextmanager

    import httpx
    from app.engines.tabular import DataError, noop
    from app.services import sources

    real_client = httpx.Client

    def handler(request):
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "example.com"
        assert request.extensions["sni_hostname"] == "example.com"
        assert request.headers["authorization"] == "Bearer test-token"
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"results": [{"id": page}]})

    @contextmanager
    def client(**_kwargs):
        with real_client(transport=httpx.MockTransport(handler)) as instance:
            yield instance

    monkeypatch.setattr(sources, "address", lambda *_args: "93.184.216.34")
    monkeypatch.setattr(sources.httpx, "Client", client)
    config = Rest(
        url="https://example.com/records", records_key="results",
        page_param="page", max_pages=2, bearer_token="test-token",
    )
    assert list(rest_rows(config, noop, sample=False)) == [{"id": 1}, {"id": 2}]
    with pytest.raises(DataError, match="network policy"):
        address("127.0.0.1", 443)
