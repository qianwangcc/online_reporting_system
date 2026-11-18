"""Extract provenance, variant classes, quality, and genotype summaries from a VCF."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from vcf_io import iter_vcf_lines

_CONTIG_ID = re.compile(r"ID=([^,>]+)")
_INFO_AF = re.compile(r"(?:^|;)AF=([^;]+)")
_INFO_DP = re.compile(r"(?:^|;)DP=([^;]+)")


def classify_alt(ref: str, alt: str) -> str:
    if alt.startswith("<") or alt.startswith("*") or "[" in alt or "]" in alt:
        # Symbolic / breakend → SV or CNV-like
        upper = alt.upper()
        if "CNV" in upper or "DUP" in upper or "DEL" in upper or "COPY" in upper:
            return "CNV"
        return "SV"
    if len(ref) == 1 and len(alt) == 1:
        return "SNV"
    if len(ref) == len(alt) and len(ref) > 1:
        return "MNV"
    return "indel"


def _parse_gt(gt_raw: str) -> str:
    return gt_raw.replace("|", "/")


def _zygosity(gt: str) -> str:
    gt = _parse_gt(gt)
    if gt in {".", "./.", ".|."}:
        return "missing"
    alleles = [a for a in gt.split("/") if a != ""]
    if len(alleles) < 2:
        return "other"
    if alleles[0] == alleles[1]:
        if alleles[0] == "0":
            return "hom_ref"
        if alleles[0] == ".":
            return "missing"
        return "hom_alt"
    return "het"


def inspect_vcf(path: Path, *, max_variants: int = 200_000) -> dict:
    fileformat = ""
    source_lines: list[str] = []
    reference_lines: list[str] = []
    contigs: list[dict] = []
    info_ids: list[str] = []
    format_ids: list[str] = []
    filter_ids: list[str] = []
    samples: list[str] = []
    other_meta: list[str] = []

    type_counts: Counter[str] = Counter()
    filter_counts: Counter[str] = Counter()
    chrom_counts: Counter[str] = Counter()
    zygosity_counts: Counter[str] = Counter()
    rs_id_count = 0
    qual_values: list[float] = []
    depth_values: list[int] = []
    examples: dict[str, list[dict]] = {
        "SNV": [],
        "MNV": [],
        "indel": [],
        "CNV": [],
        "SV": [],
    }

    variant_rows = 0
    scanned_capped = False
    gt_index = None
    gq_index = None
    ad_index = None
    dp_index = None

    for line in iter_vcf_lines(path):
        if line.startswith("##"):
            if line.startswith("##fileformat="):
                fileformat = line.split("=", 1)[1].strip()
            elif line.startswith("##source=") or line.startswith("##cmdline=") or "GATK" in line:
                if len(source_lines) < 20:
                    source_lines.append(line[2:][:300])
            elif line.startswith("##reference=") or line.startswith("##assembly="):
                reference_lines.append(line[2:][:300])
            elif line.startswith("##contig="):
                match = _CONTIG_ID.search(line)
                length = None
                if "length=" in line.lower():
                    try:
                        length = int(re.search(r"length=(\d+)", line, re.I).group(1))  # type: ignore[union-attr]
                    except Exception:
                        length = None
                if match:
                    contigs.append({"id": match.group(1), "length": length})
            elif line.startswith("##INFO="):
                match = _CONTIG_ID.search(line)
                if match and len(info_ids) < 80:
                    info_ids.append(match.group(1))
            elif line.startswith("##FORMAT="):
                match = _CONTIG_ID.search(line)
                if match and len(format_ids) < 40:
                    format_ids.append(match.group(1))
            elif line.startswith("##FILTER="):
                match = _CONTIG_ID.search(line)
                if match and len(filter_ids) < 40:
                    filter_ids.append(match.group(1))
            elif len(other_meta) < 30 and (
                line.startswith("##fileDate=")
                or line.startswith("##phasing=")
                or line.startswith("##bcftools")
                or line.startswith("##VEP")
            ):
                other_meta.append(line[2:][:300])
            continue

        if line.startswith("#CHROM"):
            cols = line.split("\t")
            samples = cols[9:] if len(cols) > 9 else []
            continue

        if not line or line.startswith("#"):
            continue

        if variant_rows >= max_variants:
            scanned_capped = True
            break

        cols = line.split("\t")
        if len(cols) < 8:
            continue
        chrom, pos, vid, ref, alt_field, qual, filt, info = cols[:8]
        alts = [a for a in alt_field.split(",") if a]
        kinds = {classify_alt(ref, alt) for alt in alts} or {"SNV"}
        # Prefer more complex label if mixed
        if "SV" in kinds:
            kind = "SV"
        elif "CNV" in kinds:
            kind = "CNV"
        elif "indel" in kinds:
            kind = "indel"
        elif "MNV" in kinds:
            kind = "MNV"
        else:
            kind = "SNV"
        type_counts[kind] += 1
        chrom_counts[chrom] += 1
        for token in filt.split(";"):
            filter_counts[token or "."] += 1
        if vid and vid != "." and (vid.startswith("rs") or "rs" in vid):
            rs_id_count += 1
        if qual not in {".", ""}:
            try:
                qual_values.append(float(qual))
            except ValueError:
                pass
        dp_match = _INFO_DP.search(info)
        if dp_match:
            try:
                depth_values.append(int(dp_match.group(1).split(",")[0]))
            except ValueError:
                pass

        if len(examples[kind]) < 5:
            examples[kind].append(
                {
                    "chrom": chrom,
                    "pos": pos,
                    "id": vid,
                    "ref": ref,
                    "alt": alt_field,
                    "qual": qual,
                    "filter": filt,
                }
            )

        if len(cols) >= 10 and samples:
            fmt = cols[8].split(":")
            sample_vals = cols[9].split(":")
            if gt_index is None:
                gt_index = fmt.index("GT") if "GT" in fmt else -1
                gq_index = fmt.index("GQ") if "GQ" in fmt else -1
                ad_index = fmt.index("AD") if "AD" in fmt else -1
                dp_index = fmt.index("DP") if "DP" in fmt else -1
            if gt_index is not None and gt_index >= 0 and gt_index < len(sample_vals):
                zygosity_counts[_zygosity(sample_vals[gt_index])] += 1
            if dp_index is not None and dp_index >= 0 and dp_index < len(sample_vals):
                try:
                    depth_values.append(int(sample_vals[dp_index]))
                except ValueError:
                    pass

        variant_rows += 1

    def _stats(values: list[float] | list[int]) -> dict | None:
        if not values:
            return None
        values_f = sorted(float(v) for v in values)
        n = len(values_f)
        mid = values_f[n // 2]
        return {
            "count": n,
            "min": values_f[0],
            "max": values_f[-1],
            "median": mid,
            "mean": round(sum(values_f) / n, 3),
        }

    return {
        "provenance": {
            "fileformat": fileformat or "unknown",
            "reference_header": reference_lines,
            "source_or_pipeline": source_lines,
            "other_meta": other_meta,
            "declared_info_fields": info_ids,
            "declared_format_fields": format_ids,
            "declared_filters": filter_ids,
        },
        "contigs": {
            "count": len(contigs),
            "preview": contigs[:30],
        },
        "samples": {
            "count": len(samples),
            "names": samples,
        },
        "variants": {
            "rows_scanned": variant_rows,
            "scan_capped": scanned_capped,
            "max_variants_cap": max_variants,
            "by_type": dict(type_counts),
            "by_chrom_top": chrom_counts.most_common(25),
            "by_filter": dict(filter_counts),
            "with_rs_id_approx": rs_id_count,
            "examples_by_type": examples,
        },
        "quality": {
            "qual": _stats(qual_values),
            "depth_dp": _stats(depth_values),
        },
        "genotypes": {
            "zygosity": dict(zygosity_counts),
            "format_fields_seen": format_ids,
        },
    }
