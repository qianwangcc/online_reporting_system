from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from platform_core.errors import PlatformError
from platform_core.models import Case, Job, Report, StoredFile, new_id
from platform_core.platform_config import PlatformConfig
from platform_core.storage import ObjectStore
from platform_core.vcf import PREFIX_BYTES, inspect_vcf, read_vcf_text


def usage_bytes(db: Session, owner_type: str, owner_id: str) -> int:
    vcf_total = db.scalar(
        select(func.coalesce(func.sum(StoredFile.size_bytes), 0))
        .select_from(StoredFile)
        .join(Case, StoredFile.case_id == Case.id)
        .where(Case.owner_type == owner_type, Case.owner_id == owner_id)
    )
    report_total = db.scalar(
        select(func.coalesce(func.sum(Report.size_bytes), 0))
        .select_from(Report)
        .join(Job, Report.job_id == Job.id)
        .join(Case, Job.case_id == Case.id)
        .where(Case.owner_type == owner_type, Case.owner_id == owner_id)
    )
    return int(vcf_total or 0) + int(report_total or 0)


def summarize_stored_vcf(storage: ObjectStore, object_key: str):
    try:
        size = storage.size(object_key)
        raw = storage.read_prefix(object_key, PREFIX_BYTES)
    except PlatformError:
        raise
    except Exception as exc:
        raise PlatformError(400, "The uploaded file was not found. Send the file, then finish the upload.") from exc

    def read_more(limit: int) -> bytes:
        return storage.read_prefix(object_key, limit)

    text, capped = read_vcf_text(raw, size, read_more)
    return inspect_vcf(text, capped), size


def normalize_vcf_meta(config: PlatformConfig, *, genome_build: str, panel: str) -> tuple[str, str]:
    """Validate declared VCF genome build and panel against platform.yaml."""
    kind = config.input_kinds.vcf_single_sample
    build = (genome_build or "").strip()
    panel_code = (panel or "").strip()
    if not build:
        raise PlatformError(400, "Choose a genome version (hg18, hg19, or hg38).")
    if build not in kind.genome_builds:
        allowed = ", ".join(kind.genome_builds)
        raise PlatformError(400, f"Genome version must be one of: {allowed}.")
    if not panel_code:
        raise PlatformError(400, "Choose a VCF panel (WGS, WES, or CircleDNA).")
    if panel_code not in kind.panels:
        allowed = ", ".join(kind.panels)
        raise PlatformError(400, f"VCF panel must be one of: {allowed}.")
    return build, panel_code


def accept_vcf(
    db: Session,
    storage: ObjectStore,
    case: Case,
    *,
    quota_bytes: int,
    object_key: str,
    original_name: str,
    size_bytes: int,
    checksum: str,
    genome_build: str,
    panel: str,
    config: PlatformConfig,
) -> StoredFile:
    existing = db.scalar(select(StoredFile.id).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf"))
    if existing:
        raise PlatformError(409, "This case already has a VCF. Create another case to upload a different file.")
    build, panel_code = normalize_vcf_meta(config, genome_build=genome_build, panel=panel)
    if usage_bytes(db, case.owner_type, case.owner_id) + size_bytes > quota_bytes:
        storage.delete(object_key)
        raise PlatformError(413, "This account has reached its storage quota.")
    try:
        summary, _size = summarize_stored_vcf(storage, object_key)
    except Exception:
        storage.delete(object_key)
        raise
    safe_name = original_name.replace("\\", "/").split("/")[-1][:300] or "upload.vcf"
    row = StoredFile(
        case_id=case.id,
        kind="vcf",
        object_key=object_key,
        checksum_sha256=checksum,
        size_bytes=size_bytes,
        original_name=safe_name,
        sample_name=summary.sample_name[:200],
        genome_build=build,
        panel=panel_code,
    )
    db.add(row)
    db.flush()
    return row


def reuse_vcf(
    db: Session,
    storage: ObjectStore,
    case: Case,
    source: StoredFile,
    *,
    quota_bytes: int,
) -> StoredFile:
    """Attach a copy of an existing VCF to a new case so the run can use a new identifier."""
    if source.kind != "vcf":
        raise PlatformError(400, "Choose a previously uploaded VCF.")
    if not (source.genome_build or "").strip() or not (source.panel or "").strip():
        raise PlatformError(
            400,
            "That VCF is missing genome version or panel. Upload it again with those details.",
        )
    existing = db.scalar(select(StoredFile.id).where(StoredFile.case_id == case.id, StoredFile.kind == "vcf"))
    if existing:
        raise PlatformError(409, "This case already has a VCF. Create another case to upload a different file.")
    if usage_bytes(db, case.owner_type, case.owner_id) + int(source.size_bytes) > quota_bytes:
        raise PlatformError(413, "This account has reached its storage quota.")
    object_key = f"vcf/{case.owner_type}/{case.owner_id}/{case.id}/{new_id()}.vcf"
    try:
        storage.copy(source.object_key, object_key)
    except PlatformError:
        raise
    except Exception as exc:
        raise PlatformError(400, "The source VCF could not be copied.") from exc
    row = StoredFile(
        case_id=case.id,
        kind="vcf",
        object_key=object_key,
        checksum_sha256=source.checksum_sha256,
        size_bytes=source.size_bytes,
        original_name=source.original_name,
        sample_name=source.sample_name,
        genome_build=source.genome_build,
        panel=source.panel,
    )
    db.add(row)
    db.flush()
    return row
