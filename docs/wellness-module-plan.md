# Wellness module plan (`dna_test`) — develop → review → dockerize → integrate

Status: planning. Complements `docs/workflow.md`, `docs/team-working-plan.md`, and `scientific_modules/_template/`.

**Upstream assumption:** VCF → genotype-json → gt-tsv may be provided by separate Dockers (docker-A / docker-B). This module’s contracted input remains **gt-tsv** (+ questionnaire / meta).  
**How A/B chain into the portal:** see `docs/wellness-pipeline-dockers-plan.md`.

**Source product:** `/home/wangqian/github/dna-wellness-portals` (Nutrition + Dietitian browser portals).

**Target service code:** `dna_test` (Wellness Genome Report) in `config/platform.yaml`.

---

## 0. Goals and non-goals

### Goals
1. One owner **productizes** the wellness logic so it is reviewable and testable offline.
2. A second person **reviews + tests** with fixed fixtures before any portal wiring.
3. Package as a **separate Docker image** that speaks the scientific module contract.
4. Thin bridge into the current portal (credits, jobs, storage, partner UI).
5. Emit **final PDF (+ optional JSON) once** for partner review and customer-app download.

### Non-goals (for this module)
- Building the VCF→gt-tsv parser (separate owner/module).
- Building the customer mobile app (separate track; only need a stable PDF/JSON artifact).
- Rewriting partner credits / auth / queue.

---

## 1. People and RACI (fill names)

| Role | Who | Responsibility |
|---|---|---|
| **Owner (Dev)** | S1 or S2 | Develop wellness science + rules + report artifacts |
| **Reviewer (QA)** | the other of S1/S2 | Peer review, fixture tests, go/no-go before dockerize |
| **Platform steward** | rotate (often S1 then S3) | Bridge plugin, `platform.yaml`, worker image pull, intake fields |
| **Frontend / report_ui** | S3 | Partner portal display of HTML/PDF; optional `report_ui/` polish |
| **Manager (M)** | Manager | Scope, timeline, accept demos, docker/prod go-live |

**Rule:** Owner does not mark `executor: pipeline` in prod. Reviewer + steward ACK first.

---

## 2. Target architecture (after Phase D)

```text
[Upstream] VCF → gt-tsv parser (other module/image)
                    ↓
Partner portal: case + gt-tsv staged (or VCF then chained job — later)
                    ↓
scientific_modules/dna_test  OR  docker run wellness-dna:tag
  input/sample.gt.tsv[.gz]
  meta.json          # case, panel, genome, questionnaire answers
  rules/*.yaml       # versioned engines (nutrition / diet)
                    ↓
  output/final/report.pdf
  output/final/report.html   (partner preview)
  output/final/report.json   (optional structured)
  output/manifest.json
                    ↓
Portal stores artifacts once → partner views in web; customer app downloads PDF
```

**Important design choice (decide in Phase A):**

| Option | Pros | Cons |
|---|---|---|
| **A. One service `dna_test`** produces nutrition + diet sections (or selectable via intake) | One credit, one job, one PDF | Larger module; shared completeness rules |
| **B. Two services** `dna_nutrition` / `dna_diet` sharing gt-tsv | Clear ownership per portal | Two credits; duplicate staging |

**Recommendation:** start with **Option A** (`dna_test`), intake flag `modules: [nutrition]`, `[diet]`, or both. Split later only if runtime/ownership forces it.

---

## 3. Phased plan

### Phase A — Freeze the contract (Owner + Reviewer + Steward, ~3–5 days)

**Deliverables**
1. Written input/output contract (short markdown in `scientific_modules/dna_test/README.md` once folder exists).
2. Fixture pack (synthetic, non-personal):
   - `fixtures/sample.gt.tsv` (minimal rows covering mapped traits)
   - `fixtures/questionnaire.complete.json`
   - `fixtures/questionnaire.incomplete.json`
   - `fixtures/meta.example.json`
3. Decision: Option A vs B; which YAML engines ship (nutrition / diet / both).
4. Completeness rules draft:
   - required genotype trait IDs (or allow “unknown” with fail/warn policy)
   - required questionnaire fields
   - fail job if incomplete when `strict: true`

**Acceptance**
- [ ] Reviewer can open fixtures and understand expected report sections without asking Owner.
- [ ] Steward confirms contract fits `meta.json` + `input/` + `manifest.json` (even if input is gt-tsv, not VCF).

**Note on portal template today:** template assumes VCF in `input/`. For wellness, either:
- extend validation to `input/sample.gt.tsv` + `validation.json`, or
- keep a dummy/pass-through VCF slot unused and put gt-tsv as the real input under `input/` with documented names.

**Prefer:** document `input/sample.gt.tsv` (or `.tsv.gz`) as the module input; platform steward adapts staging when integrating (Phase D). Upstream VCF jobs remain a separate service.

---

### Phase B — Develop the wellness product (Owner only, longest phase)

Work **outside** the live portal first. Suggested workspace:

```text
scientific_modules/dna_test/     # create from _template early, even if not bridged
  README.md
  module.yaml
  schemas/                       # meta + questionnaire + manifest
  rules/
    nutrition-engine.yaml        # extracted from portal DEFAULT_YAML
    diet-engine.yaml             # extracted from diet portal
  keys/
    gtx_nutrition_keys.tsv       # extracted from embedded #gtxKeys
    gtx_diet_keys.tsv
  src/
    run.py                       # CLI dry-run: gt-tsv + meta → report
    completeness.py
    engine_*.py or call into ported JS later
  report_ui/                     # optional; can start as static HTML templates
  fixtures/
  tests/
  bridge/PLUGIN.md
```

**Owner workstreams (order)**

| # | Workstream | Done when |
|---|---|---|
| B1 | Extract **YAML engines** + **key TSVs** from `dna-wellness-portals` into versioned files | Files load without the HTML monolith |
| B2 | CLI path: `gt-tsv + questionnaire + yaml → trait table + plan model (JSON)` | Golden JSON for fixture sample |
| B3 | Completeness checker (genetics + questionnaire) | Incomplete fixture fails with clear message |
| B4 | Report render: HTML + **PDF** (server-side, once) | Fixture produces stable PDF |
| B5 | Optional: keep browser portals as **preview tools** only under `report_ui/` or sibling demo | Demo still works offline |
| B6 | Document how to update YAML (version bump, changelog, id stability) | Reviewer can edit a rule safely |

**Do not yet:** register in `platform.yaml` with `executor: pipeline`, or depend on portal credits.

**Local dry-run (target)**
```bash
cd scientific_modules/dna_test
python src/run.py --work-root /tmp/ors-work --task-id demo-wellness \
  --meta fixtures/meta.example.json \
  --gt-tsv fixtures/sample.gt.tsv
# writes output/manifest.json + output/final/report.pdf
```

**Acceptance (Owner self-check before handoff)**
- [ ] Nutrition and/or diet paths covered per Phase A decision.
- [ ] YAML change changes report without code edit.
- [ ] Incomplete questionnaire fails closed.
- [ ] No personal genotype files in git.

---

### Phase C — Peer review and test (Reviewer, ~1–2 weeks overlapping end of B)

**Reviewer checklist**

| Area | Checks |
|---|---|
| Contract | Input names, genome/panel fields in meta, task_id unused incorrectly |
| Science | Trait mapping from gt-tsv keys; missing loci behavior |
| Completeness | Incomplete / empty / multi-sample-ish edge cases |
| YAML | Edit one threshold → report changes; invalid YAML fails clearly |
| Reports | HTML readable; PDF opens; sections match product wording |
| Privacy | No real customer gt-tsv in repo or screenshots with PII |
| Cost | Runtime on fixture; PDF size sane |
| Ops | Clear `error_message` text for partner support |

**Test protocol**
1. Run Owner’s CLI dry-run on fixtures (must pass).
2. Mutate questionnaire → expect fail.
3. Mutate YAML → expect wording/threshold change.
4. Optional: Reviewer brings a second synthetic gt-tsv.
5. File findings in PR / short test note; Owner fixes; Reviewer re-runs.

**Go / no-go gate (M + Reviewer)**
- [ ] Reviewer ACK written.
- [ ] No open P0/P1 findings.
- [ ] Fixture golden outputs committed or stored as test artifacts.

**Only after this gate:** start Dockerization (Phase D).

---

### Phase D — Dockerize as a separate module (Owner + Steward, ~3–7 days)

**Image contract**
```bash
docker build --network=host -t wellness-dna:dev .
# run
docker run --rm \
  -v "$WORK/$TASK_ID:/work/$TASK_ID" \
  wellness-dna:dev \
  --work-root /work --task-id "$TASK_ID"
```

Inside the container:
- Read `/work/$TASK_ID/meta.json` and `/work/$TASK_ID/input/sample.gt.tsv`
- Write `/work/$TASK_ID/output/manifest.json` and finals
- Exit non-zero on failure; manifest `status: failed` + `error_message`

**Dockerfile expectations**
- Pin Python (or Node if engine stays JS) + PDF deps
- Copy `rules/`, `keys/`, `src/`
- No network required at **runtime** (chains/rules baked in)
- Build may need `--network=host` on this server

**Acceptance**
- [ ] Same fixtures via Docker produce same PDF/JSON as CLI (bit-identical or approved diff).
- [ ] Image tagged `wellness-dna:<version>`; version recorded in `module.yaml`.
- [ ] README: build/run/tag/publish steps.

---

### Phase E — Fit into current portal system (Steward + Owner, ~1–2 weeks)

| Step | Owner | Work |
|---|---|---|
| E1 | Steward | `backend/plugins/dna_test.py` with `pipeline_ready=True`; use `module_bridge` or docker-run helper |
| E2 | Steward | Stage **gt-tsv** into task `input/` (from upload or from upstream job artifact) |
| E3 | Steward | Intake fields for questionnaire (or multi-step: run genetics first, then complete quiz — product choice) |
| E4 | Steward | `platform.yaml`: `dna_test` → `executor: pipeline`, short pool; keep checkout off |
| E5 | Owner | Confirm manifest artifact ids (`report_html`, `report_pdf`, optional `report_json`) |
| E6 | S3 | Partner job page shows PDF/HTML; customer-app delivery remains “download stored PDF” |
| E7 | Reviewer | End-to-end: grant credit → upload gt-tsv (or chained) → job succeeds → open PDF |

**Questionnaire UX options (pick one in E3)**

| Option | When |
|---|---|
| **All-in-one job** | Questionnaire collected in portal before Start; completeness in module |
| **Two-step** | Job1 genetics-only intermediate; Job2 final after quiz | Stronger completeness; more platform work |

**Recommendation:** Phase E ships **all-in-one** first; two-step later if partners need genetics preview before lifestyle.

**Production gate**
- [ ] Reviewer E2E ACK on demo stack.
- [ ] M approves enabling `executor: pipeline` for non-stub users.
- [ ] Rollback plan: set `executor: stub` or disable service in yaml + reload.

---

## 4. Suggested timeline (calendar guide)

| Phase | Calendar | Parallelism |
|---|---|---|
| A Contract + fixtures | Week 1 | Owner + Reviewer workshop |
| B Develop | Weeks 1–4 | Owner; Reviewer prepares tests |
| C Review/test | Week 4–5 | Reviewer blocks dockerize |
| D Dockerize | Week 5–6 | Owner; Steward advises |
| E Portal integrate | Week 6–7 | Steward + Owner; S3 UI; Reviewer E2E |

Adjust for part-time BIX load; M tracks CSV in `docs/team-working-plan.csv`.

---

## 5. Definition of done (whole initiative)

1. `scientific_modules/dna_test` exists with schemas, rules, keys, fixtures, tests.
2. Peer-reviewed CLI + Docker path both produce `report.pdf` from gt-tsv + meta.
3. Portal job with `executor: pipeline` publishes PDF/HTML to storage.
4. Welcome/partner flow unchanged: no consumer web buy; PDF ready for app download.
5. YAML update procedure documented; version bumped on rule changes.
6. VCF→gt-tsv remains a separate, named dependency (doc link only until that module is ready).

---

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Monolithic HTML hard to port | Extract YAML/keys first; keep HTML as preview until JSON→PDF works |
| Completeness gaps | Schema + fail-closed in `run.py` before PDF |
| Engine drift (browser vs server) | Single YAML source; golden fixture tests in CI |
| gt-tsv schema unclear | Phase A fixture is the schema; parser team must match it |
| Docker build network on this host | `docker build --network=host` |
| Scope creep (app + VCF parser) | Keep out of Owner B/C; separate tickets |

---

## 7. Immediate next actions (this week)

1. Assign **Owner** and **Reviewer** names for `dna_test`.
2. Hold 1-hour Phase A workshop: Option A vs B; completeness policy; fixture columns for gt-tsv.
3. Owner creates `scientific_modules/dna_test/` from `_template` and copies out YAML + keys from `dna-wellness-portals`.
4. Steward notes platform gap: staging **gt-tsv** (not only VCF) for this service.
5. M adds rows to `docs/team-working-plan.csv` for phases A–E.
