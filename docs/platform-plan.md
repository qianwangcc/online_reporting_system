# Online reporting platform — plan

Status: demo stack runs on this host. Product direction: **partner + staff web portal**; **end customers open finished reports in the app**. See `docs/workflow.md`.

This portal is packaged so the same containers can move to production by changing configuration and how many copies of each container run. Partners (and staff) upload a VCF, start a named service, and review outputs here. Finished PDF/JSON is stored once; customers download via the app. Operators watch users, credits, and jobs.

The portal does not contain the science. Each analysis is a plugin / scientific module. Which modules are loaded, what they cost, and which follow-up actions they offer are set in a config file.

## Goals

- Host a demo on this server, then move the same system to production as data volume grows.
- **Credits per service** for partner orgs; web self-serve checkout stays off (`checkout: off`) until a deliberate provider is attached. Admins grant runs by contract.
- Serve partners and admins on the website; send end customers to the **app** for report viewing.
- Scientific scope: VCF in; modules such as `vcf_preprocessing`, `dna_test`, `variant_interpretation`.
- Keep services, feature switches, role definitions, delivery links, and AI settings in config.
- After a report exists, allow an AI assistant (partner/staff) to answer questions about that report.
- Let an operator add users and assign roles without a new code release.

## Decisions

| Topic | Decision |
|---|---|
| First scientific scope | VCF input. Services include preprocessing plus wellness / interpretation modules as they are bridged. |
| Payment on website | **Off for consumers.** Demo checkout code remains for labs; production partners get credits via admin/contract. Customer subscribe/pay happens in the **app**. |
| Report delivery | Generate **PDF (and optional JSON) once** at job success → object storage → partner portal view and/or **app download**. Do not re-run science to display. |
| Account types | `public` (legacy/demo individual) and `business` (B2B partner member). Primary ops users are business + staff. |
| Who holds credits | Organization wallet for partners. Admin `credits.adjust` tops up. |
| Intake | Public accounts enter personal details. Business accounts enter an external task id. Both receive an internal case id. |
| Roles | Permission names in code; role definitions in config; assign in admin UI. |
| Users | Created in admin or by partner admin for their org. Bootstrap admin from env on empty DB. |
| Services | Loaded from config. Remove a service by deleting its block and reloading. Historical reports stay readable. |
| Files and runs | One case holds one VCF. Each service run is its own job and spends one credit of that service. |
| VCF shape | Single-sample in the first version. A multi-sample file is rejected with a clear message. |
| Genetic counseling | In-portal request on a finished interpretation (partner/staff). |
| Demo reports | Marked not for clinical use until `features.clinical_use_banner` is turned off for a validated pipeline. |
| Job queue | Postgres (`SKIP LOCKED`) for demo and first production stage. |
| AI | Answers from the current report only; for portal users with permission, not the consumer app MVP. |

## Users and roles

**B2B partner (`business`).** Primary website user. Organization owns the credit pool and cases. Partner admin invites colleagues. Members see org cases only.

**Admin / ops.** Platform staff roles from config (jobs, credits, orgs, reload).

**Individual (`public`).** Still supported in code for demos; product Welcome steers end customers to the **app**, not web buy.

**End customer (app).** Not a full partner-portal user. Opens finished reports after subscribe/login in the app.

Seed roles, all editable in config:

| Role | Who | Typical permissions |
|---|---|---|
| `individual` | Public / demo | Own cases, read reports (web buy not offered on Welcome) |
| `partner_member` | Business account | Organization cases and reports, request follow-up, use AI when enabled |
| `partner_admin` | Business account | Partner member rights, plus invite users into the organization |
| `ops_admin` | Platform staff | Read users, read all jobs, retry a failed job, read the audit log |
| `superadmin` | Platform staff | Create users, assign roles, manage organizations, adjust credits, reload config |

A new admin level is a new block in the role list. Example: a finance role with `credits.adjust` and `orders.read` and nothing else.

Permissions the first version enforces:

- `cases.own`, `cases.org`, `orders.create`
- `reports.read`, `actions.request`, `ai.use`
- `users.create`, `users.read`, `users.assign_role`, `users.invite_org`
- `orgs.manage`, `jobs.read_all`, `jobs.retry`
- `credits.adjust`, `orders.read`, `services.reload`, `audit.read`

## Services in the first phase

| Service code | Input | Output | Follow-up | AI on the report |
|---|---|---|---|---|
| `dna_test` | Single-sample VCF | DNA test report (HTML and PDF) | none | off |
| `variant_interpretation` | Single-sample VCF plus a short clinical note | Variant interpretation report (HTML and PDF) | genetic counseling request | on |

Demo plugins check the VCF header, read a bounded prefix of the file, wait for the configured duration, and write a sample report. `executor: pipeline` on that service swaps in the real analysis later. The portal, credits, and stored reports stay as they are.

## Partner flow (website)

1. Partner is onboarded; admin grants org credits (or demo checkout in lab only).
2. Partner signs in → My services shows remaining runs.
3. Create a case, upload one single-sample VCF (or reuse).
4. Start a service that still has credit → hold one credit.
5. Workers run the module; on success, artifacts (HTML/PDF/JSON) are stored once; credit is captured.
6. Partner reviews the report in the portal; optional counseling / AI.
7. Customer is notified separately and opens the **same finished PDF** in the app.

## Customer flow (app)

1. Download app (Welcome QR / store links when configured).
2. Subscribe / sign in in the app.
3. When analysis is ready, app calls API → downloads stored PDF (optional cache on device).
4. No continuous host compute for display; no re-generation of the official PDF on each open.

## How a run moves through the system

```mermaid
flowchart LR
  subgraph portal [Partner portal]
    Grant[Admin or contract credits]
    Intake[Create case and upload VCF]
    Start[Start a service]
    PartnerView[Partner report review]
  end
  subgraph core [Platform]
    Ledger[Credit ledger]
    Queue[Job table]
    Store[Object storage]
  end
  subgraph plugins [Modules]
    DNA[dna_test]
    VI[variant_interpretation]
    Prep[vcf_preprocessing]
  end
  subgraph app [Customer app]
    AppView[Open stored PDF]
  end
  Grant --> Ledger
  Intake --> Store
  Start --> Ledger
  Start --> Queue
  Queue --> Prep
  Queue --> DNA
  Queue --> VI
  Prep --> Store
  DNA --> Store
  VI --> Store
  Store --> PartnerView
  Store --> AppView
```

Job states: `queued` → `running` → `succeeded` or `failed`.

An admin credit adjustment is another ledger row. The balance shown in the wallet is the sum of the rows for that owner and service. The owner is the user for a public account and the organization for a business account.

Full delivery narrative: `docs/workflow.md`.

## Config file

`config/platform.yaml` is the source of truth for features, services, role definitions, storage limits, worker pools, and AI. Secrets (database URL, storage keys, AI key, bootstrap admin password) stay in the environment, not in this file.

On startup, and when an operator with `services.reload` triggers a reload, the process applies this file to the database. Reload updates service catalog rows and role definitions. It does not delete users, cases, orders, or reports. A service removed from the file disappears from the catalog and will not accept new jobs. Old reports for that service remain.

```yaml
features:
  checkout: demo                 # demo | provider
  clinical_use_banner: true
  genetic_counseling: true
  ai_assistant: true

storage:
  backend: minio                 # minio | s3
  upload_mode: presigned         # proxy | presigned
  max_upload_mb: 2048
  retention_days: 365
  quota_gb_per_owner: 50

workers:
  pools:
    - name: short
      services: [dna_test]
      concurrency: 2
    - name: long
      services: [variant_interpretation]
      concurrency: 1

services:
  - code: dna_test
    enabled: true
    display_name: DNA test report
    price: 1
    estimated_minutes: 5
    executor: stub               # stub | pipeline
    input: vcf_single_sample
    ai: false
    actions: []
  - code: variant_interpretation
    enabled: true
    display_name: Variant interpretation
    price: 1
    estimated_minutes: 20
    executor: stub
    input: vcf_single_sample
    ai: true
    actions: [genetic_counseling]

roles:
  - code: individual
    account_type: public
    permissions: [cases.own, orders.create, reports.read, actions.request]
  - code: partner_member
    account_type: business
    permissions: [cases.org, reports.read, actions.request, ai.use]
  - code: partner_admin
    account_type: business
    permissions: [cases.org, users.invite_org, orders.create, reports.read, actions.request, ai.use]
  - code: ops_admin
    permissions: [users.read, jobs.read_all, jobs.retry, audit.read]
  - code: superadmin
    permissions: [users.create, users.read, users.assign_role, orgs.manage, jobs.read_all, jobs.retry, credits.adjust, orders.read, services.reload, audit.read]

ai:
  enabled: true
  provider: stub                 # stub | openai_compatible
  model: ""
  surfaces: [report]
  disclaimer: "This assistant explains the report on file. It is not a clinical diagnosis."
```

To add a scientific service later: put the plugin package on the worker image, add a `services` block, and reload. To remove it: delete that block and reload. The website renders the catalog, the intake form, the report list, and the follow-up buttons from these records.

## Plugin contract

Each plugin is a Python package registered under its `code`. The config block must match a package the worker has installed. The plugin declares intake fields beyond the shared header, the input type, and how `execute(context)` runs.

`execute` receives the VCF location and a place to write outputs. It does not touch credits, login, or roles. A heavy pipeline submits work to an outside cluster and returns when the report files are stored. The portal worker’s job is to claim the queue row and call `execute`.

## Domain model

- **User.** Email, password, account type (`public` or `business`), organization (business only), assigned roles.
- **Organization.** B2B partner. Owns credits and cases for its members.
- **Role.** Code plus the permission list, synced from config.
- **Service.** Catalog row synced from config: name, price, duration, enabled, executor, AI flag, actions.
- **Order.** A simulated purchase. Lines grant credits. No card data.
- **Credit ledger.** Append-only. Owner is a user or an organization. Entry types: purchase, hold, capture, release, admin adjustment.
- **Case.** Owner, internal id, external task id, subject details.
- **File.** Object key, checksum, size. Bytes live in object storage.
- **Job.** Case, service code, state, timestamps, expected ready time.
- **Report.** Job, kind (`html` or `pdf`), object key.
- **Action request.** Job, action code, status.
- **AI conversation.** Case, user, messages. Stored for audit.
- **Audit event.** Report views and downloads, job starts, credit changes, role changes, user invites, AI questions.

Personal details sit on the case, separate from the VCF object.

## AI assistant

The assistant is a platform feature, not a third scientific service, and it does not spend analysis credits.

- It is available on a finished report when `features.ai_assistant` is on and that service has `ai: true`. The first phase turns it on for variant interpretation and off for the DNA test report.
- The model receives that report and the service description. It does not receive other customers’ files, the raw VCF, or a tool that can start a job or change credits.
- `provider: stub` answers from the report text with no external model, so the demo runs with no key. `provider: openai_compatible` calls the endpoint and model named in config. The API key comes from the environment.
- Each reply is stored on the case and written to the audit log. The configured disclaimer is shown with the conversation.
- A business organization uses the same switch. Turning AI off in config hides it for everyone.

The chat panel is built after both reports can be opened, because it needs a report to read. The config keys, the conversation tables, and the provider interface are part of the platform from the start so the panel is a screen, not a new architecture.

## Runtime on this server

Demo stack, one Docker Compose file:

| Piece | Role |
|---|---|
| Web | React portal: catalog, wallet, new analysis, tasks, report, counseling, AI panel, admin |
| API | FastAPI. Sessions. Loads `config/platform.yaml` |
| Worker | Same image as the API, different command. One process per worker pool |
| Postgres | Users, organizations, roles, orders, ledger, cases, jobs, reports, conversations, audit |
| MinIO | VCF and report files, S3 API |

```
online_reporting_system/
  docker-compose.yml
  .env.example
  config/platform.yaml
  docs/platform-plan.md
  backend/
    platform_core/     config load, auth, credits, jobs, storage, AI provider
    plugins/
      dna_test/
      variant_interpretation/
    api/
    worker/
  frontend/
```

## Production infrastructure as data grows

Three kinds of data grow, and each has its own place. File bytes (VCFs, PDFs) go to object storage. Job and account rows go to Postgres. Analysis CPU goes to worker pools, or to an outside pipeline when a plugin needs one. The website and the API stay stateless.

The same images are used in every stage. What changes is the config (`storage.backend`, pool concurrency, upload mode, retention) and how many copies run.

### Stage A — this server

Compose as above. Fine for the demo and early files. `upload_mode: proxy` is acceptable while VCFs are small. Presigned upload can be turned on here too, so the production path is already the one customers use.

### Stage B — production, larger files, modest job volume

Move the pieces that get heavy onto their own capacity. Keep a single API codebase.

- **Object storage.** MinIO on its own disks, or S3-compatible storage. Set `storage.backend` and the endpoint in the environment. Turn on `upload_mode: presigned` so the browser sends the VCF straight to storage in parts. The API only authorizes the upload and records the key. A multi-gigabyte file never passes through the web process.
- **Retention and quota.** `retention_days` and `quota_gb_per_owner` cap how much each individual or partner can keep. Older objects can move to a colder storage tier with a lifecycle rule on the bucket. Reports can be kept longer than raw VCFs by using a separate prefix and a separate rule.
- **Postgres.** A dedicated instance with backups, and a connection pool in front of it. It stores metadata only. Indexes on job status, owner, and service cover the admin screens. A daily backup, plus storage versioning, is the recovery plan.
- **API.** Two or more stateless replicas behind a reverse proxy. Sessions live in Postgres so any replica can serve a user.
- **Workers.** Scale by pool, using the `workers.pools` list. Add replicas of the short pool without adding interpretation capacity, and the reverse. Concurrency in the config is the knob. Queue depth and the age of the oldest queued job tell you when to add a replica.
- **Partner volume.** A partner who uploads many cases uses the same presigned path and the organization quota. A later config entry can pin a pool to one organization if one partner should not fill the shared queue.

### Stage C — large job counts or heavy science

- Run the same containers under an orchestrator. Scale worker pools from queue age per service.
- Add a Postgres read replica for admin lists and audit browsing. Partition the audit and job-history tables by month when those tables get large. The live queue stays a small set of `queued` and `running` rows.
- A service that needs a cluster, GPU, or workflow engine does that inside its plugin. `execute` submits the job, polls, and writes the report back to object storage. That compute does not run inside the API container.
- If the Postgres queue itself becomes the limit, replace the claim query with a broker. Plugins, credits, and the portal stay put.
- Metrics to alert on: oldest queued job by service, stored bytes, failed jobs, API error rate, database disk.

What this path avoids is splitting the portal into a microservice per feature. The split that matters for size is already the one above: API, workers, database, object storage, and optional remote science per plugin.

## Access

Individuals see their own cases. Partner members see their organization’s cases. An admin sees what their role allows; `jobs.read_all` is required to see every customer. Downloads go through the API, which checks that permission and writes an audit row. Object keys are unguessable. VCF contents and AI prompts that include report text are kept out of application logs. The stored conversation is the audit copy.

## Admin screens

- Add a user, set `public` or `business`, attach a business user to an organization, assign a role.
- Partner admin: invite a user into that organization only.
- Counts: users, organizations, jobs by status, credits outstanding.
- Job list by service and status, including work in progress and failures. Retry a failed job when the role allows it.
- Adjust a credit balance. The adjustment is a ledger row.
- Reload config after a file change. Enable or disable a service by editing config and reloading.

## Build order

1. Compose, config loader, database, login, bootstrap admin.
2. Users, organizations, roles from config. Admin can add a user and assign a role. Partner admin can invite into the organization.
3. Catalog from config, demo checkout, balances per user and per organization.
4. Case, VCF upload, `dna_test` through to a viewable report.
5. `variant_interpretation` and the counseling request.
6. Admin operations: counts, job list, credit adjustment, config reload.
7. AI panel on the interpretation report, with the stub provider.
8. Replace a stub executor with a real pipeline when that pipeline is ready. Raise replica counts and switch storage settings when the files require stage B.

## Out of the first build

- Card data and a live card processor.
- An external counseling or EHR integration.
- Multi-sample VCFs.
- Installing a plugin from the browser. A new service still needs its package on the worker image; config only turns it on.
- An AI tool that starts analyses or spends credits.

## Open points

- [x] Demo checkout, with no card data stored.
- [x] Account types `public` and `business`.
- [x] First phase input is VCF. First services are the DNA test report and variant interpretation.
- [x] Services and features are edited in the config file.
- [x] Admin levels are roles in that file, and users are added after deploy.
- [ ] Product name, if it should differ from “online reporting platform”.
- [ ] Confirm business credits sit on the organization.
- [ ] Confirm AI starts as report questions on variant interpretation, with a stub provider in the demo.
- [ ] Confirm genetic counseling stays an in-portal request for the first build.
