from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

from openpyxl import load_workbook

from app.core.db import now
from app.core.security import token_hash
from app.models import ApiKey, PasswordReset, Pipeline, User
from app.services import jobs
from app.services.pipelines import schedule_due


def test_integration_key_scopes_and_revocation(client, account, db):
    owner, workspace = account("key-owner")
    _, other = account("other-owner")
    base = f"/api/v1/workspaces/{workspace}"
    payload = {"name": "Reader", "scopes": ["read"]}
    key = client.post(base + "/keys", headers=owner, json=payload).json()
    headers = {"X-API-Key": key["token"]}
    stored = db.get(ApiKey, UUID(key["id"]))
    assert stored.token_hash == token_hash(key["token"])
    assert key["token"] not in client.get(base + "/keys", headers=owner).text
    assert client.get(base + "/datasets", headers=headers).status_code == 200
    assert client.post(base + "/reports", headers=headers, json={
        "name": "A report", "kind": "quality", "format": "csv",
    }).status_code == 403
    assert client.get(f"/api/v1/workspaces/{other}/datasets", headers=headers).status_code == 404
    assert client.delete(base + "/keys/" + key["id"], headers=owner).status_code == 200
    assert client.get(base + "/datasets", headers=headers).status_code == 401


def test_reset_token_one_use_and_session_revocation(client, account, db):
    headers, _ = account("reset-user")
    user = db.get(User, UUID(client.get("/api/v1/auth/me", headers=headers).json()["id"]))
    token = uuid4().hex
    db.add(PasswordReset(user_id=user.id, token_hash=token_hash(token), expires_at=now() + timedelta(minutes=10)))
    db.commit()
    request = {"token": token, "password": "different-valid-password"}
    assert client.post("/api/v1/auth/reset-password", json=request).status_code == 200
    assert client.post("/api/v1/auth/reset-password", json=request).status_code == 400
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": user.email, "password": request["password"]}).status_code == 200


def test_due_pipeline_cancellation_and_export_formats(client, account, db):
    headers, workspace = account("scheduled-owner")
    base = f"/api/v1/workspaces/{workspace}"
    upload = client.post(base + "/datasets", headers=headers, files={"file": ("orders.csv", b"id,amount\n1,21\n")})
    assert upload.status_code == 202
    source = upload.json()["dataset"]["id"]
    created = client.post(base + "/pipelines", headers=headers, json={
        "name": "Daily scheduled run", "schedule": "* * * * *",
        "workflow": {"nodes": [
            {"id": "source", "type": "source", "config": {"dataset_id": source}},
            {"id": "output", "type": "destination", "config": {"name": "Scheduled output"}},
        ], "edges": [{"source": "source", "target": "output"}]},
    })
    assert created.status_code == 201, created.text
    pipeline = db.get(Pipeline, UUID(created.json()["id"]))
    pipeline.next_run_at = now() - timedelta(seconds=1)
    db.commit()

    schedule_due()
    schedule_due()
    runs = client.get(base + "/runs", headers=headers).json()
    assert runs["total"] == 1
    assert runs["items"][0]["trigger"] == "scheduled"
    assert runs["items"][0]["status"] == "success"

    job = jobs.submit(db, UUID(workspace), "report", "Cancel me", {
        "name": "Cancelled report", "kind": "performance", "format": "pdf",
    })
    db.commit()
    cancelled = client.post(f"{base}/jobs/{job.id}/cancel", headers=headers).json()
    assert cancelled["status"] == "cancelled"
    jobs.execute(job.id)
    replacement = client.post(f"{base}/jobs/{job.id}/retry", headers=headers).json()
    assert replacement["id"] != str(job.id)
    finished = client.get(f"{base}/jobs/{replacement['id']}", headers=headers).json()
    assert finished["status"] == "success", finished
    pdf_id = finished["result"]["report_id"]
    pdf = client.get(f"{base}/reports/{pdf_id}/download", headers=headers)
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"

    xlsx = client.post(base + "/reports", headers=headers, json={
        "name": "Excel runs", "kind": "performance", "format": "xlsx",
    }).json()
    xlsx_result = client.get(f"{base}/jobs/{xlsx['id']}", headers=headers).json()
    xlsx_id = xlsx_result["result"]["report_id"]
    content = client.get(f"{base}/reports/{xlsx_id}/download", headers=headers).content
    with BytesIO(content) as stream:
        workbook = load_workbook(stream, read_only=True)
        try:
            assert list(workbook.active.values)[1][0] == pipeline.name
        finally:
            workbook.close()
