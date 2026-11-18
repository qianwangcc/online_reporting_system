from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import clear_session, current_user, get_db, issue_session
from api.serialize import me_out
from platform_core.errors import PlatformError
from platform_core.models import Role, User
from platform_core.runtime import AppContext
from platform_core.security import hash_password, verify_password
from api.deps import get_ctx

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or email.startswith("@") or " " in email or email.endswith("@"):
        raise PlatformError(400, "Enter a valid email address.")
    local, _, domain = email.partition("@")
    if not local or "." not in domain:
        raise PlatformError(400, "Enter a valid email address.")
    return email


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    encoded = user.password_hash if user is not None else "pbkdf2_sha256$260000$" + "00" * 16 + "$" + "00" * 32
    valid = verify_password(password, encoded)
    if user is None or not valid or not user.is_active:
        raise PlatformError(401, "Email or password is not correct.")
    return user


@router.post("/register")
def register(
    payload: Credentials,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    email = normalize_email(payload.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise PlatformError(409, "An account with this email already exists.")
    role = db.scalar(select(Role).where(Role.code == "individual", Role.active.is_(True)))
    if role is None:
        raise PlatformError(503, "Public registration is not available.")
    user = User(email=email, password_hash=hash_password(payload.password), account_type="public", is_active=True)
    db.add(user)
    db.flush()
    user.roles.append(role)
    db.flush()
    issue_session(response, request, db, user)
    return me_out(user, ctx.config)


@router.post("/login")
def login(
    payload: Credentials,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    user = authenticate(db, normalize_email(payload.email), payload.password)
    issue_session(response, request, db, user)
    return me_out(user, ctx.config)


@router.post("/logout")
def logout(response: Response, request: Request, db: Session = Depends(get_db)):
    clear_session(response, request, db)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), ctx: AppContext = Depends(get_ctx)):
    return me_out(user, ctx.config)
