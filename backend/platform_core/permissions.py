"""Permission names the API knows how to enforce.

Role definitions in config choose from this set. A name that is not here is
rejected when the file is loaded, so a typo cannot silently grant access.
"""

from __future__ import annotations

PERMISSIONS: frozenset[str] = frozenset(
    {
        "cases.own",
        "cases.org",
        "orders.create",
        "reports.read",
        "actions.request",
        "ai.use",
        "users.create",
        "users.read",
        "users.assign_role",
        "users.invite_org",
        "orgs.manage",
        "jobs.read_all",
        "jobs.retry",
        "credits.adjust",
        "orders.read",
        "services.reload",
        "audit.read",
    }
)
