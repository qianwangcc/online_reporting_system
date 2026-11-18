# Codebase inventory

One- or two-sentence notes on each path in this working directory. Generated and dependency trees are listed once as directories rather than file by file.

## Root

| Path | Description |
|---|---|
| `.env.example` | Template for runtime secrets and connection settings such as database URL, session secret, bootstrap admin, and object-storage keys. Copy it to `.env` before a local or Compose run; the real `.env` is not committed. |
| `.gitignore` | Tells Git to ignore local environments, caches, build output, and secrets so those artifacts stay off the repository. |
| `.venv/` | Local Python virtualenv created during development to install backend packages and run pytest. Docker images do not use this directory. |
| `README.md` | Short project overview with layout notes and how to test or start the stack later. |
| `Dockerfile` | Builds the shared Python image for the API and worker services from `backend/` and `config/`. |
| `docker-compose.yml` | Declares Postgres, MinIO, API, two worker pools, and the web portal, including host port `8080` and build-time host networking for DNS. |
| `config/` | Holds platform configuration files loaded at startup and on admin reload. |
| `config/platform.yaml` | Source of truth for features, services, roles, storage limits, worker pools, and AI settings. |
| `docs/` | Project documentation for planning and orientation. |
| `docs/platform-plan.md` | Architecture and product plan for the reporting portal, including users, credits, plugins, and production growth. |
| `docs/workflow.md` | Current delivery workflow: partner web portal, customer app PDF download, credits without web buy. |
| `docs/codebase-inventory.md` | This file: a short description of each code path and notable directory. |
| `docs/team-working-plan.md` | Team roles, peer review, and phase plan for three bioinformaticians plus manager. |
| `scientific_modules/` | Per-service science workspaces; `_template/` is the shared layout contract (meta.json, validated VCF input, task_id folders, output manifest). |
| `data/` | Local runtime data directory used when storage or SQLite paths point under the repo. |
| `data/reporting.db` | SQLite database file created by a local non-Compose run of the API. Safe to delete for a clean local start. |
| `backend/` | Python application: platform core, plugins, HTTP API, worker, and tests. |
| `frontend/` | React portal sources, Vite tooling, and the nginx image used to serve the built site. |

## Backend package and tests

| Path | Description |
|---|---|
| `backend/pyproject.toml` | Declares the Python package name, dependencies, optional test extras, and pytest settings. |
| `backend/online_reporting_system.egg-info/` | Setuptools metadata produced by an editable `pip install`; regenerable and gitignored in practice. |
| `backend/.pytest_cache/` | Pytest cache from local test runs; regenerable and ignored by Git. |
| `backend/data/` | Backend-local data folder that may hold a SQLite file when the process cwd is `backend/`. |
| `backend/data/reporting.db` | SQLite database created when the API was exercised with a relative database path under `backend/`. |
| `backend/tests/` | Automated tests for the platform API and job flow. |
| `backend/tests/test_platform.py` | End-to-end coverage for auth, credits, VCF upload, both services, counseling, AI, roles, and config reload. |

## Backend API

| Path | Description |
|---|---|
| `backend/api/` | FastAPI application package that exposes HTTP endpoints for the portal. |
| `backend/api/__init__.py` | Marks `api` as a Python package. |
| `backend/api/main.py` | Creates the FastAPI app, CORS, lifespan bootstrap, health check, and router mounting. |
| `backend/api/deps.py` | Shared request dependencies for database sessions, the current user, session cookies, and permission checks. |
| `backend/api/serialize.py` | Converts SQLAlchemy rows into JSON-friendly dicts for catalog, cases, jobs, users, and admin views. |
| `backend/api/routers/` | HTTP route modules grouped by feature area. |
| `backend/api/routers/__init__.py` | Marks the routers package. |
| `backend/api/routers/auth.py` | Registration, login, logout, and `/me` for individual accounts and session cookies. |
| `backend/api/routers/catalog.py` | Service catalog, wallet balances, and demo checkout orders that grant credits without card data. |
| `backend/api/routers/cases.py` | Case creation, listing, and VCF upload through proxy or presigned-style tickets. |
| `backend/api/routers/jobs.py` | Starting runs, listing jobs, viewing or downloading reports, counseling actions, and the report AI chat. |
| `backend/api/routers/admin.py` | Platform and partner-admin operations: users, organizations, roles, credit adjustments, audit, and config reload. |

## Backend platform core

| Path | Description |
|---|---|
| `backend/platform_core/` | Domain logic shared by the API and the worker: models, credits, storage, config, and jobs. |
| `backend/platform_core/__init__.py` | Marks `platform_core` as a Python package. |
| `backend/platform_core/settings.py` | Environment-backed settings and small time helpers used across the process. |
| `backend/platform_core/platform_config.py` | Loads and validates `platform.yaml`, then syncs service and role rows into the database. |
| `backend/platform_core/permissions.py` | Fixed set of permission names the API knows how to enforce. |
| `backend/platform_core/security.py` | Password hashing and session-token helpers. |
| `backend/platform_core/errors.py` | Application error types that map to HTTP status codes. |
| `backend/platform_core/models.py` | SQLAlchemy tables for users, orgs, credits, cases, files, jobs, reports, AI, and audit. |
| `backend/platform_core/runtime.py` | Builds the process context: settings, config, database engine, and object store. |
| `backend/platform_core/bootstrap.py` | Creates tables via startup, syncs config, and seeds the first admin from the environment. |
| `backend/platform_core/access.py` | Role permission helpers and case visibility rules for individuals, partners, and operators. |
| `backend/platform_core/credits.py` | Append-only credit ledger: purchase, hold, capture, release, and admin adjustment. |
| `backend/platform_core/payments.py` | Demo checkout adapter that records a purchase without collecting card details. |
| `backend/platform_core/storage.py` | Local-disk and S3-compatible object storage for VCF and report bytes. |
| `backend/platform_core/files.py` | Storage quota checks and VCF acceptance after upload. |
| `backend/platform_core/vcf.py` | Reads a plain or gzip VCF prefix and rejects multi-sample files. |
| `backend/platform_core/catalog.py` | Decides whether a configured service is currently allowed to accept new jobs. |
| `backend/platform_core/jobs.py` | Queues jobs, claims them for workers, runs plugins, stores reports, and settles credits. |
| `backend/platform_core/reports.py` | Builds escaped HTML and a simple one-page PDF for demonstration executors. |
| `backend/platform_core/ai.py` | Report-question assistant with a local stub provider and an optional OpenAI-compatible client. |
| `backend/platform_core/audit.py` | Writes audit events for sensitive actions such as report views and credit changes. |

## Backend plugins and worker

| Path | Description |
|---|---|
| `backend/plugins/` | Scientific service plugins loaded by service code. |
| `backend/plugins/__init__.py` | Marks the plugins package. |
| `backend/plugins/base.py` | Shared plugin contract, wait helper, and HTML/PDF report packaging for stubs. |
| `backend/plugins/dna_test.py` | Demonstration DNA-test service that summarizes a VCF prefix into a sample report. |
| `backend/plugins/variant_interpretation.py` | Demonstration interpretation service that includes a clinical note and counseling follow-up. |
| `backend/plugins/registry.py` | Maps service codes to installed plugin instances for the worker and catalog. |
| `backend/worker/` | Background process that claims queued jobs for a named worker pool. |
| `backend/worker/__init__.py` | Marks the worker package. |
| `backend/worker/__main__.py` | Allows `python -m worker` to start the loop. |
| `backend/worker/main.py` | Worker entrypoint: reads `WORKER_POOL`, claims matching jobs, and runs them with a thread pool. |

## Frontend

| Path | Description |
|---|---|
| `frontend/package.json` | Frontend package name, scripts, and npm dependencies for React and Vite. |
| `frontend/package-lock.json` | Locked npm dependency tree used for reproducible installs. |
| `frontend/tsconfig.json` | TypeScript compiler options for the portal sources. |
| `frontend/vite.config.ts` | Vite build and local-dev proxy settings for `/api` during `npm run dev`. |
| `frontend/index.html` | HTML shell that mounts the React application. |
| `frontend/nginx.conf` | Nginx config for the web image: static files plus proxy of `/api` to the API service. |
| `frontend/Dockerfile` | Multi-stage build that compiles the portal and serves it with nginx. |
| `frontend/node_modules/` | Installed npm packages from local or image builds; regenerable and gitignored. |
| `frontend/dist/` | Production frontend build output from Vite; regenerable and gitignored. |
| `frontend/src/` | React application source for customers and admins. |
| `frontend/src/main.tsx` | React entrypoint that mounts the app inside a browser router. |
| `frontend/src/App.tsx` | Portal pages: auth, wallet, buy, cases, job report view, AI chat, and admin screens. |
| `frontend/src/api.ts` | Typed fetch helpers, session-aware API calls, and VCF upload for proxy or ticket modes. |
| `frontend/src/styles.css` | Shared layout and component styles for the portal. |

## Notes on omitted trees

| Path | Description |
|---|---|
| `**/__pycache__/` | Bytecode caches created by Python imports; regenerable and ignored. |
| Docker image layers | Built images such as `online_reporting_system-api` live in the Docker store, not as files in this directory. |
