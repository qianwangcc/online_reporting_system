from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from platform_core.audit import audit
from platform_core.catalog import accepting_jobs
from platform_core.credits import capture, hold, release
from platform_core.errors import PlatformError
from platform_core.files import summarize_stored_vcf
from platform_core.models import Case, Job, Report, Service, StoredFile, new_id
from platform_core.runtime import AppContext
from platform_core.settings import utcnow
from plugins.base import JobContext
from plugins.registry import REGISTRY

logger = logging.getLogger(__name__)
REPORT_MAX_BYTES = 20 * 1024 * 1024


def queue_job(
    db: Session,
    *,
    case: Case,
    service: Service,
    intake: dict,
    actor_id: str,
) -> Job:
    if not accepting_jobs(service):
        raise PlatformError(409, "This service is not accepting runs.")
    plugin = REGISTRY.get(service.code)
    if plugin is None:
        raise PlatformError(409, "This service is not accepting runs.")
    for item in plugin.intake_fields:
        if item.required and not str(intake.get(item.code) or "").strip():
            raise PlatformError(400, f"Enter a {item.label.lower()} for this service.")
    stored = db.scalar(select(StoredFile).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf"))
    if stored is None:
        raise PlatformError(409, "Upload a VCF before starting a run.")
    job = Job(
        case_id=case.id,
        service_code=service.code,
        state="queued",
        intake={key: str(value)[:2000] for key, value in intake.items()},
        created_by_user_id=actor_id,
    )
    db.add(job)
    db.flush()
    hold(
        db,
        owner_type=case.owner_type,
        owner_id=case.owner_id,
        service_code=service.code,
        job_id=job.id,
        actor_id=actor_id,
    )
    audit(db, actor_id=actor_id, action="job.queue", entity_type="job", entity_id=job.id, detail={"service": service.code})
    return job


def requeue_job(db: Session, job: Job, actor_id: str) -> Job:
    if job.state != "failed":
        raise PlatformError(409, "Only a failed run can be retried.")
    if db.scalar(select(Report.id).where(Report.job_id == job.id)):
        raise PlatformError(409, "This run already has a report.")
    case = db.get(Case, job.case_id)
    if case is None:
        raise PlatformError(404, "Case was not found.")
    service = db.get(Service, job.service_code)
    if service is None or not accepting_jobs(service):
        raise PlatformError(409, "This service is not accepting runs.")
    hold(
        db,
        owner_type=case.owner_type,
        owner_id=case.owner_id,
        service_code=job.service_code,
        job_id=job.id,
        actor_id=actor_id,
    )
    job.state = "queued"
    job.error_message = None
    job.started_at = None
    job.finished_at = None
    job.expected_ready_at = None
    audit(db, actor_id=actor_id, action="job.retry", entity_type="job", entity_id=job.id, detail={})
    return job


def take_job(ctx: AppContext, service_codes: list[str]) -> str | None:
    if not service_codes:
        return None
    db = ctx.session_factory()
    try:
        stmt = (
            select(Job)
            .where(Job.state == "queued", Job.service_code.in_(service_codes))
            .order_by(Job.created_at)
            .limit(1)
        )
        if db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)
        job = db.scalars(stmt).first()
        if job is None:
            db.rollback()
            return None
        service = db.get(Service, job.service_code)
        wait = _wait_seconds(ctx, service)
        now = utcnow()
        result = db.execute(
            update(Job)
            .where(Job.id == job.id, Job.state == "queued")
            .values(
                state="running",
                started_at=now,
                expected_ready_at=now + timedelta(seconds=wait),
                error_message=None,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            return None
        job_id = job.id
        db.commit()
        return job_id
    finally:
        db.close()


def run_job(ctx: AppContext, job_id: str) -> None:
    db = ctx.session_factory()
    failed: Exception | None = None
    snapshot: dict | None = None
    banner = False
    try:
        job = db.get(Job, job_id)
        if job is None or job.state not in {"queued", "running"}:
            return
        service = db.get(Service, job.service_code)
        if service is None:
            _mark_failed(db, job, PlatformError(409, "This service is no longer available."))
            db.commit()
            return
        if job.state == "queued":
            now = utcnow()
            job.state = "running"
            job.started_at = now
            job.expected_ready_at = now + timedelta(seconds=_wait_seconds(ctx, service))
            job.error_message = None
            db.commit()
        case = db.get(Case, job.case_id)
        stored = None
        if case is not None:
            stored = db.scalar(select(StoredFile).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf"))
        if case is None or stored is None:
            _mark_failed(db, job, PlatformError(409, "The VCF for this case is missing."))
            db.commit()
            return
        snapshot = {
            "job_id": job.id,
            "case_id": case.id,
            "service_code": job.service_code,
            "display_name": service.display_name,
            "executor": service.executor,
            "object_key": stored.object_key,
            "original_name": stored.original_name,
            "genome_build": stored.genome_build or "",
            "panel": stored.panel or "",
            "sample_name": stored.sample_name or "",
            "checksum_sha256": stored.checksum_sha256 or "",
            "size_bytes": int(stored.size_bytes or 0),
            "intake": dict(job.intake or {}),
            "case_label": case.subject_name or case.external_task_id or case.id,
            "case_subject_name": case.subject_name,
            "case_subject_contact": case.subject_contact,
            "case_subject_dob": case.subject_dob,
            "case_external_task_id": case.external_task_id,
            "owner_type": case.owner_type,
            "owner_id": case.owner_id,
            "wait": _wait_seconds(ctx, service),
        }
        banner = ctx.read_config().features.clinical_use_banner
    except Exception as exc:
        db.rollback()
        failed = exc
    finally:
        db.close()
    if failed is not None or snapshot is None:
        if failed is not None:
            _fail_job(ctx, job_id, failed)
        return

    try:
        summary, _size = summarize_stored_vcf(ctx.storage, snapshot["object_key"])
        plugin = REGISTRY.get(snapshot["service_code"])
        if plugin is None:
            raise PlatformError(409, "This service is not accepting runs.")
        job_ctx = JobContext(
            service_code=snapshot["service_code"],
            display_name=snapshot["display_name"],
            object_key=snapshot["object_key"],
            summary=summary,
            intake=snapshot["intake"],
            case_label=snapshot["case_label"],
            original_name=snapshot["original_name"],
            banner=banner,
            wait_seconds=snapshot["wait"],
            genome_build=snapshot["genome_build"],
            panel=snapshot["panel"],
            job_id=snapshot["job_id"],
            case_id=snapshot["case_id"],
            sample_name=snapshot["sample_name"],
            checksum_sha256=snapshot["checksum_sha256"],
            size_bytes=snapshot["size_bytes"],
            case_subject_name=snapshot["case_subject_name"],
            case_subject_contact=snapshot["case_subject_contact"],
            case_subject_dob=snapshot["case_subject_dob"],
            case_external_task_id=snapshot["case_external_task_id"],
            storage=ctx.storage,
            work_root=Path(ctx.settings.module_work_root),
            modules_root=Path(ctx.settings.scientific_modules_root),
        )
        if snapshot["executor"] == "pipeline":
            artifacts = plugin.execute_pipeline(job_ctx)
        else:
            artifacts = plugin.execute_stub(job_ctx)
        stored_reports: list[tuple[str, str, int]] = []
        for artifact in artifacts:
            key = f"reports/{job_id}/{artifact.kind}/{new_id()}"
            size, _digest = ctx.storage.put_stream(key, [artifact.content], REPORT_MAX_BYTES)
            stored_reports.append((artifact.kind, key, size))
    except Exception as exc:
        _fail_job(ctx, job_id, exc)
        return

    db = ctx.session_factory()
    try:
        job = db.get(Job, job_id)
        if job is None or job.state == "succeeded":
            return
        for kind, key, size in stored_reports:
            db.add(Report(job_id=job.id, kind=kind, object_key=key, size_bytes=size))
        capture(db, job.id, snapshot["owner_type"], snapshot["owner_id"], snapshot["service_code"])
        job.state = "succeeded"
        job.finished_at = utcnow()
        job.error_message = None
        audit(db, actor_id=None, action="job.succeed", entity_type="job", entity_id=job.id, detail={})
        db.commit()
    except Exception as exc:
        db.rollback()
        _fail_job(ctx, job_id, exc)
    finally:
        db.close()


def _wait_seconds(ctx: AppContext, service: Service | None) -> int:
    if ctx.settings.stub_wait_seconds is not None:
        return max(0, ctx.settings.stub_wait_seconds)
    minutes = service.estimated_minutes if service is not None else 1
    return max(0, minutes * 60)


def _mark_failed(db: Session, job: Job, exc: Exception) -> None:
    case = db.get(Case, job.case_id)
    has_report = db.scalar(select(Report.id).where(Report.job_id == job.id))
    if case is not None and not has_report:
        release(db, job.id, case.owner_type, case.owner_id, job.service_code)
    job.state = "failed"
    job.finished_at = utcnow()
    job.error_message = _error_text(exc)


def _fail_job(ctx: AppContext, job_id: str, exc: Exception) -> None:
    logger.error("job %s failed (%s)", job_id, type(exc).__name__)
    db = ctx.session_factory()
    try:
        job = db.get(Job, job_id)
        if job is None or job.state == "succeeded":
            return
        _mark_failed(db, job, exc)
        db.commit()
    except Exception:
        db.rollback()
        logger.error("job %s could not be marked failed", job_id)
    finally:
        db.close()


def _error_text(exc: Exception) -> str:
    if isinstance(exc, PlatformError):
        return exc.message[:400]
    return f"The analysis could not be completed ({type(exc).__name__})."
