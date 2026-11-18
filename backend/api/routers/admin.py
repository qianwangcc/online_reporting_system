from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.deps import get_ctx, get_db, require
from api.routers.auth import normalize_email
from api.serialize import org_out, role_out, service_out, user_out
from platform_core.access import assert_role_for_user
from platform_core.audit import audit
from platform_core.credits import adjust
from platform_core.errors import PlatformError
from platform_core.models import AuditEvent, CreditLedger, Job, Organization, Role, Service, User
from platform_core.platform_config import sync_config
from platform_core.runtime import AppContext
from platform_core.security import hash_password
from platform_core.settings import isoformat_utc

router = APIRouter(prefix="/api", tags=["admin"])


class OrganizationIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class UserIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=200)
    account_type: str
    organization_id: str | None = None
    role_codes: list[str] = Field(default_factory=list)


class RoleAssign(BaseModel):
    role_code: str


class CreditAdjust(BaseModel):
    owner_type: str
    owner_id: str
    service_code: str
    amount: int
    note: str = Field(min_length=1, max_length=400)


class InviteIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=200)
    role_code: str = "partner_member"


def _assign(db: Session, user: User, role: Role, *, invite: bool, actor_id: str) -> None:
    assert_role_for_user(role, user, invite=invite)
    if role not in user.roles:
        user.roles.append(role)
    audit(
        db,
        actor_id=actor_id,
        action="role.assign",
        entity_type="user",
        entity_id=user.id,
        detail={"role": role.code},
    )


@router.get("/admin/summary")
def summary(db: Session = Depends(get_db), _user: User = Depends(require("jobs.read_all"))):
    users = int(db.scalar(select(func.count(User.id))) or 0)
    users_active = int(db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0)
    users_inactive = users - users_active
    users_public = int(db.scalar(select(func.count(User.id)).where(User.account_type == "public")) or 0)
    users_business = int(db.scalar(select(func.count(User.id)).where(User.account_type == "business")) or 0)
    organizations = int(db.scalar(select(func.count(Organization.id))) or 0)
    counts = dict.fromkeys(["draft", "queued", "running", "succeeded", "failed"], 0)
    for state, total in db.execute(select(Job.state, func.count(Job.id)).group_by(Job.state)):
        counts[state] = int(total)
    outstanding = []
    rows = db.execute(
        select(
            CreditLedger.owner_type,
            CreditLedger.owner_id,
            CreditLedger.service_code,
            func.sum(CreditLedger.amount),
        ).group_by(CreditLedger.owner_type, CreditLedger.owner_id, CreditLedger.service_code)
    )
    for owner_type, owner_id, service_code, total in rows:
        if int(total or 0) != 0:
            outstanding.append(
                {
                    "owner_type": owner_type,
                    "owner_id": owner_id,
                    "service_code": service_code,
                    "balance": int(total),
                }
            )
    services = db.scalars(select(Service).order_by(Service.display_name)).all()
    return {
        "users": users,
        "users_by_status": {"active": users_active, "inactive": users_inactive},
        "users_by_account_type": {"public": users_public, "business": users_business},
        "organizations": organizations,
        "jobs_by_status": counts,
        "credits_outstanding": outstanding,
        "services": [service_out(service) for service in services],
    }


@router.get("/admin/roles")
def list_roles(db: Session = Depends(get_db), _user: User = Depends(require("users.read"))):
    roles = db.scalars(select(Role).order_by(Role.code)).all()
    return {"roles": [role_out(role) for role in roles]}


@router.get("/admin/users")
def list_users(db: Session = Depends(get_db), _user: User = Depends(require("users.read"))):
    users = db.scalars(select(User).order_by(User.created_at.desc()).limit(500)).all()
    return {"users": [user_out(user) for user in users]}


@router.post("/admin/users")
def create_user(payload: UserIn, actor: User = Depends(require("users.create")), db: Session = Depends(get_db)):
    if payload.account_type not in {"public", "business"}:
        raise PlatformError(400, "Account type must be public or business.")
    email = normalize_email(payload.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise PlatformError(409, "An account with this email already exists.")
    organization_id = payload.organization_id
    if payload.account_type == "business":
        if not organization_id or db.get(Organization, organization_id) is None:
            raise PlatformError(400, "Choose an organization for a business account.")
    else:
        organization_id = None
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        account_type=payload.account_type,
        organization_id=organization_id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    for code in payload.role_codes:
        role = db.scalar(select(Role).where(Role.code == code))
        if role is None:
            raise PlatformError(400, f"Role '{code}' was not found.")
        _assign(db, user, role, invite=False, actor_id=actor.id)
    audit(db, actor_id=actor.id, action="user.create", entity_type="user", entity_id=user.id, detail={})
    return user_out(user)


@router.post("/admin/users/{user_id}/roles")
def assign_role(
    user_id: str,
    payload: RoleAssign,
    actor: User = Depends(require("users.assign_role")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    role = db.scalar(select(Role).where(Role.code == payload.role_code))
    if user is None or role is None:
        raise PlatformError(404, "User or role was not found.")
    _assign(db, user, role, invite=False, actor_id=actor.id)
    return user_out(user)


@router.delete("/admin/users/{user_id}/roles/{role_code}")
def remove_role(
    user_id: str,
    role_code: str,
    actor: User = Depends(require("users.assign_role")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    role = db.scalar(select(Role).where(Role.code == role_code))
    if user is None or role is None:
        raise PlatformError(404, "User or role was not found.")
    if role in user.roles:
        user.roles.remove(role)
    audit(db, actor_id=actor.id, action="role.remove", entity_type="user", entity_id=user.id, detail={"role": role_code})
    return user_out(user)


@router.get("/admin/organizations")
def list_organizations(db: Session = Depends(get_db), _user: User = Depends(require("users.read"))):
    orgs = db.scalars(select(Organization).order_by(Organization.name)).all()
    payload = []
    for org in orgs:
        count = int(db.scalar(select(func.count(User.id)).where(User.organization_id == org.id)) or 0)
        payload.append(org_out(org, count))
    return {"organizations": payload}


@router.post("/admin/organizations")
def create_organization(
    payload: OrganizationIn,
    actor: User = Depends(require("orgs.manage")),
    db: Session = Depends(get_db),
):
    org = Organization(name=payload.name.strip())
    db.add(org)
    db.flush()
    audit(db, actor_id=actor.id, action="org.create", entity_type="organization", entity_id=org.id, detail={})
    return org_out(org, 0)


@router.post("/admin/credits")
def adjust_credits(payload: CreditAdjust, actor: User = Depends(require("credits.adjust")), db: Session = Depends(get_db)):
    owner_id = payload.owner_id.strip()
    if payload.owner_type == "user":
        user = db.get(User, owner_id)
        if user is None and "@" in owner_id:
            user = db.scalar(select(User).where(User.email == owner_id.lower()))
        if user is None:
            raise PlatformError(404, "User was not found. Use the user id from the Users table, or the account email.")
        owner_id = user.id
    elif payload.owner_type == "organization":
        if db.get(Organization, owner_id) is None:
            raise PlatformError(404, "Organization was not found. Use the organization id.")
    else:
        raise PlatformError(400, "Owner type must be user or organization.")
    if db.get(Service, payload.service_code) is None:
        raise PlatformError(404, "Service was not found.")
    updated = adjust(
        db,
        owner_type=payload.owner_type,
        owner_id=owner_id,
        service_code=payload.service_code,
        amount=payload.amount,
        actor_id=actor.id,
        note=payload.note,
    )
    audit(
        db,
        actor_id=actor.id,
        action="credit.adjust",
        entity_type=payload.owner_type,
        entity_id=owner_id,
        detail={"service_code": payload.service_code, "amount": payload.amount},
    )
    return {"balance": updated, "owner_type": payload.owner_type, "owner_id": owner_id}


@router.post("/admin/reload")
def reload_config(actor: User = Depends(require("services.reload")), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    config = ctx.read_config()
    sync_config(db, config)
    audit(db, actor_id=actor.id, action="config.reload", entity_type="config", entity_id="platform", detail={})
    services = db.scalars(select(Service).order_by(Service.display_name)).all()
    return {"services": [service_out(service) for service in services]}


@router.get("/admin/audit")
def list_audit(db: Session = Depends(get_db), _user: User = Depends(require("audit.read"))):
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(200)).all()
    payload = []
    for event in events:
        actor = db.get(User, event.actor_user_id) if event.actor_user_id else None
        payload.append(
            {
                "id": event.id,
                "action": event.action,
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "actor_email": None if actor is None else actor.email,
                "detail": event.detail or {},
                "created_at": isoformat_utc(event.created_at),
            }
        )
    return {"events": payload}


@router.get("/org/members")
def list_members(user: User = Depends(require("cases.org")), db: Session = Depends(get_db)):
    if not user.organization_id:
        raise PlatformError(400, "This account is not attached to an organization.")
    members = db.scalars(select(User).where(User.organization_id == user.organization_id).order_by(User.email)).all()
    return {"members": [user_out(member) for member in members]}


@router.post("/org/members")
def invite_member(payload: InviteIn, actor: User = Depends(require("users.invite_org")), db: Session = Depends(get_db)):
    if not actor.organization_id:
        raise PlatformError(400, "This account is not attached to an organization.")
    email = normalize_email(payload.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise PlatformError(409, "An account with this email already exists.")
    role = db.scalar(select(Role).where(Role.code == payload.role_code))
    if role is None:
        raise PlatformError(400, "That role was not found.")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        account_type="business",
        organization_id=actor.organization_id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    _assign(db, user, role, invite=True, actor_id=actor.id)
    audit(db, actor_id=actor.id, action="user.invite", entity_type="user", entity_id=user.id, detail={})
    return user_out(user)
