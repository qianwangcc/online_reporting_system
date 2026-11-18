from plugins.dna_test import DnaTestPlugin
from plugins.variant_interpretation import VariantInterpretationPlugin
from plugins.vcf_preprocessing import VcfPreprocessingPlugin

REGISTRY = {
    DnaTestPlugin.code: DnaTestPlugin(),
    VariantInterpretationPlugin.code: VariantInterpretationPlugin(),
    VcfPreprocessingPlugin.code: VcfPreprocessingPlugin(),
}
