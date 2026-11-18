"""Genome build aliases and liftOver-to-hg19 policy."""

from __future__ import annotations

HG19_ALIASES = {"hg19", "grch37", "b37", "ncbi37"}
HG38_ALIASES = {"hg38", "grch38", "b38", "ncbi38"}
HG18_ALIASES = {"hg18", "grch36", "ncbi36", "hg17"}  # treat hg17 carefully; map only hg18

TARGET_HG19 = "hg19"


def normalize_build(raw: str | None) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    key = text.lower().replace(" ", "")
    if key in HG19_ALIASES:
        return "hg19"
    if key in HG38_ALIASES:
        return "hg38"
    if key in HG18_ALIASES:
        return "hg18"
    return text


def needs_liftover_to_hg19(declared_build: str | None) -> bool:
    norm = normalize_build(declared_build)
    if not norm:
        return True  # unknown → require explicit liftover decision / fail later
    return norm != "hg19"


def pyliftover_from_to(declared_build: str | None) -> tuple[str, str]:
    """Return (from_db, to_db) names accepted by pyliftover / UCSC."""
    norm = normalize_build(declared_build)
    if norm == "hg38":
        return "hg38", "hg19"
    if norm == "hg18":
        return "hg18", "hg19"
    if norm == "hg19":
        return "hg19", "hg19"
    raise ValueError(
        f"Unsupported genome_build '{declared_build}'. "
        "Use hg18, hg19, or hg38 (or GRCh36/37/38 aliases)."
    )
