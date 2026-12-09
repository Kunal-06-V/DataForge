import secrets
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import now
from app.core.security import Principal, access, audit, db_dep, roles, scoped, token_hash, user_only
from app.models import ApiKey, AuditLog, Notification, User, Workspace, WorkspaceMember
from app.schemas import Input, Name

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])
Role = Literal["Admin", "Data Engineer", "Analyst", "Viewer"]
Scope = Literal["read", "datasets:write", "jobs:write"]
admin = access("Admin", scope=None)
member_read = access(scope=None)


class WorkspaceInput(Input):
    name: Name
    job_notifications: bool = True


class MemberInput(Input):
    email: EmailStr
    role: Role


class RoleInput(Input):
    role: Role


class KeyInput(Input):
    name: Name
    scopes: Annotated[list[Scope], Field(min_length=1, max_length=3)]


def view(workspace, role):
    return {"id": workspace.id, "name": workspace.name, "role": role, "preferences": workspace.preferences}


@router.get("")
def list_workspaces(db: Session = db_dep, principal: Principal = Depends(user_only)):
    rows = db.execute(select(Workspace, WorkspaceMember.role).join(WorkspaceMember).where(
        WorkspaceMember.user_id == principal.user.id
    ).order_by(Workspace.name))
    return [view(workspace, role) for workspace, role in rows]


@router.post("", status_code=201)
def create_workspace(data: WorkspaceInput, db: Session = db_dep, principal: Principal = Depends(user_only)):
    workspace = Workspace(name=data.name, preferences={"job_notifications": data.job_notifications})
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=principal.user.id, role="Owner"))
    audit(db, workspace.id, principal, "workspace.created", workspace.id)
    db.commit()
    return view(workspace, "Owner")


@router.patch("/{workspace_id}")
def update_workspace(workspace_id: UUID, data: WorkspaceInput, db: Session = db_dep, principal=admin):
    workspace = db.get(Workspace, workspace_id)
    workspace.name = data.name
    workspace.preferences = {"job_notifications": data.job_notifications}
    audit(db, workspace_id, principal, "workspace.updated", workspace_id)
    db.commit()
    return view(workspace, principal.role)


@router.get("/{workspace_id}/members")
def list_members(workspace_id: UUID, db: Session = db_dep, _principal=member_read):
    rows = db.execute(select(WorkspaceMember, User).join(User).where(
        WorkspaceMember.workspace_id == workspace_id
    ).order_by(User.name))
    return [{"id": item.id, "name": user.name, "email": user.email, "role": item.role} for item, user in rows]


def role_allowed(principal, role, current=None):
    if roles[role] >= roles[principal.role] or (current and roles[current] >= roles[principal.role]):
        raise HTTPException(403, "Only lower workspace roles can be assigned or changed")


@router.post("/{workspace_id}/members", status_code=201)
def add_member(workspace_id: UUID, data: MemberInput, db: Session = db_dep, principal=admin):
    role_allowed(principal, data.role)
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user:
        raise HTTPException(404, "Ask this person to register before adding them")
    item = WorkspaceMember(workspace_id=workspace_id, user_id=user.id, role=data.role)
    db.add(item)
    try:
        db.flush()
        audit(db, workspace_id, principal, "member.added", item.id, role=item.role)
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "This person is already a workspace member") from exc
    return {"id": item.id, "name": user.name, "email": user.email, "role": item.role}


@router.patch("/{workspace_id}/members/{member_id}")
def update_member(workspace_id: UUID, member_id: UUID, data: RoleInput, db: Session = db_dep, principal=admin):
    item = scoped(db, WorkspaceMember, workspace_id, member_id, lock=True)
    role_allowed(principal, data.role, item.role)
    item.role = data.role
    audit(db, workspace_id, principal, "member.role_changed", item.id, role=item.role)
    db.commit()
    return {"id": item.id, "role": item.role}


@router.delete("/{workspace_id}/members/{member_id}")
def delete_member(workspace_id: UUID, member_id: UUID, db: Session = db_dep, principal=admin):
    item = scoped(db, WorkspaceMember, workspace_id, member_id, lock=True)
    role_allowed(principal, "Viewer", item.role)
    db.delete(item)
    audit(db, workspace_id, principal, "member.removed", member_id)
    db.commit()
    return {"deleted": True}


def key_view(key):
    return {name: getattr(key, name) for name in (
        "id", "name", "prefix", "scopes", "created_at", "last_used_at", "revoked_at"
    )}


@router.get("/{workspace_id}/keys")
def list_keys(workspace_id: UUID, db: Session = db_dep, _principal=admin):
    return [key_view(item) for item in db.scalars(select(ApiKey).where(
        ApiKey.workspace_id == workspace_id
    ).order_by(ApiKey.created_at.desc()))]


@router.post("/{workspace_id}/keys", status_code=201)
def create_key(workspace_id: UUID, data: KeyInput, db: Session = db_dep, principal=admin):
    secret = "df_" + secrets.token_urlsafe(40)
    key = ApiKey(
        workspace_id=workspace_id, name=data.name, prefix=secret[:12],
        token_hash=token_hash(secret), scopes=list(dict.fromkeys(data.scopes)),
    )
    db.add(key)
    db.flush()
    audit(db, workspace_id, principal, "key.created", key.id, scopes=key.scopes)
    db.commit()
    return {**key_view(key), "token": secret}


@router.delete("/{workspace_id}/keys/{key_id}")
def revoke_key(workspace_id: UUID, key_id: UUID, db: Session = db_dep, principal=admin):
    item = scoped(db, ApiKey, workspace_id, key_id, lock=True)
    if not item.revoked_at:
        item.revoked_at = now()
        audit(db, workspace_id, principal, "key.revoked", item.id)
        db.commit()
    return key_view(item)


@router.get("/{workspace_id}/audit")
def list_audit(
    workspace_id: UUID, limit: Annotated[int, Query(ge=1, le=200)] = 50,
    db: Session = db_dep, _principal=admin,
):
    return [{name: getattr(row, name) for name in ("id", "action", "resource", "details", "created_at")}
            for row in db.scalars(select(AuditLog).where(
                AuditLog.workspace_id == workspace_id
            ).order_by(AuditLog.created_at.desc()).limit(limit))]


@router.get("/{workspace_id}/notifications")
def list_notifications(workspace_id: UUID, db: Session = db_dep, _principal=member_read):
    return [{name: getattr(row, name) for name in ("id", "title", "body", "created_at", "read_at")}
            for row in db.scalars(select(Notification).where(
                Notification.workspace_id == workspace_id
            ).order_by(Notification.created_at.desc()).limit(30))]


@router.post("/{workspace_id}/notifications/read")
def mark_notifications(workspace_id: UUID, db: Session = db_dep, _principal=member_read):
    db.execute(update(Notification).where(
        Notification.workspace_id == workspace_id, Notification.read_at.is_(None)
    ).values(read_at=now()))
    db.commit()
    return {"updated": True}
