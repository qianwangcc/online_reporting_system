from __future__ import annotations

import zlib
from dataclasses import dataclass, field

from platform_core.errors import VcfRejected

PREFIX_BYTES = 2 * 1024 * 1024
GZIP_PREFIX_BYTES = 8 * 1024 * 1024


@dataclass
class VariantRow:
    chrom: str
    pos: str
    ref: str
    alt: str


@dataclass
class VcfSummary:
    sample_name: str
    variant_count: int
    contigs: list[str] = field(default_factory=list)
    variants: list[VariantRow] = field(default_factory=list)
    prefix_capped: bool = False


def read_vcf_text(raw_prefix: bytes, full_size: int, read_more) -> tuple[str, bool]:
    """Return decoded VCF text from a plain or gzip payload, plus whether it was cut off."""
    if raw_prefix.startswith(b"\x1f\x8b"):
        compressed = raw_prefix if len(raw_prefix) >= min(full_size, GZIP_PREFIX_BYTES) else read_more(GZIP_PREFIX_BYTES)
        return _gunzip_text(compressed, full_size > len(compressed))
    if raw_prefix.startswith(b"\xef\xbb\xbf"):
        raw_prefix = raw_prefix[3:]
    text = raw_prefix.decode("utf-8", errors="replace")
    return text, full_size > len(raw_prefix)


def _gunzip_text(raw: bytes, file_was_truncated: bool) -> tuple[str, bool]:
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    produced = bytearray()
    step = 64 * 1024
    hit_cap = False
    for offset in range(0, len(raw), step):
        piece = raw[offset : offset + step]
        try:
            part = decompressor.decompress(piece, PREFIX_BYTES - len(produced))
        except zlib.error as exc:
            if produced:
                break
            raise VcfRejected("The file looks gzip-compressed but could not be read as a VCF.") from exc
        if part:
            produced.extend(part)
        if len(produced) >= PREFIX_BYTES:
            hit_cap = True
            break
    if not produced:
        raise VcfRejected("The gzip VCF did not contain a readable header.")
    return produced.decode("utf-8", errors="replace"), file_was_truncated or hit_cap


def inspect_vcf(text: str, prefix_capped: bool) -> VcfSummary:
    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.startswith("##fileformat=VCF"):
        raise VcfRejected("The file does not start with a VCF header (##fileformat=VCF).")

    samples: list[str] | None = None
    contigs: list[str] = []
    variants: list[VariantRow] = []
    variant_count = 0
    for line in text.splitlines():
        if line.startswith("##contig="):
            contig_id = _contig_id(line)
            if contig_id and len(contigs) < 30:
                contigs.append(contig_id)
            continue
        if line.startswith("#CHROM"):
            if "\t" not in line:
                raise VcfRejected("The #CHROM header must be tab-separated.")
            columns = line.split("\t")
            if len(columns) < 10 or columns[0] != "#CHROM":
                raise VcfRejected("The VCF column header is missing sample columns.")
            samples = columns[9:]
            if len(samples) != 1:
                raise VcfRejected(
                    f"This version accepts a single-sample VCF. This file has {len(samples)} samples."
                )
            continue
        if line.startswith("#") or not line.strip():
            continue
        variant_count += 1
        if len(variants) < 10 and "\t" in line:
            cols = line.split("\t")
            if len(cols) >= 5:
                variants.append(VariantRow(cols[0], cols[1], cols[3], cols[4]))

    if samples is None:
        raise VcfRejected("The sample header (#CHROM) was not found at the start of the VCF.")
    return VcfSummary(
        sample_name=samples[0].strip() or "sample",
        variant_count=variant_count,
        contigs=contigs,
        variants=variants,
        prefix_capped=prefix_capped,
    )


def _contig_id(line: str) -> str:
    marker = "ID="
    start = line.find(marker)
    if start < 0:
        return ""
    rest = line[start + len(marker) :]
    end = len(rest)
    for index, char in enumerate(rest):
        if char in ",>":
            end = index
            break
    return rest[:end].strip()
