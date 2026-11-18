# vcf_preprocessing

Complete preprocessing module for uploaded VCFs.

## Core inputs

| Input | Where | Required |
|---|---|---|
| VCF file | `input/sample.vcf` or `input/sample.vcf.gz` | yes |
| `genome_build` | `meta.json → vcf.genome_build` (`hg18` / `hg19` / `hg38`) | yes |

Optional: `panel`, sample name, case label (for the HTML report).

## What it does

1. **Provenance** — fileformat, reference/source header lines, contig list, INFO/FORMAT/FILTER dictionaries  
2. **Variants** — counts of SNV / MNV / indel / CNV / SV; chrom tallies; rsID-like IDs; examples  
3. **Quality** — FILTER histogram; QUAL and DP summaries  
4. **Genotypes** — GT zygosity counts (hom_ref / het / hom_alt / missing)  
5. **LiftOver → hg19** — automatic when build is not hg19/GRCh37 (via `pyliftover`, UCSC chains downloaded on first use)

## Outputs

- `output/final/report.html` — human-readable summary  
- `output/final/sample.hg19.vcf` — pass-through or lifted VCF  
- `output/intermediate/qc_summary.json`  
- `output/intermediate/vcf_inspection.json` — full machine-readable inspection  
- `output/intermediate/liftover_unmapped.tsv` — loci that did not lift (SV/CNV or no chain hit)  
- `output/manifest.json`

## Local dry-run

```bash
pip install -r requirements.txt
cd scientific_modules/vcf_preprocessing

python3 src/run.py \
  --work-root /tmp/ors-work \
  --task-id demo-pre-hg19 \
  --meta examples/meta.example.json \
  --vcf /path/to/sample.vcf
```

For an hg38 file, set `"genome_build": "hg38"` in meta (see `examples/meta.hg38.example.json`). First liftover downloads UCSC chain data (needs network once).

Optional `meta.module` knobs:

```json
"module": {
  "max_variant_scan": 200000,
  "allow_skip_liftover": false
}
```

## Portal bridge

Not registered in `platform.yaml` yet. When ready, see `bridge/PLUGIN.md`.
