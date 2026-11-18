# Standard Genetics Reporting

Demo platform for selling analysis credits, uploading a single-sample VCF, and running configured services. The first services are a DNA test report and a variant interpretation report. Interpretation can request genetic counseling and answer questions about that report.

Nothing in this repository is started for you. Containers, the API, and the website are not running.

## Layout

- `config/platform.yaml` — services, roles, feature switches, storage limits, worker pools, AI
- `backend/` — API, worker, credit ledger, and the two service plugins
- `frontend/` — portal for customers and admins
- `docker-compose.yml` — Postgres, object storage, API, two workers, and the website, for a later run

## Checks

From the repository root, with Python 3.10 or newer:

```bash
python3 -m venv .venv
.venv/bin/pip install -e "./backend[test]"
.venv/bin/pytest backend/tests
```

The frontend typecheck is `npm install` and `npm run build` inside `frontend/`.

## Later, when you choose to run it

Copy `.env.example` to `.env` and set `ORS_SESSION_SECRET` plus the bootstrap admin password. For a machine without MinIO, set `storage.backend` in `config/platform.yaml` to `local`.

`docker compose up -d` starts the stack. On this host the portal listens on **port 8088** (`http://<server>:8088`). Storage is local disk (MinIO images could not be pulled here). `ORS_STUB_WAIT_SECONDS=0` makes the demonstration reports finish immediately; leave it empty to wait for each service's configured minutes.

Default admin: `admin@example.com` / `change-me-please`.

Add a scientific service by installing its plugin and adding a block under `services`, then reload config in the admin screen. Remove a service by deleting that block and reloading. Past reports stay available.
