from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import current_user, get_ctx, get_db
from api.serialize import job_out
from platform_core.access import can_see_case, permissions_of, visible_case_clause
from platform_core.ai import answer_question, html_to_text
from platform_core.audit import audit
from platform_core.errors import PlatformError
from platform_core.jobs import queue_job, requeue_job
from platform_core.models import (
    AIConversation,
    AIMessage,
    ActionRequest,
    Case,
    Job,
    Report,
    Service,
    User,
)
from platform_core.runtime import AppContext
from platform_core.settings import utcnow
from plugins.registry import REGISTRY

router = APIRouter(prefix="/api", tags=["jobs"])


class JobIn(BaseModel):
    service_code: str
    intake: dict[str, str] = Field(default_factory=dict)
    # Kept for older clients; merged into intake when present.
    clinical_note: str | None = None


class ActionIn(BaseModel):
    action_code: str
    note: str = ""


class QuestionIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def _intake_for_service(service_code: str, payload: JobIn) -> dict[str, str]:
    plugin = REGISTRY.get(service_code)
    fields = list(plugin.intake_fields) if plugin else []
    allowed = {item.code: item for item in fields}
    raw = {str(key): str(value) for key, value in (payload.intake or {}).items()}
    if payload.clinical_note is not None and "clinical_note" not in raw:
        raw["clinical_note"] = payload.clinical_note
    cleaned: dict[str, str] = {}
    for code, value in raw.items():
        text = value.strip()
        if not text or code not in allowed:
            continue
        field = allowed[code]
        if field.kind == "select" and field.options and text not in field.options:
            raise PlatformError(400, f"Choose a valid value for {field.label}.")
        cleaned[code] = text[:2000]
    return cleaned


def _load_job(db: Session, user: User, job_id: str) -> tuple[Job, Case]:
    job = db.get(Job, job_id)
    if job is None:
        raise PlatformError(404, "Run was not found.")
    case = db.get(Case, job.case_id)
    if case is None or not can_see_case(user, permissions_of(user), case):
        raise PlatformError(404, "Run was not found.")
    return job, case


def _job_payload(db: Session, ctx: AppContext, user: User, job: Job, case: Case) -> dict:
    service = db.get(Service, job.service_code)
    reports = db.scalars(select(Report).where(Report.job_id == job.id).order_by(Report.kind)).all()
    actions = db.scalars(select(ActionRequest).where(ActionRequest.job_id == job.id)).all()
    perms = permissions_of(user)
    ai_on = _ai_available(ctx, service, job, perms)
    return job_out(
        job,
        service,
        case,
        list(reports),
        list(actions),
        ai_enabled=ai_on,
        disclaimer=ctx.config.ai.disclaimer,
    )


def _ai_available(ctx: AppContext, service: Service | None, job: Job, perms: set[str]) -> bool:
    config = ctx.config
    return bool(
        job.state == "succeeded"
        and service is not None
        and service.ai_enabled
        and config.features.ai_assistant
        and config.ai.enabled
        and "report" in config.ai.surfaces
        and "ai.use" in perms
    )


@router.post("/cases/{case_id}/jobs")
def start_job(
    case_id: str,
    payload: JobIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    case = db.get(Case, case_id)
    if case is None or not can_see_case(user, permissions_of(user), case):
        raise PlatformError(404, "Case was not found.")
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    service = db.get(Service, payload.service_code)
    if service is None or not service.active_in_config:
        raise PlatformError(404, "Service was not found.")
    intake = _intake_for_service(service.code, payload)
    job = queue_job(db, case=case, service=service, intake=intake, actor_id=user.id)
    return _job_payload(db, ctx, user, job, case)


@router.get("/jobs")
def list_jobs(
    status: str | None = None,
    service_code: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    perms = permissions_of(user)
    stmt = select(Job).join(Case, Job.case_id == Case.id).where(visible_case_clause(user, perms))
    if status:
        stmt = stmt.where(Job.state == status)
    if service_code:
        stmt = stmt.where(Job.service_code == service_code)
    jobs = db.scalars(stmt.order_by(Job.created_at.desc()).limit(200)).all()
    payload = []
    for job in jobs:
        case = db.get(Case, job.case_id)
        if case is not None:
            payload.append(_job_payload(db, ctx, user, job, case))
    return {"jobs": payload}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    job, case = _load_job(db, user, job_id)
    return _job_payload(db, ctx, user, job, case)


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    if "jobs.retry" not in permissions_of(user):
        raise PlatformError(403, "You do not have permission for this action.")
    job, case = _load_job(db, user, job_id)
    requeue_job(db, job, user.id)
    return _job_payload(db, ctx, user, job, case)


def _load_report(db: Session, user: User, report_id: str) -> tuple[Report, Job, Case]:
    report = db.get(Report, report_id)
    if report is None:
        raise PlatformError(404, "Report was not found.")
    job, case = _load_job(db, user, report.job_id)
    perms = permissions_of(user)
    if "reports.read" not in perms and "jobs.read_all" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    return report, job, case


@router.get("/reports/{report_id}")
def view_report(report_id: str, user: User = Depends(current_user), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    report, _job, _case = _load_report(db, user, report_id)
    data = ctx.storage.get(report.object_key)
    audit(db, actor_id=user.id, action="report.view", entity_type="report", entity_id=report.id, detail={"kind": report.kind})
    if report.kind == "html":
        return Response(content=data, media_type="text/html")
    return Response(content=data, media_type="application/pdf")


@router.get("/reports/{report_id}/file")
def download_report(report_id: str, user: User = Depends(current_user), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    report, _job, _case = _load_report(db, user, report_id)
    data = ctx.storage.get(report.object_key)
    audit(db, actor_id=user.id, action="report.download", entity_type="report", entity_id=report.id, detail={"kind": report.kind})
    filename = f"report-{report.id[:8]}.{report.kind if report.kind == 'pdf' else 'html'}"
    media = "text/html" if report.kind == "html" else "application/pdf"
    return Response(content=data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/jobs/{job_id}/actions")
def request_action(
    job_id: str,
    payload: ActionIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    if "actions.request" not in permissions_of(user):
        raise PlatformError(403, "You do not have permission for this action.")
    job, case = _load_job(db, user, job_id)
    if job.state != "succeeded":
        raise PlatformError(409, "Follow-up is available after the run succeeds.")
    service = db.get(Service, job.service_code)
    code = payload.action_code.strip()
    if service is None or code not in (service.actions or []):
        raise PlatformError(409, "That follow-up is not available for this service.")
    if code == "genetic_counseling" and not ctx.config.features.genetic_counseling:
        raise PlatformError(409, "Genetic counseling is not available.")
    existing = db.scalar(
        select(ActionRequest).where(ActionRequest.job_id == job.id, ActionRequest.action_code == code)
    )
    if existing is not None:
        return _job_payload(db, ctx, user, job, case)
    note = payload.note.strip()[:1000]
    db.add(
        ActionRequest(
            job_id=job.id,
            action_code=code,
            status="requested",
            note=note,
            created_by_user_id=user.id,
        )
    )
    audit(db, actor_id=user.id, action="action.request", entity_type="job", entity_id=job.id, detail={"action_code": code})
    db.flush()
    return _job_payload(db, ctx, user, job, case)


@router.post("/actions/{action_id}/acknowledge")
def acknowledge_action(
    action_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    if "jobs.read_all" not in permissions_of(user):
        raise PlatformError(403, "You do not have permission for this action.")
    action = db.get(ActionRequest, action_id)
    if action is None:
        raise PlatformError(404, "Request was not found.")
    job, case = _load_job(db, user, action.job_id)
    if action.status == "requested":
        action.status = "acknowledged"
        action.acknowledged_by_user_id = user.id
        action.acknowledged_at = utcnow()
        audit(db, actor_id=user.id, action="action.acknowledge", entity_type="action_request", entity_id=action.id, detail={})
    return _job_payload(db, ctx, user, job, case)


@router.get("/jobs/{job_id}/ai")
def list_ai(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    job, _case = _load_job(db, user, job_id)
    _require_ai(db, ctx, user, job)
    conversation = db.scalar(select(AIConversation).where(AIConversation.job_id == job.id))
    messages = []
    if conversation is not None:
        rows = db.scalars(
            select(AIMessage).where(AIMessage.conversation_id == conversation.id).order_by(AIMessage.created_at)
        ).all()
        messages = [{"role": row.role, "content": row.content, "created_at": row.created_at.isoformat(timespec="seconds") + "Z"} for row in rows]
    return {"disclaimer": ctx.config.ai.disclaimer, "messages": messages}


@router.post("/jobs/{job_id}/ai")
def ask_ai(
    job_id: str,
    payload: QuestionIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    job, case = _load_job(db, user, job_id)
    _require_ai(db, ctx, user, job)
    report = db.scalar(select(Report).where(Report.job_id == job.id, Report.kind == "html"))
    if report is None:
        raise PlatformError(409, "The report is not available yet.")
    report_text = html_to_text(ctx.storage.get(report.object_key))
    reply = answer_question(ctx.config, ctx.settings, report_text, payload.message.strip())
    conversation = db.scalar(select(AIConversation).where(AIConversation.job_id == job.id))
    if conversation is None:
        conversation = AIConversation(case_id=case.id, job_id=job.id)
        db.add(conversation)
        db.flush()
    db.add(AIMessage(conversation_id=conversation.id, user_id=user.id, role="user", content=payload.message.strip()))
    db.add(AIMessage(conversation_id=conversation.id, user_id=None, role="assistant", content=reply))
    audit(
        db,
        actor_id=user.id,
        action="ai.question",
        entity_type="job",
        entity_id=job.id,
        detail={"conversation_id": conversation.id},
    )
    return {"disclaimer": ctx.config.ai.disclaimer, "role": "assistant", "content": reply}


def _require_ai(db: Session, ctx: AppContext, user: User, job: Job) -> None:
    service = db.get(Service, job.service_code)
    if not _ai_available(ctx, service, job, permissions_of(user)):
        raise PlatformError(409, "The assistant is not available for this report.")
