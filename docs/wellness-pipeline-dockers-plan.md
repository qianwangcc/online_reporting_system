# Plan: docker-A + docker-B + wellness portal in the current system

Status: **planning only** (no implementation yet).  
Related: `docs/wellness-module-plan.md`, `docs/workflow.md`, `scientific_modules/_template/`.

## 1. Pieces you already have / will have

| Piece | Role | I/O |
|---|---|---|
| **docker-A** | Convert VCF → genotype JSON | `sample.vcf[.gz]` → `genotype.json` |
| **docker-B** | Convert genotype JSON → gt-tsv | `genotype.json` → `sample.gt.tsv` |
| **Wellness** (today: browser portals; later: `dna_test` module/image) | gt-tsv + questionnaire + YAML → report | `sample.gt.tsv` + `meta.json` → `report.pdf` / HTML / JSON |
| **Portal** | Credits, upload, queue, storage, partner UI | Orchestrates; does not reimplement science |

```text
VCF  --A-->  genotype.json  --B-->  gt-tsv  --Wellness-->  report.pdf
```

---

## 2. Design principle

Keep **A, B, and Wellness as separate Docker images** (versioned, reusable).  
The **platform** decides how they are chained—not by rewriting A/B into Python.

Each runnable unit that partners start should still obey the scientific module contract when exposed as a service:

```text
{work_root}/{task_id}/
  meta.json
  input/          # staged by bridge
  work/           # scratch (A/B intermediates OK here)
  output/
    final/
    intermediate/
    manifest.json
```

---

## 3. Integration options (choose one primary)

### Option 1 — **Composite wellness job** (recommended for partner UX)

**One portal service:** `dna_test`  
**One credit / one Start click.**  
Inside `dna_test` entrypoint (or a thin orchestrator image):

1. Stage case VCF into `input/sample.vcf[.gz]`
2. `docker run` **A** → write `work/genotype.json` (or `output/intermediate/`)
3. `docker run` **B** → write `input/sample.gt.tsv` or `work/sample.gt.tsv`
4. Run wellness engine → `output/final/report.pdf` (+ HTML/JSON)
5. Write `manifest.json` listing intermediates + finals

```mermaid
flowchart LR
  Portal[Partner Start dna_test] --> Bridge[Bridge stages VCF + meta]
  Bridge --> A[docker-A]
  A --> B[docker-B]
  B --> W[Wellness PDF]
  W --> Store[Object storage]
  Store --> PartnerUI[Partner report view]
  Store --> App[Customer app PDF]
```

| Pros | Cons |
|---|---|
| Matches “one wellness product” | Need Docker-in-Docker or sibling `docker.sock` / pre-pulled images on worker |
| A/B remain swappable by tag | Harder to sell A or B alone without wrapping |
| Intermediates visible for QC | Longer single job; retry = re-run whole chain unless you add checkpoints |

**Best when:** partners should not think about genotype JSON / gt-tsv.

---

### Option 2 — **Two prep services + wellness service** (max reuse / clarity)

| Service code | Image | Input | Output |
|---|---|---|---|
| `genotype_json` (name TBD) | docker-A | VCF | `genotype.json` |
| `gt_tsv` (name TBD) | docker-B | genotype.json | `sample.gt.tsv` |
| `dna_test` | wellness | gt-tsv + questionnaire | report.pdf |

Partner (or a later pipeline UI) runs them in order. Each has its own credit/job/manifest.

| Pros | Cons |
|---|---|
| Clean ownership; retry one step | Three clicks unless you add auto-chain |
| A reusable for other products | Needs artifact handoff between jobs (platform work) |
| Easy peer review per image | More catalog noise |

**Best when:** A/B are shared by several downstream modules (not only wellness).

---

### Option 3 — **Prep bundle + wellness** (middle path)

| Service | Does |
|---|---|
| `vcf_to_gt_tsv` | Orchestrates **A then B** only; publishes `sample.gt.tsv` (+ optional genotype.json) |
| `dna_test` | Wellness only (gt-tsv in → PDF out) |

| Pros | Cons |
|---|---|
| Wellness stays pure (matches current wellness plan) | Two partner steps (or auto-chain later) |
| A/B versioned behind one prep image/tag | Prep module is a thin wrapper you must maintain |

**Best when:** you want wellness review (Phase B/C) on **gt-tsv fixtures** without Docker-A/B, then plug prep later.

---

## 4. Recommendation for *this* system

**Near term (aligns with `wellness-module-plan.md`):**

1. Develop/review **Wellness** against **gt-tsv fixtures** (no A/B required).
2. Wrap **A+B** as **`vcf_to_gt_tsv`** (Option 3) *or* call A then B inside the wellness orchestrator (Option 1).
3. Prefer **Option 3** if A/B owners ≠ wellness owner; prefer **Option 1** if one “Wellness Genome Report” button is the only product surface.

**Later:** optional auto-chain in portal (“Start wellness” enqueues prep job then wellness job when prep succeeds)—platform feature, not inside science images.

**Do not** merge A and B source into the wellness HTML/JS. Keep images separate; only orchestrate.

---

## 5. How the portal talks to Docker images

Workers today run Python plugins. For A/B/wellness images:

```text
Job claimed by worker-short
  → plugin.execute_pipeline
  → stage inputs into module work dir
  → docker run --rm -v work_dir:/work IMAGE ...
  → read manifest / known output paths
  → put report bytes in object storage
```

**Worker requirements**
- Docker CLI available to worker container **or** run workers on host network with socket mount (`/var/run/docker.sock`) **or** use a job backend that starts sibling containers (K8s Job later).
- Images pre-pulled: `docker-A:tag`, `docker-B:tag`, `wellness-dna:tag`.
- Build on this host: `docker build --network=host ...` (bridge DNS broken).

**Config sketch (`platform.yaml` / `module.yaml`)**
```yaml
# conceptual — exact schema TBD at implement time
image: wellness-dna:1.2.0
upstream_images:
  genotype_json: registry/docker-a:1.0.0
  gt_tsv: registry/docker-b:1.0.0
```

---

## 6. Artifact contract (freeze early)

| Stage | Path (suggested) | Producer | Consumer |
|---|---|---|---|
| VCF | `input/sample.vcf[.gz]` | Portal upload | docker-A |
| Genotype JSON | `output/intermediate/genotype.json` | docker-A | docker-B |
| gt-tsv | `output/intermediate/sample.gt.tsv` or `input/sample.gt.tsv` for wellness-only runs | docker-B | Wellness |
| Questionnaire | `meta.json → intake` / `input/questionnaire.json` | Portal | Wellness |
| Report | `output/final/report.pdf` (+ `.html`, optional `.json`) | Wellness | Portal + app |

**Validation gates**
- After A: JSON schema / required keys present  
- After B: gt-tsv header + min rows / trait coverage  
- Before wellness PDF: completeness (genetics + questionnaire) per wellness plan  

Fail the job with a clear `error_message` at the first broken gate.

---

## 7. Involving the wellness *portal* (browser UI)

The existing `dna-wellness-portals` HTML is **not** docker-A/B. Roles:

| Phase | Wellness browser portals | Docker A/B | `dna_test` |
|---|---|---|---|
| Develop | Owner uses portals / extracted YAML on **gt-tsv** | Optional | CLI on fixtures |
| Integrate | Become `report_ui/` preview **or** retire in favor of server PDF | Produce gt-tsv | Official PDF for partners/app |
| Prod | Partners don’t upload gt-tsv by hand | Run in chain | Single customer-facing report |

**Product rule:** end customers never open the HTML portals; they get **stored PDF** via app. Partners may see HTML preview in the reporting portal.

---

## 8. Phased delivery (with A/B included)

| Phase | Focus | Exit criteria |
|---|---|---|
| **P0** | Freeze schemas: `genotype.json`, `gt-tsv` columns, wellness meta | Written examples + fixtures |
| **P1** | Wellness module on **gt-tsv only** (existing wellness plan B→C) | Peer-reviewed PDF from fixtures |
| **P2** | Wrap docker-A and docker-B with thin module wrappers *or* document CLI I/O paths | A alone and B alone runnable with staged folders |
| **P3** | Choose Option 1 or 3; implement orchestrator | One demo: VCF → PDF on worker |
| **P4** | Portal bridge + credits + manifest publish | Partner E2E on demo stack |
| **P5** | Hardening: image tags in config, pull on deploy, retention of intermediates | Prod checklist |

Parallel ownership example:
- Person A owns **docker-A** contract + image  
- Person B owns **docker-B** contract + image  
- Person W owns **wellness** (gt-tsv → PDF)  
- Steward owns **orchestrator + portal bridge**

---

## 9. Credit / catalog implications

| Approach | What partner buys |
|---|---|
| Option 1 composite | 1× `dna_test` credit |
| Option 3 prep + wellness | 1× `vcf_to_gt_tsv` + 1× `dna_test` (or bundle pricing later) |
| Option 2 three services | 3 credits unless bundled |

Keep `checkout: off`; admin grants the relevant service codes.

---

## 10. Decisions to make before implementation

1. **Option 1 vs 3** (composite wellness vs prep module + wellness)?  
2. Exact **filenames/schemas** for genotype.json and gt-tsv (owners of A/B publish examples).  
3. Worker strategy: **docker.sock** vs build A/B logic into one image vs K8s later.  
4. Questionnaire: all-in-one job vs two-step after gt-tsv ready.  
5. Are intermediate genotype.json / gt-tsv **display: true** for partners?

---

## 11. Summary

- **A and B stay separate Dockers**; wellness stays the report stage.  
- **Recommended path:** P1 wellness on gt-tsv → P2 wrap A/B → P3 orchestrate (Option **3** for clean ownership, or Option **1** for one-button UX) → P4 portal.  
- Portal only **stages inputs, runs containers, stores PDF once**; wellness HTML portals are review/UI aids, not the production customer path.

When these five decisions are answered, implementation can start with P0 schema freeze + fixture pack shared by A, B, and wellness owners.
