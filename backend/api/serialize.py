from __future__ import annotations

from platform_core.access import permissions_of
from platform_core.catalog import accepting_jobs
from platform_core.models import (
    ActionRequest,
    Case,
    Job,
    Order,
    OrderLine,
    Organization,
    Report,
    Role,
    Service,
    StoredFile,
    User,
)
from platform_core.platform_config import PlatformConfig
from platform_core.settings import isoformat_utc
from plugins.registry import REGISTRY


def user_out(user: User) -> dict:
    organization = None
    if user.organization is not None:
        organization = {"id": user.organization.id, "name": user.organization.name}
    return {
        "id": user.id,
        "email": user.email,
        "account_type": user.account_type,
        "organization": organization,
        "roles": [role.code for role in user.roles if role.active],
        "permissions": sorted(permissions_of(user)),
        "is_active": user.is_active,
        "created_at": isoformat_utc(user.created_at),
    }


def me_out(user: User, config: PlatformConfig) -> dict:
    payload = user_out(user)
    payload["features"] = {
        "checkout": config.features.checkout,
        "clinical_use_banner": config.features.clinical_use_banner,
        "genetic_counseling": config.features.genetic_counseling,
        "ai_assistant": config.features.ai_assistant and config.ai.enabled,
    }
    vcf_kind = config.input_kinds.vcf_single_sample
    payload["upload"] = {
        "mode": config.storage.upload_mode,
        "max_upload_mb": config.storage.max_upload_mb,
        "vcf": {
            "genome_builds": list(vcf_kind.genome_builds),
            "panels": list(vcf_kind.panels),
        },
    }
    payload["ai_disclaimer"] = config.ai.disclaimer
    return payload


def service_out(service: Service) -> dict:
    plugin = REGISTRY.get(service.code)
    fields = list(plugin.intake_fields) if plugin else []
    return {
        "code": service.code,
        "display_name": service.display_name,
        "price": service.price,
        "estimated_minutes": service.estimated_minutes,
        "ai": bool(service.ai_enabled),
        "actions": list(service.actions or []),
        "input": service.input_kind,
        "intake_fields": [item.as_dict() for item in fields],
        "required_intake": list(plugin.required_intake) if plugin else [],
        "accepting_jobs": accepting_jobs(service),
        "enabled": bool(service.enabled and service.active_in_config),
    }


def order_out(order: Order, lines: list[OrderLine]) -> dict:
    return {
        "id": order.id,
        "owner_type": order.owner_type,
        "owner_id": order.owner_id,
        "status": order.status,
        "total_amount": order.total_amount,
        "payment_reference": order.payment_reference,
        "created_at": isoformat_utc(order.created_at),
        "lines": [
            {
                "service_code": line.service_code,
                "quantity": line.quantity,
                "unit_price": line.unit_price,
            }
            for line in lines
        ],
    }


def case_out(case: Case, vcf: StoredFile | None, job_count: int) -> dict:
    return {
        "id": case.id,
        "owner_type": case.owner_type,
        "owner_id": case.owner_id,
        "external_task_id": case.external_task_id,
        "subject_name": case.subject_name,
        "subject_dob": case.subject_dob,
        "subject_contact": case.subject_contact,
        "label": case.subject_name or case.external_task_id or case.id,
        "created_at": isoformat_utc(case.created_at),
        "vcf": None
        if vcf is None
        else {
            "id": vcf.id,
            "original_name": vcf.original_name,
            "sample_name": vcf.sample_name,
            "genome_build": vcf.genome_build,
            "panel": vcf.panel,
            "size_bytes": vcf.size_bytes,
        },
        "job_count": job_count,
    }


def job_out(
    job: Job,
    service: Service | None,
    case: Case | None,
    reports: list[Report],
    actions: list[ActionRequest],
    *,
    ai_enabled: bool,
    disclaimer: str,
) -> dict:
    return {
        "id": job.id,
        "case_id": job.case_id,
        "case_label": None if case is None else (case.subject_name or case.external_task_id or case.id),
        "service_code": job.service_code,
        "service_name": service.display_name if service else job.service_code,
        "state": job.state,
        "intake": job.intake or {},
        "error_message": job.error_message,
        "expected_ready_at": isoformat_utc(job.expected_ready_at),
        "started_at": isoformat_utc(job.started_at),
        "finished_at": isoformat_utc(job.finished_at),
        "created_at": isoformat_utc(job.created_at),
        "reports": [{"id": report.id, "kind": report.kind} for report in reports],
        "available_actions": list(service.actions or []) if service is not None else [],
        "actions": [
            {
                "id": action.id,
                "action_code": action.action_code,
                "status": action.status,
                "note": action.note,
                "created_at": isoformat_utc(action.created_at),
                "acknowledged_at": isoformat_utc(action.acknowledged_at),
            }
            for action in actions
        ],
        "ai": {"enabled": ai_enabled, "disclaimer": disclaimer},
    }


def role_out(role: Role) -> dict:
    return {
        "code": role.code,
        "account_type": role.account_type,
        "permissions": list(role.permissions or []),
        "active": role.active,
    }


def org_out(org: Organization, member_count: int) -> dict:
    return {"id": org.id, "name": org.name, "member_count": member_count, "created_at": isoformat_utc(org.created_at)}
