from urllib.parse import parse_qs, urlsplit

from botocore.stub import Stubber

from app.core.config import settings
from app.services import storage


def test_neon_style_head_and_temporary_link(client, account, monkeypatch):
    headers, workspace = account("storage-owner")
    stranger, _ = account("storage-outsider")
    base = f"/api/v1/workspaces/{workspace}"
    uploaded = client.post(base + "/datasets", headers=headers, files={"file": ("sample.csv", b"id\n42\n")})
    dataset_id = uploaded.json()["dataset"]["id"]
    endpoint = base + "/datasets/" + dataset_id + "/download-link"
    assert client.get(endpoint, headers=headers).status_code == 409
    assert client.get(endpoint, headers=stranger).status_code == 404

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing-access-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing-secret-key")
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://storage.example.invalid")
    monkeypatch.setenv("AWS_REGION", "ap-southeast-1")
    monkeypatch.setenv("S3_BUCKET", "private-bucket")
    settings.cache_clear()
    storage.object_store.cache_clear()
    s3, bucket = storage.bucket()
    assert s3.meta.config.s3["addressing_style"] == "path"

    from uuid import UUID
    from app.core.db import session
    from app.models import Dataset

    with session() as db:
        key = db.get(Dataset, UUID(dataset_id)).storage_key
    with Stubber(s3) as stub:
        stub.add_response("head_object", {"ContentLength": 6}, {"Bucket": bucket, "Key": key})
        response = client.get(endpoint, headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        url = urlsplit(response.json()["url"])
        assert url.netloc == "storage.example.invalid"
        assert url.path == f"/{bucket}/{key}"
        assert parse_qs(url.query)["X-Amz-Expires"] == ["120"]
        assert "X-Amz-Signature" in parse_qs(url.query)
    storage.object_store.cache_clear()
