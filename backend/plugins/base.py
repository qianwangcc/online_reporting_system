from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from platform_core.errors import PlatformError
from platform_core.reports import render_html, render_pdf
from platform_core.vcf import VcfSummary


@dataclass(frozen=True)
class IntakeField:
    """Service-specific metadata collected when a run starts (not the case identifier)."""

    code: str
    label: str
    kind: str = "text"  # text | textarea | select | date
    required: bool = False
    options: tuple[str, ...] = ()
    help: str = ""

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "label": self.label,
            "kind": self.kind,
            "required": self.required,
            "options": list(self.options),
            "help": self.help,
        }


@dataclass
class ReportArtifact:
    kind: str
    content: bytes


@dataclass
class JobContext:
    service_code: str
    display_name: str
    object_key: str
    summary: VcfSummary
    intake: dict
    case_label: str
    original_name: str
    banner: bool
    wait_seconds: int
    genome_build: str = ""
    panel: str = ""
    # Pipeline / scientific_modules bridge fields (optional for stub executors).
    job_id: str = ""
    case_id: str = ""
    sample_name: str = ""
    checksum_sha256: str = ""
    size_bytes: int = 0
    case_subject_name: str | None = None
    case_subject_contact: str | None = None
    case_subject_dob: str | None = None
    case_external_task_id: str | None = None
    storage: Any = None
    work_root: Path | None = None
    modules_root: Path | None = None


class AnalysisPlugin:
    code = ""
    intake_fields: list[IntakeField] = []
    pipeline_ready = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if "intake_fields" not in cls.__dict__:
            cls.intake_fields = []

    @property
    def required_intake(self) -> list[str]:
        return [item.code for item in self.intake_fields if item.required]

    def execute_stub(self, ctx: JobContext) -> list[ReportArtifact]:
        raise NotImplementedError

    def execute_pipeline(self, ctx: JobContext) -> list[ReportArtifact]:
        raise PlatformError(409, f"The pipeline executor for {self.code} is not configured.")


def intake_lines(ctx: JobContext, fields: list[IntakeField]) -> list[str]:
    lines = []
    for item in fields:
        value = str(ctx.intake.get(item.code) or "").strip()
        if value:
            lines.append(f"{item.label}: {value}")
    return lines or ["No service metadata was provided."]


def pause(ctx: JobContext) -> None:
    if ctx.wait_seconds > 0:
        time.sleep(ctx.wait_seconds)


def variant_lines(summary: VcfSummary) -> list[str]:
    if not summary.variants:
        message = "No variant rows were read from the file prefix."
        if summary.prefix_capped:
            message += " The count covers the first part of the file only."
        return [message]
    lines = [f"{row.chrom}:{row.pos} {row.ref}>{row.alt}" for row in summary.variants]
    if summary.prefix_capped:
        lines.append(f"{summary.variant_count} variant rows were seen in the first part of the file.")
    else:
        lines.append(f"{summary.variant_count} variant rows were read.")
    return lines


def write_pair(title: str, banner: bool, sections: list[tuple[str, list[str]]]) -> list[ReportArtifact]:
    return [
        ReportArtifact("html", render_html(title=title, banner=banner, sections=sections)),
        ReportArtifact("pdf", render_pdf(title=title, banner=banner, sections=sections)),
    ]
