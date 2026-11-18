from __future__ import annotations

from plugins.base import AnalysisPlugin, IntakeField, JobContext, intake_lines, pause, variant_lines, write_pair


class DnaTestPlugin(AnalysisPlugin):
    code = "dna_test"
    # Wellness runs only need the case identifier + VCF. No gender/ethnicity intake.
    intake_fields = []
    pipeline_ready = False

    def execute_stub(self, ctx: JobContext):
        pause(ctx)
        contigs = ", ".join(ctx.summary.contigs[:12]) or "none listed in the prefix"
        sections = [
            ("Case", [ctx.case_label]),
            (
                "Sample",
                [
                    f"Sample name: {ctx.summary.sample_name}",
                    f"File: {ctx.original_name}",
                    f"Genome version: {ctx.genome_build or 'not set'}",
                    f"Panel: {ctx.panel or 'not set'}",
                    f"Contigs in the prefix: {contigs}",
                ],
            ),
            ("Service metadata", intake_lines(ctx, self.intake_fields)),
            ("Variants seen in the file prefix", variant_lines(ctx.summary)),
            (
                "About this report",
                ["Demonstration analysis. This executor does not produce a clinical result."],
            ),
        ]
        return write_pair(ctx.display_name, ctx.banner, sections)
