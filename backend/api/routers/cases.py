from __future__ import annotations

import tempfile
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.deps import current_user, get_ctx, get_db
from api.serialize import case_out
from platform_core.access import can_see_case, permissions_of, visible_case_clause
from platform_core.audit import audit
from platform_core.credits import owner_for_user
from platform_core.errors import PlatformError
from platform_core.files import accept_vcf, reuse_vcf
from platform_core.models import Case, Job, StoredFile, UploadTicket, User, new_id
from platform_core.runtime import AppContext
from platform_core.security import hash_token, new_token
from platform_core.settings import isoformat_utc, utcnow

router = APIRouter(prefix="/api", tags=["cases"])


class CaseIn(BaseModel):
    subject_name: str | None = None
    subject_dob: str | None = None
    subject_contact: str | None = None
    external_task_id: str | None = None


class CompleteUpload(BaseModel):
    ticket: str
    original_name: str = "upload.vcf"
    genome_build: str
    panel: str


class ReuseVcfIn(BaseModel):
    source_file_id: str


def _can_open_cases(user: User) -> None:
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms and "jobs.read_all" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")


def _load_case(db: Session, user: User, case_id: str) -> Case:
    case = db.get(Case, case_id)
    if case is None or not can_see_case(user, permissions_of(user), case):
        raise PlatformError(404, "Case was not found.")
    return case


def _quota_bytes(ctx: AppContext) -> int:
    return int(ctx.config.storage.quota_gb_per_owner * 1_000_000_000)


def _max_bytes(ctx: AppContext) -> int:
    return ctx.config.storage.max_upload_mb * 1024 * 1024


@router.post("/cases")
def create_case(payload: CaseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    owner_type, owner_id = owner_for_user(user)
    name = (payload.subject_name or "").strip()
    contact = (payload.subject_contact or "").strip()
    task_id = (payload.external_task_id or "").strip()
    dob = (payload.subject_dob or "").strip()
    if user.account_type == "business":
        if not task_id:
            raise PlatformError(400, "Enter a task id.")
    elif not name or not contact:
        raise PlatformError(400, "Enter the person's name and contact.")
    if task_id and not all(char.isalnum() or char in "-_." for char in task_id):
        raise PlatformError(400, "Use letters, numbers, dot, dash, or underscore in the task id.")
    if len(task_id) > 128:
        raise PlatformError(400, "Task id is too long.")
    if dob:
        from datetime import datetime

        try:
            datetime.strptime(dob, "%Y-%m-%d")
        except ValueError as exc:
            raise PlatformError(400, "Date of birth must be YYYY-MM-DD.") from exc
    case = Case(
        owner_type=owner_type,
        owner_id=owner_id,
        external_task_id=task_id or None,
        subject_name=name or None,
        subject_dob=dob or None,
        subject_contact=contact or None,
        created_by_user_id=user.id,
    )
    db.add(case)
    try:
        db.flush()
    except IntegrityError as exc:
        raise PlatformError(409, "That task id is already used.") from exc
    audit(db, actor_id=user.id, action="case.create", entity_type="case", entity_id=case.id, detail={})
    return case_out(case, None, 0)


@router.get("/cases")
def list_cases(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _can_open_cases(user)
    perms = permissions_of(user)
    cases = db.scalars(
        select(Case).where(visible_case_clause(user, perms)).order_by(Case.created_at.desc()).limit(200)
    ).all()
    return {"cases": [_case_payload(db, case) for case in cases]}


@router.get("/vcfs")
def list_vcfs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Previously uploaded VCFs the user may reuse for a new case/run."""
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    rows = db.execute(
        select(StoredFile, Case)
        .join(Case, StoredFile.case_id == Case.id)
        .where(StoredFile.kind == "vcf", visible_case_clause(user, perms))
        .order_by(StoredFile.created_at.desc())
        .limit(200)
    ).all()
    # Prefer the newest file per checksum so the picker stays short when users rerun often.
    # Skip legacy rows that predate required genome/panel metadata.
    seen: set[str] = set()
    vcfs = []
    for stored, case in rows:
        if not (stored.genome_build or "").strip() or not (stored.panel or "").strip():
            continue
        key = stored.checksum_sha256 or stored.id
        if key in seen:
            continue
        seen.add(key)
        vcfs.append(
            {
                "id": stored.id,
                "case_id": case.id,
                "case_label": case.subject_name or case.external_task_id or case.id,
                "original_name": stored.original_name,
                "sample_name": stored.sample_name,
                "genome_build": stored.genome_build,
                "panel": stored.panel,
                "size_bytes": stored.size_bytes,
                "created_at": isoformat_utc(stored.created_at),
            }
        )
    return {"vcfs": vcfs}


@router.get("/cases/{case_id}")
def get_case(case_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = _load_case(db, user, case_id)
    return _case_payload(db, case)


def _case_payload(db: Session, case: Case) -> dict:
    vcf = db.scalar(select(StoredFile).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf"))
    job_count = int(db.scalar(select(func.count(Job.id)).where(Job.case_id == case.id)) or 0)
    return case_out(case, vcf, job_count)


@router.post("/cases/{case_id}/vcf/reuse")
def reuse_case_vcf(
    case_id: str,
    payload: ReuseVcfIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    case = _load_case(db, user, case_id)
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    source = db.get(StoredFile, payload.source_file_id.strip())
    if source is None or source.kind != "vcf":
        raise PlatformError(404, "That VCF was not found.")
    source_case = db.get(Case, source.case_id)
    if source_case is None or not can_see_case(user, perms, source_case):
        raise PlatformError(404, "That VCF was not found.")
    row = reuse_vcf(
        db,
        ctx.storage,
        case,
        source,
        quota_bytes=_quota_bytes(ctx),
    )
    audit(
        db,
        actor_id=user.id,
        action="vcf.reuse",
        entity_type="case",
        entity_id=case.id,
        detail={"file_id": row.id, "source_file_id": source.id},
    )
    return _case_payload(db, case)


@router.post("/cases/{case_id}/vcf")
def upload_vcf(
    case_id: str,
    request: Request,
    upload: UploadFile = File(...),
    genome_build: str = Form(...),
    panel: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    case = _load_case(db, user, case_id)
    if "jobs.read_all" in permissions_of(user) and "cases.own" not in permissions_of(user) and "cases.org" not in permissions_of(user):
        raise PlatformError(403, "You do not have permission for this action.")
    if db.scalar(select(StoredFile.id).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf")):
        raise PlatformError(409, "This case already has a VCF. Create another case to upload a different file.")
    key = f"vcf/{case.owner_type}/{case.owner_id}/{case.id}/{new_id()}.vcf"
    size, digest = ctx.storage.put_stream(key, _upload_chunks(upload), _max_bytes(ctx))
    row = accept_vcf(
        db,
        ctx.storage,
        case,
        quota_bytes=_quota_bytes(ctx),
        object_key=key,
        original_name=upload.filename or "upload.vcf",
        size_bytes=size,
        checksum=digest,
        genome_build=genome_build,
        panel=panel,
        config=ctx.config,
    )
    audit(
        db,
        actor_id=user.id,
        action="vcf.upload",
        entity_type="case",
        entity_id=case.id,
        detail={"file_id": row.id, "genome_build": row.genome_build, "panel": row.panel},
    )
    return _case_payload(db, case)


def _upload_chunks(upload: UploadFile):
    while True:
        block = upload.file.read(1024 * 1024)
        if not block:
            break
        yield block


@router.post("/cases/{case_id}/uploads")
def create_upload(
    case_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    case = _load_case(db, user, case_id)
    perms = permissions_of(user)
    if "cases.own" not in perms and "cases.org" not in perms:
        raise PlatformError(403, "You do not have permission for this action.")
    if db.scalar(select(StoredFile.id).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf")):
        raise PlatformError(409, "This case already has a VCF. Create another case to upload a different file.")
    token = new_token()
    key = f"vcf/{case.owner_type}/{case.owner_id}/{case.id}/{new_id()}.vcf"
    db.add(
        UploadTicket(
            token_hash=hash_token(token),
            case_id=case.id,
            object_key=key,
            expires_at=utcnow() + timedelta(hours=1),
        )
    )
    if ctx.storage.native_presign:
        upload_url = ctx.storage.presign_put(key)
    else:
        upload_url = f"/api/uploads/{token}"
    return {"ticket": token, "upload_url": upload_url, "method": "PUT"}


@router.put("/uploads/{token}")
async def put_upload(token: str, request: Request, db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    ticket = _ticket(db, token)
    chunks = await _spooled_chunks(request, _max_bytes(ctx))
    size, _digest = ctx.storage.put_stream(ticket.object_key, chunks, _max_bytes(ctx))
    return {"size_bytes": size}


@router.post("/cases/{case_id}/uploads/complete")
def complete_upload(
    case_id: str,
    payload: CompleteUpload,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    case = _load_case(db, user, case_id)
    ticket = _ticket(db, payload.ticket)
    if ticket.case_id != case.id:
        raise PlatformError(400, "This upload ticket is not valid.")
    try:
        size = ctx.storage.size(ticket.object_key)
        digest = ctx.storage.sha256(ticket.object_key)
    except PlatformError:
        raise
    except Exception as exc:
        raise PlatformError(400, "The uploaded file was not found. Send the file, then finish the upload.") from exc
    if size > _max_bytes(ctx):
        ctx.storage.delete(ticket.object_key)
        raise PlatformError(413, "The file is larger than the upload limit.")
    row = accept_vcf(
        db,
        ctx.storage,
        case,
        quota_bytes=_quota_bytes(ctx),
        object_key=ticket.object_key,
        original_name=payload.original_name,
        size_bytes=size,
        checksum=digest,
        genome_build=payload.genome_build,
        panel=payload.panel,
        config=ctx.config,
    )
    ticket.consumed = True
    audit(
        db,
        actor_id=user.id,
        action="vcf.upload",
        entity_type="case",
        entity_id=case.id,
        detail={"file_id": row.id, "genome_build": row.genome_build, "panel": row.panel},
    )
    return _case_payload(db, case)


def _ticket(db: Session, token: str) -> UploadTicket:
    ticket = db.scalar(select(UploadTicket).where(UploadTicket.token_hash == hash_token(token)))
    if ticket is None or ticket.consumed or ticket.expires_at < utcnow():
        raise PlatformError(400, "This upload ticket is not valid.")
    return ticket


async def _spooled_chunks(request: Request, max_bytes: int):
    spool = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            spool.close()
            raise PlatformError(413, "The file is larger than the upload limit.")
        spool.write(chunk)
    spool.seek(0)

    def generate():
        try:
            while True:
                block = spool.read(1024 * 1024)
                if not block:
                    break
                yield block
        finally:
            spool.close()

    return generate()
