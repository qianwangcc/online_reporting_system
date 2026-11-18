from __future__ import annotations

from sqlalchemy import and_, false, or_
from sqlalchemy.orm import Session

from platform_core.models import Case, User


def permissions_of(user: User) -> set[str]:
    found: set[str] = set()
    for role in user.roles:
        if role.active:
            found.update(role.permissions or [])
    return found


def can_see_case(user: User, perms: set[str], case: Case) -> bool:
    if "jobs.read_all" in perms:
        return True
    if "cases.own" in perms and case.owner_type == "user" and case.owner_id == user.id:
        return True
    if (
        "cases.org" in perms
        and user.organization_id
        and case.owner_type == "organization"
        and case.owner_id == user.organization_id
    ):
        return True
    return False


def visible_case_clause(user: User, perms: set[str]):
    if "jobs.read_all" in perms:
        return true_clause()
    parts = []
    if "cases.own" in perms:
        parts.append(and_(Case.owner_type == "user", Case.owner_id == user.id))
    if "cases.org" in perms and user.organization_id:
        parts.append(and_(Case.owner_type == "organization", Case.owner_id == user.organization_id))
    if not parts:
        return false()
    return or_(*parts)


def true_clause():
    return Case.id.is_not(None)


def load_visible_case(db: Session, user: User, perms: set[str], case_id: str) -> Case | None:
    case = db.get(Case, case_id)
    if case is None or not can_see_case(user, perms, case):
        return None
    return case


def assert_role_for_user(role, user: User, *, invite: bool) -> None:
    from platform_core.errors import PlatformError

    if not role.active:
        raise PlatformError(400, "That role is not active.")
    if invite:
        if role.account_type != "business":
            raise PlatformError(400, "You can only assign a business role inside your organization.")
        return
    if role.account_type and role.account_type != user.account_type:
        raise PlatformError(400, "That role does not match this account type.")
