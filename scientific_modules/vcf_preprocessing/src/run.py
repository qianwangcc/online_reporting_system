#!/usr/bin/env python3
"""vcf_preprocessing entrypoint.

Inputs (core):
  - VCF at input/sample.vcf[.gz]
  - genome_build in meta.json (vcf.genome_build)

Behavior:
  1) Inspect provenance, variant types, quality, genotypes
  2) If genome_build is not hg19/GRCh37, liftOver coordinates to hg19 (pyliftover)
  3) Write QC JSON, HTML report, preprocessed VCF, manifest
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from genome import needs_liftover_to_hg19, normalize_build  # noqa: E402
from liftover import run_liftover_to_hg19  # noqa: E402
from report_html import render_report  # noqa: E402
from vcf_inspect import inspect_vcf  # noqa: E402


def run_task(task_dir: Path, meta: dict) -> dict:
    input_dir = task_dir / "input"
    work_dir = task_dir / "work"
    out_final = task_dir / "output" / "final"
    out_inter = task_dir / "output" / "intermediate"
    logs_dir = task_dir / "logs"
    for path in (work_dir, out_final, out_inter, logs_dir):
        path.mkdir(parents=True, exist_ok=True)

    vcf_files = sorted(input_dir.glob("sample.vcf*"))
    vcf_files = [p for p in vcf_files if p.name.startswith("sample.vcf")]
    if not vcf_files:
        raise FileNotFoundError(
            f"No validated VCF under {input_dir} (expected sample.vcf or sample.vcf.gz)"
        )
    vcf_path = vcf_files[0]

    sample = meta.get("vcf", {}).get("sample_name") or "unknown"
    genome_raw = meta.get("vcf", {}).get("genome_build") or ""
    genome = normalize_build(genome_raw) or genome_raw or "unknown"
    panel = meta.get("vcf", {}).get("panel") or "unknown"
    label = meta.get("case", {}).get("label") or meta["task_id"]
    module_opts = meta.get("module") or {}
    max_variants = int(module_opts.get("max_variant_scan") or 200_000)
    allow_skip = bool(module_opts.get("allow_skip_liftover") or False)

    steps: list[dict] = []
    log_lines: list[str] = []

    steps.append({"step": "stage_input", "ok": True, "path": str(vcf_path.relative_to(task_dir))})
    log_lines.append(f"input={vcf_path.name} genome_build={genome_raw!r} normalized={genome!r}")

    if not genome_raw.strip():
        raise ValueError("meta.json is missing vcf.genome_build (required input).")

    # --- 1) Inspect original VCF ---
    inspection = inspect_vcf(vcf_path, max_variants=max_variants)
    sample_count = inspection.get("samples", {}).get("count", 0)
    steps.append(
        {
            "step": "inspect_vcf",
            "ok": inspection.get("variants", {}).get("rows_scanned", 0) >= 0
            and bool(inspection.get("provenance", {}).get("fileformat")),
            "rows_scanned": inspection.get("variants", {}).get("rows_scanned"),
            "types": inspection.get("variants", {}).get("by_type"),
        }
    )
    if sample_count != 1:
        raise ValueError(
            f"Expected a single-sample VCF; found {sample_count} sample column(s): "
            f"{inspection.get('samples', {}).get('names')}"
        )
    steps.append(
        {
            "step": "check_single_sample",
            "ok": True,
            "samples": inspection.get("samples", {}).get("names"),
        }
    )

    inspect_path = out_inter / "vcf_inspection.json"
    inspect_path.write_text(json.dumps(inspection, indent=2) + "\n", encoding="utf-8")

    # --- 2) LiftOver to hg19 when needed (pass-through if already hg19) ---
    pre_vcf = out_final / "sample.hg19.vcf"
    unmapped = out_inter / "liftover_unmapped.tsv"
    try:
        liftover = run_liftover_to_hg19(
            vcf_path,
            declared_build=genome_raw,
            out_vcf=pre_vcf,
            unmapped_path=unmapped,
            work_dir=work_dir / "liftover",
        )
        steps.append({"step": "liftover_to_hg19", "ok": True, "detail": liftover})
        effective_genome = "hg19"
        if liftover.get("needed"):
            log_lines.append(
                f"liftover mapped={liftover.get('mapped')} unmapped={liftover.get('unmapped')}"
            )
        else:
            log_lines.append("liftover not needed (already hg19)")
    except Exception as exc:
        if allow_skip:
            from liftover import _write_plain_vcf_copy

            _write_plain_vcf_copy(vcf_path, pre_vcf)
            liftover = {
                "needed": needs_liftover_to_hg19(genome_raw),
                "performed": False,
                "from_build": genome,
                "to_build": "hg19",
                "mapped": 0,
                "unmapped": None,
                "note": f"Liftover skipped after error (allow_skip_liftover=true): {exc}",
            }
            steps.append({"step": "liftover_to_hg19", "ok": False, "skipped": True, "error": str(exc)})
            effective_genome = genome if needs_liftover_to_hg19(genome_raw) else "hg19"
            log_lines.append(f"liftover skipped: {exc}")
        else:
            raise RuntimeError(f"LiftOver to hg19 failed: {exc}") from exc

    # Re-inspect preprocessed VCF (post-lift)
    post_inspection = inspect_vcf(pre_vcf, max_variants=min(max_variants, 50_000))
    post_path = out_inter / "vcf_inspection_post.json"
    post_path.write_text(json.dumps(post_inspection, indent=2) + "\n", encoding="utf-8")

    qc = {
        "service_code": "vcf_preprocessing",
        "sample_name": sample,
        "declared_genome_build": genome_raw,
        "normalized_genome_build": genome,
        "effective_genome_build": effective_genome,
        "declared_panel": panel,
        "input_vcf": str(vcf_path.relative_to(task_dir)),
        "preprocessed_vcf": str(pre_vcf.relative_to(task_dir)),
        "size_bytes_input": vcf_path.stat().st_size,
        "size_bytes_preprocessed": pre_vcf.stat().st_size,
        "inspection_summary": {
            "fileformat": inspection.get("provenance", {}).get("fileformat"),
            "variant_types": inspection.get("variants", {}).get("by_type"),
            "rows_scanned": inspection.get("variants", {}).get("rows_scanned"),
            "zygosity": inspection.get("genotypes", {}).get("zygosity"),
        },
        "liftover": liftover,
        "ready_for_downstream": True,
        "notes": [
            "Variant classes: SNV, MNV, indel, CNV, SV from REF/ALT.",
            "Quality: QUAL, FILTER, INFO DP (and sample DP when present).",
            "Genotypes: GT zygosity counts when FORMAT/GT present.",
            "Liftover to hg19 runs automatically when genome_build is not hg19/GRCh37.",
        ],
    }
    qc_path = out_inter / "qc_summary.json"
    qc_path.write_text(json.dumps(qc, indent=2) + "\n", encoding="utf-8")

    steps_path = out_inter / "preprocess_steps.json"
    steps_path.write_text(json.dumps({"steps": steps}, indent=2) + "\n", encoding="utf-8")

    html = render_report(
        label=label,
        task_id=meta["task_id"],
        sample=sample,
        panel=panel,
        declared_genome=genome_raw,
        effective_genome=effective_genome,
        inspection=inspection,
        liftover=liftover,
    )
    html_path = out_final / "report.html"
    html_path.write_text(html, encoding="utf-8")
    (logs_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    artifacts = [
        {
            "id": "report_html",
            "kind": "html",
            "path": str(html_path.relative_to(task_dir)),
            "role": "final",
            "display": True,
            "label": "Preprocessing summary",
            "size_bytes": html_path.stat().st_size,
        },
        {
            "id": "preprocessed_vcf",
            "kind": "other",
            "path": str(pre_vcf.relative_to(task_dir)),
            "role": "final",
            "display": False,
            "label": "Preprocessed VCF (hg19 when lifted)",
            "size_bytes": pre_vcf.stat().st_size,
        },
        {
            "id": "qc_summary",
            "kind": "json",
            "path": str(qc_path.relative_to(task_dir)),
            "role": "intermediate",
            "display": True,
            "label": "QC summary",
            "size_bytes": qc_path.stat().st_size,
        },
        {
            "id": "vcf_inspection",
            "kind": "json",
            "path": str(inspect_path.relative_to(task_dir)),
            "role": "intermediate",
            "display": True,
            "label": "Full VCF inspection",
            "size_bytes": inspect_path.stat().st_size,
        },
        {
            "id": "preprocess_log",
            "kind": "json",
            "path": str(steps_path.relative_to(task_dir)),
            "role": "intermediate",
            "display": False,
            "label": "Step log",
            "size_bytes": steps_path.stat().st_size,
        },
    ]
    if unmapped.is_file() and unmapped.stat().st_size > 0:
        artifacts.append(
            {
                "id": "liftover_unmapped",
                "kind": "tsv",
                "path": str(unmapped.relative_to(task_dir)),
                "role": "intermediate",
                "display": False,
                "label": "LiftOver unmapped loci",
                "size_bytes": unmapped.stat().st_size,
            }
        )

    return {
        "task_id": meta["task_id"],
        "service_code": meta.get("service_code", "vcf_preprocessing"),
        "status": "succeeded",
        "error_message": None,
        "artifacts": artifacts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="vcf_preprocessing module runner")
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--task-id", required=True, help="Must equal portal job.id when bridged")
    parser.add_argument("--meta", type=Path, help="Path to meta.json")
    parser.add_argument("--vcf", type=Path, help="Local VCF to stage into input/")
    args = parser.parse_args()

    task_dir = args.work_root / args.task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "input").mkdir(exist_ok=True)

    if args.meta:
        meta = json.loads(args.meta.read_text(encoding="utf-8"))
        meta["task_id"] = args.task_id
        meta["service_code"] = "vcf_preprocessing"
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
            "messages": ["Staged by vcf_preprocessing run.py for local dry-run."],
        }
        (task_dir / "input" / "validation.json").write_text(
            json.dumps(validation, indent=2) + "\n", encoding="utf-8"
        )

    try:
        manifest = run_task(task_dir, meta)
    except Exception as exc:  # noqa: BLE001
        manifest = {
            "task_id": args.task_id,
            "service_code": "vcf_preprocessing",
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
