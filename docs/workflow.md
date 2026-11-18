# Standard Genetics Reporting — workflow (current)

Status: aligned with **partner web portal** + **customer app report delivery**.  
Diagram asset: `docs/workflow-overview.svg` / `.png` (overview of modules; this file is the delivery contract).

## Audience split

| Who | Channel | What they do |
|---|---|---|
| Business partners + internal staff | **This website** | Cases, VCF upload, start jobs, QC, counseling, AI |
| End customers | **Customer app** | Subscribe, open finished PDF when ready |
| Platform ops | Admin screens | Grant credits, orgs, users, reload config |

Self-serve **Buy runs** is not part of the public website journey (`features.checkout: off`). Partners receive credits via contract / admin grant.

## End-to-end flow

```mermaid
flowchart TB
  subgraph welcome [Welcome page]
    P[Partners: contact / sign in]
    C[Customers: app QR / store links]
  end

  subgraph partnerWeb [Partner web portal]
    Credit[Credits granted by admin or contract]
    Case[Create case + upload VCF]
    Start[Start science module]
    Review[Partner reviews HTML/PDF in portal]
  end

  subgraph platform [Platform]
    Queue[Job queue + workers]
    Science[scientific_modules / Docker]
    Store[Object storage: report.pdf + optional JSON]
  end

  subgraph app [Customer app]
    Notify[Report ready]
    Get[API: signed download]
    Open[Open PDF / cache on device]
  end

  P --> Credit
  Credit --> Case --> Start --> Queue --> Science --> Store
  Store --> Review
  Store --> Notify --> Get --> Open
  C -.-> Notify
```

## Report cost model

1. When the job **succeeds**, the module writes final artifacts **once** (`report.pdf`, optional structured JSON) into object storage.
2. Partners may view the same artifact in the portal (ops / support).
3. Customers open the artifact in the app via API + short-lived URL.
4. Opening a report later does **not** re-run science. Optional on-device cache avoids repeat downloads.

## Welcome configuration

Set in `config/platform.yaml` → `delivery`:

- `partner_contact_email` — mailto on Welcome  
- `consumer_app.landing_url` / `ios_url` / `android_url` — QR and store buttons  

Until app URLs are set, Welcome shows a QR placeholder.

## Related docs

- `docs/platform-plan.md` — platform architecture  
- `docs/team-working-plan.md` — team ownership  
- `scientific_modules/README.md` — science module contract  
