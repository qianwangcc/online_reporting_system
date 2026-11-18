from __future__ import annotations

from sqlalchemy.orm import Session

from platform_core.models import AuditEvent


def audit(
    db: Session,
    *,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail or {},
        )
    )
