from app.models import User
from sqlalchemy import select


def test_registration_login_refresh_and_logout(client, db):
    account = {"name": "Data Engineer", "email": "engineer@example.com", "password": "a-long-password"}
    response = client.post("/api/v1/auth/register", json=account)
    assert response.status_code == 201
    assert db.scalar(select(User)).password_hash.startswith("$argon2")
    assert client.post("/api/v1/auth/login", json={
        "email": account["email"], "password": "wrong"
    }).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 403
    headers = {"X-DataForge-Client": "browser"}
    token = client.post("/api/v1/auth/refresh", headers=headers).json()["access_token"]
    bearer = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=bearer).json()["email"] == account["email"]
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=bearer).status_code == 401


def test_workspace_isolation_and_roles(client, account):
    owner, workspace = account("owner")
    viewer, other_workspace = account("viewer")
    url = f"/api/v1/workspaces/{workspace}"
    assert client.get(f"{url}/members", headers=viewer).status_code == 404
    assert client.post(f"{url}/members", headers=owner, json={
        "email": "viewer@example.com", "role": "Viewer",
    }).status_code == 201
    assert client.get(f"{url}/members", headers=viewer).status_code == 200
    assert client.get(f"{url}/keys", headers=viewer).status_code == 403
    assert client.get(f"/api/v1/workspaces/{other_workspace}/members", headers=owner).status_code == 404
