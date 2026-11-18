#!/usr/bin/env python3
"""Template module entrypoint.

Contract:
  - Read meta.json (or --meta) for personal + VCF declared fields
  - Expect validated VCF under {task}/input/
  - Write artifacts under {task}/output/ and list them in output/manifest.json

Replace the body of `run_task` with real analysis. Keep the folder layout stable.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


def run_task(task_dir: Path, meta: dict) -> dict:
    input_dir = task_dir / "input"
    work_dir = task_dir / "work"
    out_final = task_dir / "output" / "final"
    out_inter = task_dir / "output" / "intermediate"
    logs_dir = task_dir / "logs"
    for path in (work_dir, out_final, out_inter, logs_dir):
        path.mkdir(parents=True, exist_ok=True)

    vcf_files = list(input_dir.glob("sample.vcf*"))
    if not vcf_files:
        raise FileNotFoundError(f"No validated VCF under {input_dir} (expected sample.vcf or sample.vcf.gz)")

    sample = meta.get("vcf", {}).get("sample_name") or "unknown"
    genome = meta.get("vcf", {}).get("genome_build") or "unknown"
    panel = meta.get("vcf", {}).get("panel") or "unknown"
    label = meta.get("case", {}).get("label") or meta["task_id"]

    # --- replace from here with real pipeline steps ---
    qc = {
        "sample_name": sample,
        "genome_build": genome,
        "panel": panel,
        "vcf_path": str(vcf_files[0].relative_to(task_dir)),
        "note": "Template QC only. Replace run_task() with the real pipeline.",
    }
    qc_path = out_inter / "qc_summary.json"
    qc_path.write_text(json.dumps(qc, indent=2) + "\n", encoding="utf-8")

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Template report</title></head>
<body>
  <h1>Template report</h1>
  <p>Case: {label}</p>
  <p>Sample: {sample}</p>
  <p>Genome: {genome}</p>
  <p>Panel: {panel}</p>
  <p>Task id: {meta["task_id"]}</p>
  <p>This is a placeholder final report. Module owners replace src/run.py.</p>
</body></html>
"""
    html_path = out_final / "report.html"
    html_path.write_text(html, encoding="utf-8")
    pdf_path = out_final / "report.pdf"
    # Placeholder bytes so the manifest path exists; real modules write a true PDF.
    pdf_path.write_bytes(b"%PDF-1.4\n%template placeholder\n")
    (logs_dir / "run.log").write_text("template run completed\n", encoding="utf-8")
    # --- end replace region ---

    artifacts = [
        {
            "id": "report_html",
            "kind": "html",
            "path": str(html_path.relative_to(task_dir)),
            "role": "final",
            "display": True,
            "label": "HTML report",
            "size_bytes": html_path.stat().st_size,
        },
        {
            "id": "report_pdf",
            "kind": "pdf",
            "path": str(pdf_path.relative_to(task_dir)),
            "role": "final",
            "display": True,
            "label": "PDF report",
            "size_bytes": pdf_path.stat().st_size,
        },
        {
            "id": "qc_summary",
            "kind": "json",
            "path": str(qc_path.relative_to(task_dir)),
            "role": "intermediate",
            "display": False,
            "label": "QC summary",
            "size_bytes": qc_path.stat().st_size,
        },
    ]
    return {
        "task_id": meta["task_id"],
        "service_code": meta.get("service_code", "_template"),
        "status": "succeeded",
        "error_message": None,
        "artifacts": artifacts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Template scientific module runner")
    parser.add_argument("--work-root", type=Path, required=True, help="Parent directory for all tasks")
    parser.add_argument("--task-id", required=True, help="Must equal portal job.id when bridged")
    parser.add_argument("--meta", type=Path, help="Path to meta.json (copied into the task folder)")
    parser.add_argument("--vcf", type=Path, help="Optional local VCF to stage into input/")
    args = parser.parse_args()

    task_dir = args.work_root / args.task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "input").mkdir(exist_ok=True)

    if args.meta:
        meta = json.loads(args.meta.read_text(encoding="utf-8"))
        meta["task_id"] = args.task_id
        (task_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    else:
        meta_path = task_dir / "meta.json"
        if not meta_path.is_file():
            raise SystemExit("Provide --meta or place meta.json in the task folder first.")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    if args.vcf:
        dest_name = "sample.vcf.gz" if args.vcf.name.endswith(".gz") else "sample.vcf"
        dest = task_dir / "input" / dest_name
        shutil.copy2(args.vcf, dest)
        validation = {
            "ok": True,
            "path": f"input/{dest_name}",
            "sample_name": meta.get("vcf", {}).get("sample_name", ""),
            "genome_build": meta.get("vcf", {}).get("genome_build", ""),
            "panel": meta.get("vcf", {}).get("panel", ""),
            "size_bytes": dest.stat().st_size,
            "checksum_sha256": meta.get("vcf", {}).get("checksum_sha256", ""),
            "single_sample": True,
            "messages": ["Staged by template run.py for local dry-run."],
        }
        (task_dir / "input" / "validation.json").write_text(
            json.dumps(validation, indent=2) + "\n", encoding="utf-8"
        )

    try:
        manifest = run_task(task_dir, meta)
    except Exception as exc:  # noqa: BLE001 — entrypoint surfaces any failure to the bridge
        manifest = {
            "task_id": args.task_id,
            "service_code": meta.get("service_code", "_template"),
            "status": "failed",
            "error_message": str(exc)[:400],
            "artifacts": [],
        }
        (task_dir / "output").mkdir(exist_ok=True)
        (task_dir / "output" / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        raise SystemExit(f"module failed: {exc}") from exc

    (task_dir / "output" / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {task_dir / 'output' / 'manifest.json'}")


if __name__ == "__main__":
    main()
