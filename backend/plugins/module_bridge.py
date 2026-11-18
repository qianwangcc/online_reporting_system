"""Shared helpers to run a scientific_modules workspace from a portal job."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from platform_core.errors import PlatformError
from platform_core.storage import LocalStorage, ObjectStore
from plugins.base import JobContext, ReportArtifact

# Portal report viewer is built for html/pdf. Other kinds are stored but not framed.
_PORTAL_REPORT_KINDS = {"html", "pdf"}


def stage_vcf(storage: ObjectStore, object_key: str, input_dir: Path, original_name: str) -> str:
    """Copy the case VCF into input/sample.vcf[.gz]. Returns the staged filename."""
    input_dir.mkdir(parents=True, exist_ok=True)
    name = (original_name or "").lower()
    gzipped = name.endswith(".gz") or name.endswith(".vcf.gz")
    if not gzipped and isinstance(storage, LocalStorage):
        # Peek magic bytes when the upload name is ambiguous.
        head = storage.read_prefix(object_key, 2)
        gzipped = head.startswith(b"\x1f\x8b")
    elif not gzipped:
        head = storage.read_prefix(object_key, 2)
        gzipped = head.startswith(b"\x1f\x8b")
    dest_name = "sample.vcf.gz" if gzipped else "sample.vcf"
    dest = input_dir / dest_name
    if isinstance(storage, LocalStorage):
        shutil.copy2(storage._path(object_key), dest)
    else:
        dest.write_bytes(storage.get(object_key))
    return dest_name


def write_meta(task_dir: Path, ctx: JobContext, *, service_code: str) -> dict:
    meta = {
        "task_id": ctx.job_id,
        "service_code": service_code,
        "case": {
            "id": ctx.case_id,
            "label": ctx.case_label,
            "subject_name": ctx.case_subject_name,
            "subject_contact": ctx.case_subject_contact,
            "subject_dob": ctx.case_subject_dob,
            "external_task_id": ctx.case_external_task_id,
        },
        "vcf": {
            "original_name": ctx.original_name,
            "sample_name": ctx.sample_name or ctx.summary.sample_name,
            "genome_build": ctx.genome_build,
            "panel": ctx.panel,
            "size_bytes": ctx.size_bytes,
            "checksum_sha256": ctx.checksum_sha256,
        },
        "intake": dict(ctx.intake or {}),
        "module": {},
    }
    (task_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def write_validation(input_dir: Path, dest_name: str, ctx: JobContext) -> None:
    validation = {
        "ok": True,
        "path": f"input/{dest_name}",
        "sample_name": ctx.sample_name or ctx.summary.sample_name,
        "genome_build": ctx.genome_build,
        "panel": ctx.panel,
        "size_bytes": ctx.size_bytes,
        "checksum_sha256": ctx.checksum_sha256,
        "single_sample": True,
        "messages": ["Staged by portal module bridge from object storage."],
    }
    (input_dir / "validation.json").write_text(json.dumps(validation, indent=2) + "\n", encoding="utf-8")


def run_module_entrypoint(
    *,
    modules_root: Path,
    module_code: str,
    entrypoint: str,
    work_root: Path,
    task_id: str,
    timeout_seconds: int = 3600,
) -> None:
    module_dir = modules_root / module_code
    script = module_dir / entrypoint
    if not script.is_file():
        raise PlatformError(500, f"Scientific module entrypoint is missing: {module_code}/{entrypoint}")
    result = subprocess.run(
        [sys.executable, str(script), "--work-root", str(work_root), "--task-id", task_id],
        cwd=str(module_dir),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        tail = detail[-1] if detail else f"exit {result.returncode}"
        raise PlatformError(500, f"Module {module_code} failed: {tail[:350]}")


def artifacts_from_manifest(task_dir: Path, *, portal_kinds_only: bool = True) -> list[ReportArtifact]:
    manifest_path = task_dir / "output" / "manifest.json"
    if not manifest_path.is_file():
        raise PlatformError(500, "Module finished without writing output/manifest.json.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "succeeded":
        message = manifest.get("error_message") or "Module reported failure."
        raise PlatformError(500, str(message)[:400])
    out: list[ReportArtifact] = []
    for item in manifest.get("artifacts") or []:
        kind = str(item.get("kind") or "other")
        role = item.get("role")
        display = bool(item.get("display"))
        if role != "final" and not display:
            continue
        if portal_kinds_only and kind not in _PORTAL_REPORT_KINDS:
            continue
        rel = item.get("path")
        if not rel:
            continue
        path = task_dir / rel
        if not path.is_file():
            raise PlatformError(500, f"Manifest lists missing artifact: {rel}")
        out.append(ReportArtifact(kind=kind, content=path.read_bytes()))
    if not any(item.kind == "html" for item in out):
        raise PlatformError(500, "Module did not produce an HTML report for the portal.")
    return out


def prepare_and_run(
    ctx: JobContext,
    *,
    module_code: str,
    entrypoint: str = "src/run.py",
) -> list[ReportArtifact]:
    if ctx.storage is None or ctx.work_root is None or ctx.modules_root is None:
        raise PlatformError(500, "Pipeline context is incomplete (storage/work roots).")
    if not ctx.job_id:
        raise PlatformError(500, "Pipeline context is missing job id (task_id).")
    if not (ctx.genome_build or "").strip():
        raise PlatformError(400, "This VCF is missing a genome version. Re-upload with genome build set.")

    work_root = Path(ctx.work_root)
    task_dir = work_root / ctx.job_id
    input_dir = task_dir / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "output").mkdir(exist_ok=True)

    dest_name = stage_vcf(ctx.storage, ctx.object_key, input_dir, ctx.original_name)
    write_meta(task_dir, ctx, service_code=module_code)
    write_validation(input_dir, dest_name, ctx)
    run_module_entrypoint(
        modules_root=Path(ctx.modules_root),
        module_code=module_code,
        entrypoint=entrypoint,
        work_root=work_root,
        task_id=ctx.job_id,
    )
    return artifacts_from_manifest(task_dir)
