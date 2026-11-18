"""Lift VCF coordinates to hg19 when the declared build is not hg19."""

from __future__ import annotations

from pathlib import Path

from genome import needs_liftover_to_hg19, normalize_build, pyliftover_from_to
from vcf_io import iter_vcf_lines, open_vcf_write
from vcf_inspect import classify_alt


def _chrom_candidates(chrom: str) -> list[str]:
    chrom = chrom.strip()
    if chrom.startswith("chr"):
        return [chrom, chrom[3:]]
    return [chrom, f"chr{chrom}"]


def lift_coordinate(lo, chrom: str, pos_1based: int) -> tuple[str, int] | None:
    """Return (chrom, pos_1based) on target, or None if unmapped."""
    zero = pos_1based - 1
    for name in _chrom_candidates(chrom):
        hits = lo.convert_coordinate(name, zero)
        if hits:
            tgt_chrom, tgt_zero, _strand, _ = hits[0]
            return tgt_chrom, int(tgt_zero) + 1
    return None


def run_liftover_to_hg19(
    vcf_path: Path,
    *,
    declared_build: str,
    out_vcf: Path,
    unmapped_path: Path,
    work_dir: Path,
) -> dict:
    """
    If already hg19, copy input to out_vcf and return skipped=False/needed=False.
    Otherwise lift with pyliftover (UCSC chains auto-fetched on first use).
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    norm = normalize_build(declared_build)
    if not needs_liftover_to_hg19(declared_build):
        # Pass-through as plain VCF text (works for .vcf and .vcf.gz inputs).
        _write_plain_vcf_copy(vcf_path, out_vcf)
        return {
            "needed": False,
            "performed": False,
            "from_build": norm or declared_build,
            "to_build": "hg19",
            "mapped": None,
            "unmapped": 0,
            "output_vcf": str(out_vcf.name),
            "note": "Declared build is hg19/GRCh37; liftover skipped.",
        }

    from_db, to_db = pyliftover_from_to(declared_build)
    try:
        from pyliftover import LiftOver
    except ImportError as exc:
        raise RuntimeError(
            "pyliftover is required for liftover. Install with: pip install pyliftover"
        ) from exc

    lo = LiftOver(from_db, to_db)
    mapped = 0
    unmapped = 0
    unmapped_reasons: dict[str, int] = {}
    out_vcf.parent.mkdir(parents=True, exist_ok=True)

    with open_vcf_write(out_vcf) as out_h, unmapped_path.open("w", encoding="utf-8") as un_h:
        un_h.write("#chrom\tpos\tid\tref\talt\treason\n")
        out_h.write("##fileformat=VCFv4.2\n")
        out_h.write(f"##liftover_from={from_db}\n")
        out_h.write(f"##liftover_to={to_db}\n")
        out_h.write("##liftover_tool=pyliftover\n")
        header_written = False
        for line in iter_vcf_lines(vcf_path):
            if line.startswith("##"):
                # Drop source contig lengths; keep INFO/FORMAT/FILTER/reference notes
                if line.startswith("##contig="):
                    continue
                if line.startswith("##fileformat="):
                    continue
                out_h.write(line + "\n")
                continue
            if line.startswith("#CHROM"):
                out_h.write(line + "\n")
                header_written = True
                continue
            if not header_written:
                continue
            cols = line.split("\t")
            if len(cols) < 5:
                unmapped += 1
                unmapped_reasons["malformed"] = unmapped_reasons.get("malformed", 0) + 1
                continue
            chrom, pos_s, vid, ref, alt = cols[0], cols[1], cols[2], cols[3], cols[4]
            try:
                pos = int(pos_s)
            except ValueError:
                unmapped += 1
                unmapped_reasons["bad_pos"] = unmapped_reasons.get("bad_pos", 0) + 1
                un_h.write(f"{chrom}\t{pos_s}\t{vid}\t{ref}\t{alt}\tbad_pos\n")
                continue

            kinds = [classify_alt(ref, a) for a in alt.split(",")]
            if any(k in {"SV", "CNV"} for k in kinds):
                unmapped += 1
                unmapped_reasons["symbolic_sv_cnv"] = unmapped_reasons.get("symbolic_sv_cnv", 0) + 1
                un_h.write(f"{chrom}\t{pos}\t{vid}\t{ref}\t{alt}\tsymbolic_sv_cnv\n")
                continue

            lifted = lift_coordinate(lo, chrom, pos)
            if lifted is None:
                unmapped += 1
                unmapped_reasons["no_chain_hit"] = unmapped_reasons.get("no_chain_hit", 0) + 1
                un_h.write(f"{chrom}\t{pos}\t{vid}\t{ref}\t{alt}\tno_chain_hit\n")
                continue

            # For indels/MNVs, lift the start only (common practical approach); flag in INFO
            new_chrom, new_pos = lifted
            cols[0] = new_chrom
            cols[1] = str(new_pos)
            if len(cols) > 7:
                info = cols[7]
                extra = f"LIFTED_FROM={chrom}:{pos}"
                cols[7] = extra if info in {".", ""} else f"{info};{extra}"
            out_h.write("\t".join(cols) + "\n")
            mapped += 1

    return {
        "needed": True,
        "performed": True,
        "from_build": from_db,
        "to_build": to_db,
        "mapped": mapped,
        "unmapped": unmapped,
        "unmapped_reasons": unmapped_reasons,
        "output_vcf": out_vcf.name,
        "unmapped_table": unmapped_path.name,
        "note": "SNV/MNV/indel start coordinates lifted with pyliftover; symbolic SV/CNV left unmapped.",
    }


def _write_plain_vcf_copy(src: Path, dest: Path) -> None:
    from vcf_io import open_vcf_text

    dest.parent.mkdir(parents=True, exist_ok=True)
    with open_vcf_text(src) as hin, dest.open("w", encoding="utf-8") as hout:
        for line in hin:
            hout.write(line if line.endswith("\n") else line + "\n")
