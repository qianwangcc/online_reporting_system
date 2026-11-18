# Scientific module template

Copy this folder:

```bash
cp -a scientific_modules/_template scientific_modules/<service_code>
```

Replace `<service_code>` with the stable code used in `config/platform.yaml` (e.g. `dna_test`).

This template is the **contract** for every scientific module. The runner that materializes workspaces is not fully wired yet; teams should still develop against this layout so modules stay interchangeable.

---

## Shared rules (must follow)

### 1. Personal + declared metadata → `meta.json`

Everything the user entered in the browser (case fields + service intake) and the **declared** VCF facts (genome build, panel, sample name, file name) are written once into:

```text
{work_root}/{task_id}/meta.json
```

Schema: `schemas/meta.schema.json`.  
Do **not** invent a parallel side-car for the same fields. Pipelines may add module-private keys under `meta.json → "module"` only.

### 2. Validated VCF → `input/`

The platform (or bridge) places a validated single-sample VCF here before the module starts:

```text
{work_root}/{task_id}/input/sample.vcf.gz   # or sample.vcf
{work_root}/{task_id}/input/validation.json # receipt: sample_name, size, checksum, genome, panel
```

Modules **must not** re-upload from the browser. If validation fails, the job fails before `src/run` is called.

### 3. Task id alignment → one folder per job

**`task_id` = portal `job.id` (UUID).**  
All intermediate and final files for that run stay under:

```text
{work_root}/{task_id}/
  meta.json
  input/
  work/          # scratch / intermediates (may be large; retention policy later)
  output/        # published artifacts + manifest
  logs/
```

Never write outputs into another task’s directory. Never invent a second task id inside the module.

### 4. Outputs described by config + manifest

- Module-level defaults: `module.yaml` → `outputs` (kinds, whether intermediates are shown in the portal).
- Per-run list: `output/manifest.json` (what actually exists after the run).

Some services expose intermediates (`display: true`); others only publish a final report. The portal reads the manifest—it does not hardcode per-service paths.

### 5. Result UI can be owned separately

Optional portal fragments live under `report_ui/` in this module folder (static notes, mock HTML, or future React islands).  
The main portal links by **`service_code` + `task_id` + manifest artifact id**—so a different person can own the display without forking the analysis code. Until a fragment is registered, the portal keeps using the default HTML/PDF report viewer.

---

## Layout of this template

```text
_template/
  README.md                 # this file
  module.yaml               # code, pools hint, output kinds, display flags
  schemas/
    meta.schema.json
    validation.schema.json
    manifest.schema.json
  src/
    run.py                  # entrypoint: read meta + input, write output/manifest.json
  report_ui/
    README.md               # how display owners plug into the portal
  examples/
    meta.example.json
    manifest.example.json
  bridge/
    PLUGIN.md               # how to wrap this module as backend/plugins/*.py
```

---

## Local dry-run (no portal)

```bash
cd scientific_modules/<service_code>
python src/run.py --work-root /tmp/ors-work --task-id demo-task \
  --meta examples/meta.example.json \
  --vcf /path/to/sample.vcf.gz
```

The script should create `/tmp/ors-work/demo-task/...` following the contract.
