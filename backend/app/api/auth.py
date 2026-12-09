import logging
import secrets
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import aware, now, session
from app.core.security import (
    Principal, access_token, db_dep, hash_password, password_hasher, token_hash,
    user_only, valid_password,
)
from app.models import AuthSession, PasswordReset, User
from app.schemas import EmailInput, Input, Login, Name, Password, Register, Reset

router = APIRouter(prefix="/auth", tags=["Authentication"])
cookie_name = "dataforge_refresh"
cookie_path = "/api/v1/auth"
lifetime = timedelta(days=14)
logger = logging.getLogger(__name__)


def user_view(user: User) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email}


def issue(response: Response, user: User, active: AuthSession, secret: str) -> dict:
    response.set_cookie(
        cookie_name, secret, max_age=max(0, int((aware(active.expires_at) - now()).total_seconds())),
        httponly=True, secure=settings().app_env == "production", samesite="lax", path=cookie_path,
    )
    response.headers["Cache-Control"] = "no-store"
    return {"user": user_view(user), "access_token": access_token(user, active), "token_type": "bearer"}


def new_session(request: Request, response: Response, db: Session, user: User):
    secret = secrets.token_urlsafe(48)
    active = AuthSession(
        user_id=user.id, token_hash=token_hash(secret), expires_at=now() + lifetime,
        label=request.headers.get("user-agent", "Browser")[:180],
    )
    db.add(active)
    db.commit()
    return issue(response, user, active, secret)


def browser_guard(request: Request):
    origin = request.headers.get("origin")
    if request.headers.get("x-dataforge-client") != "browser":
        raise HTTPException(403, "Browser request header required")
    if origin and origin not in settings().allowed_origins:
        raise HTTPException(403, "Origin not allowed")


@router.post("/register", status_code=201)
def register(data: Register, request: Request, response: Response, db: Session = db_dep):
    user = User(email=data.email.lower(), name=data.name, password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Email already registered") from exc
    return new_session(request, response, db, user)


@router.post("/login")
def login(data: Login, request: Request, response: Response, db: Session = db_dep):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not valid_password(data.password, user.password_hash if user else None):
        raise HTTPException(401, "Invalid email or password")
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    return new_session(request, response, db, user)


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = db_dep):
    browser_guard(request)
    secret = request.cookies.get(cookie_name, "")
    active = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_hash(secret)).with_for_update()
    )
    if not active or active.revoked_at or aware(active.expires_at) <= now():
        raise HTTPException(401, "Session expired")
    user = db.get(User, active.user_id)
    rotated = secrets.token_urlsafe(48)
    active.token_hash = token_hash(rotated)
    db.commit()
    return issue(response, user, active, rotated)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = db_dep):
    browser_guard(request)
    secret = request.cookies.get(cookie_name, "")
    db.execute(update(AuthSession).where(
        AuthSession.token_hash == token_hash(secret), AuthSession.revoked_at.is_(None),
    ).values(revoked_at=now()))
    db.commit()
    response.delete_cookie(cookie_name, path=cookie_path)
    return {"signed_out": True}


def send_reset(email: str):
    config = settings()
    if not config.smtp_host or not config.smtp_from:
        return
    with session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            return
        secret = secrets.token_urlsafe(48)
        db.add(PasswordReset(
            user_id=user.id, token_hash=token_hash(secret), expires_at=now() + timedelta(minutes=30)
        ))
        db.commit()
    message = EmailMessage()
    message["From"] = config.smtp_from
    message["To"] = email
    message["Subject"] = "Reset your DataForge password"
    url = f"{config.public_app_url.rstrip('/')}/reset-password#token={quote(secret)}"
    message.set_content(f"Reset your DataForge password within 30 minutes:\n\n{url}\n")
    try:
        with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10) as smtp:
            if config.smtp_starttls:
                smtp.starttls()
            if config.smtp_username:
                smtp.login(config.smtp_username, config.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.warning("Password reset delivery failed")


@router.post("/forgot-password", status_code=202)
def forgot(data: EmailInput, tasks: BackgroundTasks):
    tasks.add_task(send_reset, data.email.lower())
    return {"message": "If the account exists, a reset link will be sent."}


@router.post("/reset-password")
def reset(data: Reset, db: Session = db_dep):
    digest = token_hash(data.token)
    candidate = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == digest))
    if candidate:
        user = db.scalar(select(User).where(User.id == candidate.user_id).with_for_update())
        db.refresh(candidate)
        if not candidate.used_at and aware(candidate.expires_at) > now() and user:
            user.password_hash = hash_password(data.password)
            db.execute(update(PasswordReset).where(
                PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)
            ).values(used_at=now()))
            db.execute(update(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
            ).values(revoked_at=now()))
            db.commit()
            return {"message": "Password updated. Sign in with your new password."}
    raise HTTPException(400, "Reset link is invalid or expired")


@router.get("/me")
def me(principal: Principal = Depends(user_only)):
    return user_view(principal.user)


class Profile(Input):
    name: Name


class PasswordChange(Input):
    current_password: Password
    new_password: Password


@router.patch("/me")
def profile(data: Profile, db: Session = db_dep, principal: Principal = Depends(user_only)):
    principal.user.name = data.name
    db.commit()
    return user_view(principal.user)


@router.post("/password")
def change_password(
    data: PasswordChange, db: Session = db_dep, principal: Principal = Depends(user_only),
):
    user = db.scalar(select(User).where(User.id == principal.user.id).with_for_update())
    db.refresh(user)
    if not valid_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    db.execute(update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.id != principal.session.id,
        AuthSession.revoked_at.is_(None),
    ).values(revoked_at=now()))
    db.commit()
    return {"message": "Password updated"}


@router.get("/sessions")
def sessions(db: Session = db_dep, principal: Principal = Depends(user_only)):
    active = db.scalars(select(AuthSession).where(
        AuthSession.user_id == principal.user.id, AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > now(),
    ).order_by(AuthSession.created_at.desc()))
    return [{
        "id": item.id, "label": item.label, "created_at": item.created_at,
        "expires_at": item.expires_at, "current": item.id == principal.session.id,
    } for item in active]


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: UUID, db: Session = db_dep, principal: Principal = Depends(user_only),
):
    result = db.execute(update(AuthSession).where(
        AuthSession.id == session_id, AuthSession.user_id == principal.user.id
    ).values(revoked_at=now()))
    if result.rowcount == 0:
        raise HTTPException(404, "Session not found")
    db.commit()
    return {"revoked": True}
