from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_core.errors import PlatformError
from platform_core.models import Role, User
from platform_core.platform_config import sync_config
from platform_core.runtime import AppContext
from platform_core.security import hash_password
from platform_core.settings import Settings


def prepare_database(ctx: AppContext) -> None:
    import time

    from sqlalchemy.exc import IntegrityError

    last_error: Exception | None = None
    for attempt in range(8):
        db = ctx.session_factory()
        try:
            sync_config(db, ctx.config)
            ensure_bootstrap_admin(db, ctx.settings)
            db.commit()
            return
        except IntegrityError as exc:
            db.rollback()
            last_error = exc
            time.sleep(0.3 * (attempt + 1))
        finally:
            db.close()
    if last_error is not None:
        raise last_error


def ensure_bootstrap_admin(db: Session, settings: Settings) -> None:
    email = settings.bootstrap_admin_email.strip().lower()
    password = settings.bootstrap_admin_password
    if not email and not password:
        return
    if not email or not password:
        raise PlatformError(500, "Set both bootstrap admin email and password, or leave both empty.")
    if len(password) < 8:
        raise PlatformError(500, "Bootstrap admin password must be at least 8 characters.")
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        return
    role = db.scalar(select(Role).where(Role.code == "superadmin", Role.active.is_(True)))
    if role is None:
        raise PlatformError(500, "The superadmin role is missing from the config file.")
    user = User(email=email, password_hash=hash_password(password), account_type="public", is_active=True)
    db.add(user)
    db.flush()
    user.roles.append(role)
