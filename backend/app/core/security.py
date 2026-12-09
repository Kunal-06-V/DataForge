import base64
import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import timedelta
from threading import BoundedSemaphore
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import aware, db_session, now
from app.models import ApiKey, AuditLog, AuthSession, User, WorkspaceMember

password_hasher = PasswordHasher()
password_slots = BoundedSemaphore(2)
_dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))
roles = {"Viewer": 1, "Analyst": 2, "Data Engineer": 3, "Admin": 4, "Owner": 5}
bearer = HTTPBearer(auto_error=False)
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
db_dep = Depends(db_session)


def hash_password(password: str) -> str:
    with password_slots:
        return password_hasher.hash(password)


def valid_password(password: str, expected: str | None) -> bool:
    try:
        with password_slots:
            return password_hasher.verify(expected or _dummy_hash, password) and expected is not None
    except (VerificationError, InvalidHashError):
        return False


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def access_token(user: User, session: AuthSession) -> str:
    issued = now()
    return jwt.encode(
        {
            "sub": str(user.id), "sid": str(session.id), "iat": issued,
            "exp": issued + timedelta(minutes=15), "iss": "dataforge", "aud": "dataforge-api",
        },
        settings().jwt_secret,
        algorithm="HS256",
    )


def cipher() -> Fernet:
    key = hashlib.sha256(settings().credential_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: dict) -> str:
    return cipher().encrypt(json.dumps(value).encode()).decode()


def decrypt(value: str) -> dict:
    return json.loads(cipher().decrypt(value.encode()))


@dataclass
class Principal:
    user: User | None = None
    session: AuthSession | None = None
    api_key: ApiKey | None = None
    role: str | None = None


def authenticate(
    db: Session = db_dep,
    credential: HTTPAuthorizationCredentials | None = Security(bearer),
    api_key: str | None = Security(key_header),
) -> Principal:
    if credential:
        try:
            claims = jwt.decode(
                credential.credentials, settings().jwt_secret, algorithms=["HS256"],
                issuer="dataforge", audience="dataforge-api",
                options={"require": ["exp", "iat", "sub", "sid"]},
            )
            active = db.get(AuthSession, UUID(claims["sid"]))
            if active and not active.revoked_at and aware(active.expires_at) > now():
                user = db.get(User, UUID(claims["sub"]))
                if user and active.user_id == user.id:
                    return Principal(user=user, session=active)
        except (jwt.InvalidTokenError, ValueError):
            pass
    elif api_key and len(api_key) <= 128:
        key = db.scalar(select(ApiKey).where(
            ApiKey.token_hash == token_hash(api_key), ApiKey.revoked_at.is_(None),
        ))
        if key:
            return Principal(api_key=key)
    raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


def user_only(principal: Principal = Depends(authenticate)) -> Principal:
    if principal.user is None:
        raise HTTPException(403, "A user session is required")
    return principal


def access(minimum: str = "Viewer", scope: str | None = "read"):
    def authorize(
        workspace_id: UUID, db: Session = db_dep,
        principal: Principal = Depends(authenticate),
    ) -> Principal:
        if principal.api_key:
            key = principal.api_key
            if key.workspace_id != workspace_id:
                raise HTTPException(404, "Workspace not found")
            if scope is None or scope not in key.scopes:
                raise HTTPException(403, "API key scope does not permit this action")
            if not key.last_used_at or now() - aware(key.last_used_at) > timedelta(minutes=1):
                key.last_used_at = now()
                db.commit()
            return principal
        member = db.scalar(select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == principal.user.id,
        ))
        if member is None:
            raise HTTPException(404, "Workspace not found")
        if roles[member.role] < roles[minimum]:
            raise HTTPException(403, "Workspace role does not permit this action")
        principal.role = member.role
        return principal
    return Depends(authorize)


def scoped(db: Session, model, workspace_id: UUID, resource_id: UUID, *, lock=False):
    query = select(model).where(model.id == resource_id, model.workspace_id == workspace_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Resource not found")
    return row


def audit(db: Session, workspace_id: UUID, principal: Principal, action: str, resource, **details):
    if principal.api_key:
        details["api_key_id"] = str(principal.api_key.id)
    db.add(AuditLog(
        workspace_id=workspace_id, actor_id=principal.user.id if principal.user else None,
        action=action, resource=str(resource), details=details,
    ))
