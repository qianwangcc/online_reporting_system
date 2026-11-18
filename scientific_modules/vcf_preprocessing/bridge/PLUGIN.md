# Bridging `vcf_preprocessing` to the portal

## Status

Wired in the portal:

| Piece | Location |
|---|---|
| Catalog + short worker pool | `config/platform.yaml` → `vcf_preprocessing`, `executor: pipeline` |
| Plugin | `backend/plugins/vcf_preprocessing.py` |
| Shared runner | `backend/plugins/module_bridge.py` |
| Registry | `backend/plugins/registry.py` |

## Contract

| Portal | Module |
|---|---|
| Job id | `task_id` |
| Uploaded VCF | `input/sample.vcf[.gz]` |
| Declared `genome_build` | `meta.json → vcf.genome_build` (**required**) |
| Optional panel / sample | `meta.json → vcf.*` |

## Bridge steps (implemented)

1. Create `{ORS_MODULE_WORK_ROOT}/{task_id}/`
2. Write `meta.json` (includes `vcf.genome_build` from the stored file)
3. Stage validated VCF into `input/`
4. Run: `python src/run.py --work-root … --task-id {job.id}`
5. Publish HTML from `output/manifest.json` into portal `Report` rows

Workers need `pyliftover` (installed in the API/worker image via `scientific_modules/vcf_preprocessing/requirements.txt`).

## After deploy

1. Rebuild `api` / `worker-short` / `worker-long` images so `scientific_modules` and pyliftover are present.
2. Reload catalog (or restart API) so `Service` rows pick up `vcf_preprocessing`.
3. Grant credits for `vcf_preprocessing` (checkout is often `off`) and start a run from My services.
