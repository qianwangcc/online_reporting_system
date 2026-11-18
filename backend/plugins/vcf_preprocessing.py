from __future__ import annotations

from plugins.base import AnalysisPlugin, JobContext, pause, variant_lines, write_pair
from plugins.module_bridge import prepare_and_run


class VcfPreprocessingPlugin(AnalysisPlugin):
    code = "vcf_preprocessing"
    intake_fields = []
    pipeline_ready = True

    def execute_stub(self, ctx: JobContext):
        """Demo fallback if config still uses executor: stub."""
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
            ("Variants seen in the file prefix", variant_lines(ctx.summary)),
            (
                "About this report",
                [
                    "Stub executor only. Set executor: pipeline in platform.yaml to run "
                    "scientific_modules/vcf_preprocessing (inspect + liftOver to hg19).",
                ],
            ),
        ]
        return write_pair(ctx.display_name, ctx.banner, sections)

    def execute_pipeline(self, ctx: JobContext):
        return prepare_and_run(ctx, module_code=self.code, entrypoint="src/run.py")
