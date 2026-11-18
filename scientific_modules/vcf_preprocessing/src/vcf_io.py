from __future__ import annotations

import gzip
from pathlib import Path
from typing import TextIO, Iterator


def open_vcf_text(path: Path) -> TextIO:
    if path.name.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def open_vcf_write(path: Path) -> TextIO:
    if path.name.endswith(".gz"):
        return gzip.open(path, "wt", encoding="utf-8")
    return path.open("w", encoding="utf-8")


def iter_vcf_lines(path: Path) -> Iterator[str]:
    with open_vcf_text(path) as handle:
        for line in handle:
            yield line.rstrip("\n")
