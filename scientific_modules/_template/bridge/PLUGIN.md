# Bridging this module to the portal plugin

The portal still loads Python classes from `backend/plugins/` (see `plugins/registry.py`).
A module under `scientific_modules/<code>/` is the **science workspace**. The plugin class is a thin adapter.

## Responsibilities of the bridge (platform steward / design steward)

When a job starts (`execute_pipeline`):

1. Set `task_id = job.id`.
2. Create `{work_root}/{task_id}/`.
3. Write `meta.json` from case + intake + VCF declared fields (genome, panel, sample).
4. Stage the validated VCF into `input/` and write `input/validation.json`.
5. Run `module.yaml → entrypoint` (e.g. `python src/run.py --work-root … --task-id …`).
6. Read `output/manifest.json`.
7. For each artifact with `role: final` (and intermediates with `display: true` if the product wants them), copy bytes into object storage and create `Report` rows (or a future intermediate table).
8. On non-zero exit or `status: failed`, mark the job failed and surface `error_message`.

Stub path (`execute_stub`) can keep generating demo HTML/PDF without the workspace, until the pipeline is ready.

## What module owners own

- Everything under `scientific_modules/<code>/` except inventing a new id scheme.
- `module.yaml` output list and which intermediates are displayable.
- Optional `report_ui/` content for the frontend lead.

## What module owners do not own

- Credit hold/capture, auth, HTTP routes, worker pool processes.
- Changing `task_id` meaning away from `jobs.id`.
