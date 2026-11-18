from __future__ import annotations

from plugins.base import AnalysisPlugin, IntakeField, JobContext, intake_lines, pause, variant_lines, write_pair


class VariantInterpretationPlugin(AnalysisPlugin):
    code = "variant_interpretation"
    intake_fields = [
        IntakeField(
            code="clinical_note",
            label="Clinical note",
            kind="textarea",
            required=True,
            help="Relevant history or indication for interpretation.",
        ),
        IntakeField(
            code="gender",
            label="Gender",
            kind="select",
            required=True,
            options=("female", "male", "other", "prefer_not_to_say"),
        ),
        IntakeField(
            code="ethnicity",
            label="Ethnicity",
            kind="select",
            required=False,
            options=(
                "east_asian",
                "south_asian",
                "european",
                "african",
                "hispanic",
                "mixed",
                "other",
                "prefer_not_to_say",
            ),
            help="Optional. Used when ancestry context helps interpretation.",
        ),
    ]
    pipeline_ready = False

    def execute_stub(self, ctx: JobContext):
        pause(ctx)
        note = str(ctx.intake.get("clinical_note") or "").strip() or "No note was provided."
        sections = [
            ("Case", [ctx.case_label]),
            (
                "Sample",
                [
                    f"Sample name: {ctx.summary.sample_name}",
                    f"File: {ctx.original_name}",
                    f"Genome version: {ctx.genome_build or 'not set'}",
                    f"Panel: {ctx.panel or 'not set'}",
                ],
            ),
            ("Service metadata", intake_lines(ctx, self.intake_fields)),
            ("Clinical note", [note]),
            ("Variants seen in the file prefix", variant_lines(ctx.summary)),
            (
                "Interpretation",
                [
                    "The demonstration executor lists variants it could read and does not classify them.",
                    "It does not assign pathogenicity, diagnosis, or a treatment.",
                    "A finished run can request genetic counseling when that action is enabled.",
                ],
            ),
        ]
        return write_pair(ctx.display_name, ctx.banner, sections)
