from __future__ import annotations

import html
from typing import Any


def _esc(value: Any) -> str:
    return html.escape(str(value))


def _kv_table(rows: list[tuple[str, Any]]) -> str:
    body = "".join(
        f"<tr><th>{_esc(k)}</th><td>{_esc(v)}</td></tr>" for k, v in rows if v not in (None, "", [], {})
    )
    return f'<table class="kv">{body}</table>'


def _counter_table(data: dict | list) -> str:
    if isinstance(data, list):
        # list of [key, count]
        items = data
    else:
        items = sorted(data.items(), key=lambda kv: (-kv[1], str(kv[0])))
    if not items:
        return "<p class='muted'>None</p>"
    body = "".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in items)
    return f"<table><thead><tr><th>Key</th><th>Count</th></tr></thead><tbody>{body}</tbody></table>"


def render_report(
    *,
    label: str,
    task_id: str,
    sample: str,
    panel: str,
    declared_genome: str,
    effective_genome: str,
    inspection: dict,
    liftover: dict,
) -> str:
    prov = inspection.get("provenance") or {}
    variants = inspection.get("variants") or {}
    quality = inspection.get("quality") or {}
    genotypes = inspection.get("genotypes") or {}
    samples = inspection.get("samples") or {}
    contigs = inspection.get("contigs") or {}

    examples_html = []
    for kind, rows in (variants.get("examples_by_type") or {}).items():
        if not rows:
            continue
        lis = "".join(
            f"<li>{_esc(r.get('chrom'))}:{_esc(r.get('pos'))} "
            f"{_esc(r.get('ref'))}&gt;{_esc(r.get('alt'))} "
            f"id={_esc(r.get('id'))} QUAL={_esc(r.get('qual'))} FILTER={_esc(r.get('filter'))}</li>"
            for r in rows
        )
        examples_html.append(f"<h4>{_esc(kind)} examples</h4><ul>{lis}</ul>")

    loft_rows = [
        ("Needed", liftover.get("needed")),
        ("Performed", liftover.get("performed")),
        ("From", liftover.get("from_build")),
        ("To", liftover.get("to_build")),
        ("Mapped", liftover.get("mapped")),
        ("Unmapped", liftover.get("unmapped")),
        ("Note", liftover.get("note")),
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>VCF Preprocessing — {_esc(label)}</title>
  <style>
    body {{ font-family: Segoe UI, Helvetica, Arial, sans-serif; margin: 1.5rem; color: #1e2430; }}
    h1,h2,h3 {{ color: #0e5f5c; }}
    table {{ border-collapse: collapse; margin: 0.5rem 0 1rem; }}
    th, td {{ border: 1px solid #ddd6c8; padding: 0.35rem 0.55rem; text-align: left; vertical-align: top; }}
    th {{ background: #e7f3f2; }}
    .muted {{ color: #5c6570; }}
    .banner {{ border: 1px solid #8a3b12; color: #8a3b12; padding: 0.6rem 0.75rem; border-radius: 6px; }}
    .ok {{ color: #1d6b3a; }}
  </style>
</head>
<body>
  <h1>VCF Preprocessing report</h1>
  <p class="muted">Task {_esc(task_id)} · case {_esc(label)}</p>
  {_kv_table([
    ("Sample", sample),
    ("Panel", panel),
    ("Declared genome_build", declared_genome),
    ("Effective genome after preprocess", effective_genome),
    ("VCF samples", ", ".join(samples.get("names") or []) or "(none)"),
  ])}

  <h2>4. Experimental metadata and provenance</h2>
  {_kv_table([
    ("VCF fileformat", prov.get("fileformat")),
    ("Reference header", "; ".join(prov.get("reference_header") or []) or "(not in header)"),
    ("Contigs listed", contigs.get("count")),
  ])}
  <h3>Pipeline / source lines</h3>
  <ul>{''.join(f'<li><code>{_esc(x)}</code></li>' for x in (prov.get('source_or_pipeline') or [])[:15]) or '<li class="muted">(none)</li>'}</ul>
  <h3>Declared INFO / FORMAT / FILTER</h3>
  <p><strong>INFO:</strong> {_esc(', '.join(prov.get('declared_info_fields') or []) or '(none)')}</p>
  <p><strong>FORMAT:</strong> {_esc(', '.join(prov.get('declared_format_fields') or []) or '(none)')}</p>
  <p><strong>FILTER:</strong> {_esc(', '.join(prov.get('declared_filters') or []) or '(none)')}</p>

  <h2>1. Genetic variants present</h2>
  <p>Rows scanned: {_esc(variants.get('rows_scanned'))}{" (capped)" if variants.get("scan_capped") else ""}</p>
  <h3>By type (SNV / MNV / indel / CNV / SV)</h3>
  {_counter_table(variants.get("by_type") or {})}
  <h3>rsID-like IDs (approx)</h3>
  <p>{_esc(variants.get("with_rs_id_approx"))}</p>
  <h3>Top chromosomes</h3>
  {_counter_table(variants.get("by_chrom_top") or [])}
  {''.join(examples_html)}

  <h2>2. Quality and confidence</h2>
  <h3>FILTER counts</h3>
  {_counter_table(variants.get("by_filter") or {})}
  <h3>QUAL summary</h3>
  {_kv_table(list((quality.get("qual") or {}).items()))}
  <h3>DP / depth summary</h3>
  {_kv_table(list((quality.get("depth_dp") or {}).items()))}

  <h2>3. Sample genotypes and zygosity</h2>
  {_counter_table(genotypes.get("zygosity") or {})}

  <h2>LiftOver to hg19</h2>
  {_kv_table(loft_rows)}
  <p class="muted">Unmapped reasons: {_esc(liftover.get("unmapped_reasons") or {})}</p>

  <p class="ok">Preprocessing finished. Downstream modules should consume the hg19 VCF artifact when liftover ran.</p>
</body>
</html>
"""
