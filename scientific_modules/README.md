# Scientific modules

Science lives here as **one folder per service**, following the same workspace contract.
The portal (`backend/plugins/`) is only a thin bridge: it creates a task workspace, runs the module entrypoint, and publishes artifacts listed in `output/manifest.json`.

| Portal concept | Module concept |
|---|---|
| `services[].code` in `config/platform.yaml` | Folder name / `module.yaml` `code` |
| Job id (`jobs.id`) | **`task_id`** (do not invent a second id) |
| Case intake + VCF genome/panel | `meta.json` |
| Validated single-sample VCF | `input/` |
| Report rows / future intermediate views | `output/manifest.json` |

Copy `_template/` to a new folder (e.g. `scientific_modules/dna_test/`), then register a bridge plugin under `backend/plugins/`.

Active modules in progress:

| Folder | Code | Notes |
|---|---|---|
| `vcf_preprocessing/` | `vcf_preprocessing` | Portal-ready (`executor: pipeline`, short pool); inspect + liftOver to hg19 |

See `_template/README.md` for the shared rules.
