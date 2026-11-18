from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from platform_core.errors import PlatformError
from platform_core.models import CreditLedger, Organization, User, new_id
from platform_core.settings import utcnow


def owner_for_user(user: User) -> tuple[str, str]:
    if user.account_type == "business":
        if not user.organization_id:
            raise PlatformError(400, "This business account is not attached to an organization.")
        return "organization", user.organization_id
    return "user", user.id


def lock_owner(db: Session, owner_type: str, owner_id: str) -> None:
    """Serialize credit changes for one owner on Postgres. SQLite writes are already serialized."""
    if db.get_bind().dialect.name != "postgresql":
        return
    if owner_type == "user":
        db.execute(select(User.id).where(User.id == owner_id).with_for_update())
    else:
        db.execute(select(Organization.id).where(Organization.id == owner_id).with_for_update())


def balance(db: Session, owner_type: str, owner_id: str, service_code: str) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(CreditLedger.amount), 0)).where(
            CreditLedger.owner_type == owner_type,
            CreditLedger.owner_id == owner_id,
            CreditLedger.service_code == service_code,
        )
    )
    return int(total or 0)


def _add(
    db: Session,
    *,
    owner_type: str,
    owner_id: str,
    service_code: str,
    entry_type: str,
    amount: int,
    job_id: str | None,
    note: str,
    actor_id: str | None,
) -> CreditLedger:
    row = CreditLedger(
        id=new_id(),
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type=entry_type,
        amount=amount,
        job_id=job_id,
        note=note[:400],
        created_by_user_id=actor_id,
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def grant(
    db: Session,
    *,
    owner_type: str,
    owner_id: str,
    service_code: str,
    quantity: int,
    actor_id: str | None,
    note: str = "",
) -> None:
    if quantity < 1:
        raise PlatformError(400, "Credit quantity must be at least 1.")
    lock_owner(db, owner_type, owner_id)
    _add(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type="purchase",
        amount=quantity,
        job_id=None,
        note=note,
        actor_id=actor_id,
    )


def adjust(
    db: Session,
    *,
    owner_type: str,
    owner_id: str,
    service_code: str,
    amount: int,
    actor_id: str,
    note: str,
) -> int:
    if amount == 0:
        raise PlatformError(400, "Adjustment amount cannot be zero.")
    if not note.strip():
        raise PlatformError(400, "An adjustment needs a note.")
    lock_owner(db, owner_type, owner_id)
    current = balance(db, owner_type, owner_id, service_code)
    if current + amount < 0:
        raise PlatformError(409, "That adjustment would make the balance negative.")
    _add(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type="adjustment",
        amount=amount,
        job_id=None,
        note=note,
        actor_id=actor_id,
    )
    return current + amount


def _count(db: Session, job_id: str, entry_type: str) -> int:
    total = db.scalar(
        select(func.count(CreditLedger.id)).where(
            CreditLedger.job_id == job_id,
            CreditLedger.entry_type == entry_type,
        )
    )
    return int(total or 0)


def hold(
    db: Session,
    *,
    owner_type: str,
    owner_id: str,
    service_code: str,
    job_id: str,
    actor_id: str,
) -> None:
    lock_owner(db, owner_type, owner_id)
    if balance(db, owner_type, owner_id, service_code) < 1:
        raise PlatformError(409, "There is no remaining credit for this service.")
    if _count(db, job_id, "hold") > _count(db, job_id, "release"):
        raise PlatformError(409, "This run already has a credit hold.")
    _add(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type="hold",
        amount=-1,
        job_id=job_id,
        note="Hold for a run",
        actor_id=actor_id,
    )


def capture(db: Session, job_id: str, owner_type: str, owner_id: str, service_code: str) -> None:
    if _count(db, job_id, "capture"):
        return
    _add(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type="capture",
        amount=0,
        job_id=job_id,
        note="Run completed",
        actor_id=None,
    )


def release(db: Session, job_id: str, owner_type: str, owner_id: str, service_code: str) -> None:
    holds = _count(db, job_id, "hold")
    releases = _count(db, job_id, "release")
    if holds <= releases or _count(db, job_id, "capture"):
        return
    _add(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        service_code=service_code,
        entry_type="release",
        amount=1,
        job_id=job_id,
        note="Run failed before a report was stored",
        actor_id=None,
    )
