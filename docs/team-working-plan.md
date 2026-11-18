# Team working plan — Standard Genetics Reporting

Status: draft for the team + manager. Complements `docs/platform-plan.md` (product/architecture) and `docs/codebase-inventory.md` (paths).

**Spreadsheet tracker:** [`docs/team-working-plan.csv`](team-working-plan.csv) — columns for L1/L2 tasks, owner, **BIX vs IT**, dates, status, links, remarks. Hard platform/prod items are tagged **IT** so eng can own them while BIX keeps them on the roadmap.

Team size: **3 bioinformaticians** (including you) + **1 manager (supervisor, not day-to-day coder)**.

Default focus of the three: **scientific modules (plugins)**. Platform (API contracts, DB, storage, queues, portal) is kept thin and owned by a rotating steward so science work is not blocked—and so three people do not invent three different backends.

---

## 1. People and roles

Fill names in the table; keep codes stable in discussion.

| Code | Person | Primary hat | Typical time split (guide) |
|---|---|---|---|
| **M** | Manager (4th) | Priorities, risk, go/no-go, stakeholder updates | Supervision only |
| **S1** | _(you / lead science)_ | Own scientific module + design steward for plugin API | ~70% science / ~20% contracts / ~10% review |
| **S2** | _(name)_ | Own scientific module + peer review S1 | ~80% science / ~20% review+comments |
| **S3** | _(name)_ | Own scientific module + **portal (frontend) lead** | ~50% science / ~40% frontend / ~10% review |

**Why S3 also owns frontend:** with three bioinformaticians and no dedicated FE engineer, one person must own the React portal so UI work has a single driver. S1/S2 **comment on UX and scientific wording**, not rewrite the UI in parallel.

**Manager (M) does:** approve phase goals, unblock vendors/infra, accept demos, arbitrate scope cuts. **Does not:** merge conflicting plugin APIs or rewrite pipelines day-to-day.

---

## 2. Scientific module ownership + peer review

Current services in config (extend when a third module is named):

| Module (`service` code) | Owner | Peer reviewer | Worker pool |
|---|---|---|---|
| `dna_test` (Wellness Genome Report) | S1 or S2 _(assign)_ | the other of S1/S2 | `short` |
| `variant_interpretation` (Hereditary Cancer & Carrier) | S1 or S2 _(assign)_ | the other of S1/S2 | `long` |
| _Third scientific module (TBD)_ | S3 _(or rotate)_ | S1 | TBD in `workers.pools` |

**Rules**

1. **One owner per module.** Owner copies `scientific_modules/_template/` to `scientific_modules/<service_code>/`, implements the pipeline there, adds a thin bridge under `backend/plugins/`, a config block under `services:` in `config/platform.yaml`, and scientific acceptance tests.
2. **Peer review is mandatory** before `executor: pipeline` is enabled in demo/prod. Reviewer checks: input assumptions, genome/panel handling, report sections, failure modes, runtime/cost, and that the plugin only uses the shared `JobContext` / plugin base API.
3. **No cross-cutting shortcuts.** Plugins do not open the DB, touch credits, or talk to the browser. They read `JobContext` + object storage keys and return report artifacts (`html` / `pdf` or agreed kinds).
4. **Same design for every module** — see §4 (plugin contract). S1 is **design steward**: any change to `plugins/base.py` or job context needs S1 proposal + M awareness + both peer owners ACK.

---

## 3. How to allocate backend / DB / storage / queues

Workload reality for this repo:

| Area | Current state | Ongoing effort | Who should own it |
|---|---|---|---|
| **Plugin API / job context** | Exists (`backend/plugins/base.py`, `platform_core/jobs.py`) | Low if frozen; medium if you extend context | **S1 (design steward)** |
| **Postgres schema / credits / cases** | Exists; ad-hoc column patches | Spikes when Sample library / migrations land | **Platform steward (rotate)** — one person at a time |
| **Object storage** | Local bind mount; MinIO/S3 ready in config | Medium when switching to S3 + multipart/resumable | **Platform steward** (+ M for infra accounts) |
| **Job queues / workers** | Postgres `SKIP LOCKED` + `short`/`long` pools | Low day-to-day; tune concurrency in yaml | **Platform steward** (yaml + Compose); science owners only declare which pool |
| **HTTP API / auth / admin** | Exists | Low unless new resources (Samples) | **Platform steward** implements; science owners specify fields needed |
| **Frontend portal** | Exists (`frontend/`, `inputAttach/`) | Medium for Samples page / upload UX | **S3 lead**; S1/S2 comment |

### Recommendation (do this)

**Do not split DB / storage / queue evenly across three people.** That creates conflicting schemas and upload paths.

Instead:

1. Nominate a **Platform steward for each phase** (default: start with **S1**, then rotate to **S3** when Samples/FE-heavy work dominates, or to **S2** if S1 is deep in a pipeline).
2. Cap platform work at **~20–30% of that person’s week** unless M explicitly expands a platform phase.
3. Science owners open **short “platform request” notes** (needed JobContext fields, input metadata, report download needs). Steward implements once for all modules.
4. **Queues:** science only chooses `short` vs `long` (or asks for a new pool in yaml). No custom brokers until M approves a later phase.
5. **Storage:** stay on current local path for demo; steward owns the later S3/resumable project as a dedicated phase (not interleaved into every plugin PR).

If platform spikes (Sample library + resumable upload) exceed ~1 FTE-month, M should either (a) extend the phase timeline, or (b) bring temporary platform help—**do not** pull all three off science.

---

## 4. Shared design rules (everyone follows)

### Plugin / science

- Live under `backend/plugins/<module>.py` (or package) and register in `backend/plugins/registry.py`.
- Declare intake only via `intake_fields` on the plugin class.
- Honor `input_kinds` metadata already on the VCF (`genome_build`, `panel`); do not invent a second metadata channel.
- `executor: stub` for CI/demo; flip to `pipeline` only after peer review + manager demo sign-off.
- Fail with clear `PlatformError`-style messages; never leave credits held without a terminal job state (platform already hold/capture/release—don’t bypass).

### Config

- New service = yaml block + plugin + pool mapping + reload. Stable `code` forever.
- Feature flags and concurrency live in `config/platform.yaml`, not hardcoded.

### API / portal

- No ad-hoc endpoints per science module for “start analysis.” Use existing case → attach input → `POST /jobs`.
- New user-visible copy goes through S3’s portal PR; science owners comment on accuracy.
- Frontend attach logic stays in `frontend/src/inputAttach/` (adapters), not copied into each page.

### Git / review

- Branch per module or platform request; small PRs.
- Science PR: owner + peer reviewer approve; steward reviews only if touching shared base/API.
- Platform PR: steward + one science owner approve; M informed if it changes prod deploy or data model.

### Definition of Done (scientific module)

- [ ] Stub path green in `pytest`
- [ ] Pipeline path runs on agreed demo VCF(s) for allowed genome/panel matrix
- [ ] Report shows sample, genome, panel, and scientific sections agreed with peer
- [ ] yaml catalog entry + worker pool + estimated_minutes set
- [ ] Peer review recorded; M saw a demo
- [ ] Clinical banner still on until M says validated

---

## 5. Phased delivery (under M supervision)

Rough order; M sets calendar dates.

### Phase A — Stabilize & ship stub→one real pipeline (now → first demo gate)

| Work | Owner | Support |
|---|---|---|
| Freeze plugin contract; document JobContext fields | S1 | S2/S3 ACK |
| First real `pipeline` for one service (pick with M) | Module owner | Peer review |
| Portal polish / copy for that service | S3 | S1/S2 comments |
| Pool concurrency for demo host | Steward | M approve numbers |
| Acceptance demo | M | All |

### Phase B — Second module pipeline + shared QC

| Work | Owner | Support |
|---|---|---|
| Second service `pipeline` | Its owner | Peer |
| Shared VCF QC notes (build/panel expectations) | S1 | Both |
| Frontend report/AI wording | S3 | Owners comment |

### Phase C — Sample library (product) — after A/B stable

| Work | Owner | Support |
|---|---|---|
| Data model Sample → DataFile; API | Platform steward | S1 design review |
| Samples page UI | S3 | S1/S2 UX/science comments |
| Start-run picks library file | S3 + steward | Module owners verify |

### Phase D — Upload maturity (resumable / large VCF)

| Work | Owner | Support |
|---|---|---|
| Multipart or TUS-style resume; leave/reload recovery | Platform steward | S3 UI; M infra |
| S3/MinIO cutover if required | Steward + M | — |

### Phase E — Partner / checkout / clinical ops (later)

Only when M prioritizes commercial or validated clinical path. Science owners stay on modules unless needed for counseling content.

---

## 6. Cadence (manager-supervised)

| Ritual | Cadence | Who |
|---|---|---|
| Stand-up (blockers only) | 2–3× / week, 15 min | S1–S3; M optional |
| Science demo | End of each module milestone | Owner shows; peer + M |
| Design steward hour | Weekly | S1 (+ steward if different): API/config changes |
| Portal review | Per FE PR | S3 author; S1/S2 comment within 2 working days |
| Phase gate | End of phase | M go / revise / cut scope |

---

## 7. Immediate assignment checklist (fill in kickoff)

1. Names for S1 / S2 / S3 / M: ________
2. Owner of `dna_test`: ________ Peer: ________
3. Owner of `variant_interpretation`: ________ Peer: ________
4. Third module (if any) name + owner: ________
5. Phase A platform steward: ________ (recommend S1)
6. Phase A first pipeline service (M chooses): ________
7. Demo date for Phase A gate: ________

---

## 8. One-page org picture

```text
                    Manager (M)
                   priorities / gates
                         |
         +---------------+---------------+
         |               |               |
        S1              S2              S3
   science +         science +      science +
   plugin API        peer review    frontend lead
   steward           peer review    portal comments from S1/S2
         \             |             /
          \            |            /
           Platform steward (one of S1–S3, per phase)
           DB · storage · queues · shared API
```

**Bottom line for allocation:** put almost all capacity into **three scientific modules with cross-review**; give **one named steward** the DB/storage/queue/API spine; give **one named person** the frontend; keep the manager on **gates and scope**, not merge conflicts.
