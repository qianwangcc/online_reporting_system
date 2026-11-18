from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_core.access import permissions_of
from platform_core.errors import PlatformError
from platform_core.models import User, UserSession
from platform_core.runtime import AppContext
from platform_core.security import hash_token, new_token
from platform_core.settings import utcnow

SESSION_COOKIE = "ors_session"


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(ctx: AppContext = Depends(get_ctx)) -> Iterator[Session]:
    db = ctx.session_factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise PlatformError(401, "Sign in to continue.")
    row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if row is None or row.expires_at < utcnow():
        raise PlatformError(401, "Sign in to continue.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise PlatformError(401, "Sign in to continue.")
    return user


def require(permission: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if permission not in permissions_of(user):
            raise PlatformError(403, "You do not have permission for this action.")
        return user

    return dependency


def issue_session(response: Response, request: Request, db: Session, user: User) -> None:
    settings = request.app.state.ctx.settings
    token = new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=utcnow() + settings.session_ttl,
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=int(settings.session_ttl.total_seconds()),
        path="/",
    )


def clear_session(response: Response, request: Request, db: Session) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
        if row is not None:
            db.delete(row)
    response.delete_cookie(SESSION_COOKIE, path="/")
