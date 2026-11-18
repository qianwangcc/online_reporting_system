import { FormEvent, ReactNode, useEffect, useMemo, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";

function navLinkClass(active: boolean): string {
  return active ? "nav-link active" : "nav-link";
}

function pathMatches(pathname: string, target: string): boolean {
  if (target === "/") {
    return (
      pathname === "/" ||
      pathname.startsWith("/cases") ||
      pathname.startsWith("/jobs") ||
      pathname.startsWith("/buy")
    );
  }
  if (target === "/admin") return pathname === "/admin" || pathname.startsWith("/admin/");
  return pathname === target;
}
import {
  ApiError,
  Balance,
  CaseRecord,
  IntakeField,
  JobRecord,
  Me,
  Service,
  api,
  can,
} from "./api";
import { InputAttachPanel, adapterForInput, useInputAttachment } from "./inputAttach";

function text(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

export function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  async function refresh() {
    try {
      setMe(await api<Me>("/api/auth/me"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setMe(null);
    } finally {
      setReady(true);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  if (!ready) return <main className="shell">Loading…</main>;

  return (
    <Routes>
      <Route path="/login" element={<Login onDone={setMe} />} />
      <Route path="/register" element={<Register onDone={setMe} />} />
      {!me && <Route path="/welcome" element={<Welcome me={null} />} />}
      <Route
        path="*"
        element={
          me ? (
            <Shell me={me} onLogout={() => setMe(null)}>
              <Routes>
                <Route path="/welcome" element={<Welcome me={me} embedded />} />
                <Route path="/" element={<Home me={me} />} />
                <Route path="/buy" element={<Navigate to="/" replace />} />
                <Route path="/cases/new" element={<Navigate to="/" replace />} />
                <Route path="/cases/:caseId" element={<Navigate to="/" replace />} />
                <Route path="/jobs/:jobId" element={<JobPage me={me} />} />
                <Route path="/admin" element={<Admin me={me} />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Shell>
          ) : (
            <Navigate to="/welcome" replace />
          )
        }
      />
    </Routes>
  );
}

function AppNav({ me, onLogout }: { me: Me | null; onLogout?: () => void }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  async function logout() {
    await api("/api/auth/logout", { method: "POST" });
    onLogout?.();
    navigate("/welcome");
  }
  return (
    <nav aria-label="Primary">
      <Link
        to="/welcome"
        className={navLinkClass(pathMatches(pathname, "/welcome"))}
        aria-current={pathMatches(pathname, "/welcome") ? "page" : undefined}
      >
        Welcome
      </Link>
      {me ? (
        <>
          <Link
            to="/"
            className={navLinkClass(pathMatches(pathname, "/"))}
            aria-current={pathMatches(pathname, "/") ? "page" : undefined}
          >
            My services
          </Link>
          {(can(me, "users.read") || can(me, "jobs.read_all")) && (
            <Link
              to="/admin"
              className={navLinkClass(pathMatches(pathname, "/admin"))}
              aria-current={pathMatches(pathname, "/admin") ? "page" : undefined}
            >
              Admin
            </Link>
          )}
          <button className="secondary" onClick={logout} type="button">
            Sign out
          </button>
        </>
      ) : (
        <>
          <Link
            to="/login"
            className={navLinkClass(pathMatches(pathname, "/login"))}
            aria-current={pathMatches(pathname, "/login") ? "page" : undefined}
          >
            Sign in
          </Link>
          <Link
            to="/register"
            className={pathMatches(pathname, "/register") ? "button nav-link active" : "button"}
            aria-current={pathMatches(pathname, "/register") ? "page" : undefined}
          >
            Create account
          </Link>
        </>
      )}
    </nav>
  );
}

function TopBar({
  subtitle,
  me,
  onLogout,
}: {
  subtitle: string;
  me: Me | null;
  onLogout?: () => void;
}) {
  return (
    <header className="top">
      <div>
        <h1>Standard Genetics Reporting</h1>
        <p>{subtitle}</p>
      </div>
      <AppNav me={me} onLogout={onLogout} />
    </header>
  );
}

function Shell({ me, onLogout, children }: { me: Me; onLogout: () => void; children: ReactNode }) {
  const subtitle = `${me.email}${me.organization ? ` · ${me.organization.name}` : ""}`;
  return (
    <div className="shell">
      <TopBar subtitle={subtitle} me={me} onLogout={onLogout} />
      {children}
    </div>
  );
}

type PublicService = {
  code: string;
  display_name: string;
  description: string;
  price: number;
  estimated_minutes: number;
  ai: boolean;
  actions: string[];
};

type PublicDelivery = {
  partner_contact_email: string;
  partner_contact_note: string;
  consumer_app: {
    label: string;
    landing_url: string;
    ios_url: string;
    android_url: string;
  };
  checkout: string;
};

function qrImageUrl(data: string) {
  return `https://api.qrserver.com/v1/create-qr-code/?size=168x168&margin=8&data=${encodeURIComponent(data)}`;
}

function Welcome({ me, embedded = false }: { me: Me | null; embedded?: boolean }) {
  const [services, setServices] = useState<PublicService[]>([]);
  const [delivery, setDelivery] = useState<PublicDelivery | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ product_name: string; tagline: string; services: PublicService[]; delivery?: PublicDelivery }>(
      "/api/public/catalog",
    )
      .then((body) => {
        setServices(body.services);
        setDelivery(body.delivery || null);
      })
      .catch((err) => setError(text(err)));
  }, []);

  const app = delivery?.consumer_app;
  const appLink = (app?.landing_url || app?.ios_url || app?.android_url || "").trim();
  const partnerEmail = (delivery?.partner_contact_email || "").trim();
  const primaryCta = me ? (
    <Link className="button welcome-cta" to="/">
      Open partner workspace
    </Link>
  ) : (
    <a className="button welcome-cta" href="#partners">
      Partner with us
    </a>
  );
  const secondaryCta = me ? (
    <a className="welcome-cta-secondary" href="#customers">
      Customer app
    </a>
  ) : (
    <Link className="welcome-cta-secondary" to="/login">
      Partner sign in
    </Link>
  );

  const body = (
    <>
      <section className="welcome-hero" aria-labelledby="welcome-heading">
        <div className="welcome-hero-inner">
          <p className="welcome-brand">Standard Genetics Reporting</p>
          <h1 id="welcome-heading">Partner portal for analysis. App for customer reports.</h1>
          <p className="welcome-lead">
            Business partners and staff run VCF analyses here. End customers open the finished PDF in
            the app—no web buy flow for consumers.
          </p>
          <div className="welcome-actions">
            {primaryCta}
            {secondaryCta}
          </div>
        </div>
      </section>

      <section id="partners" className="welcome-section" aria-labelledby="partners-heading">
        <h2 id="partners-heading">For business partners</h2>
        <p className="welcome-section-lead">
          {delivery?.partner_contact_note ||
            "Reach out to collaborate. We enable portal access and credits for your team."}
        </p>
        <div className="welcome-audience">
          <ol className="welcome-steps">
            <li>
              <span className="welcome-step-index">1</span>
              <div>
                <h3>Collaborate</h3>
                <p>Contact our team for onboarding, contracts, and organization accounts.</p>
              </div>
            </li>
            <li>
              <span className="welcome-step-index">2</span>
              <div>
                <h3>Run analyses</h3>
                <p>Upload VCFs, start science modules, review QC and reports in this portal.</p>
              </div>
            </li>
            <li>
              <span className="welcome-step-index">3</span>
              <div>
                <h3>Deliver to customers</h3>
                <p>Finished PDF/JSON is stored once; customers open it in the app.</p>
              </div>
            </li>
          </ol>
          <div className="welcome-audience-actions">
            {partnerEmail ? (
              <a className="button" href={`mailto:${partnerEmail}?subject=Partnership%20inquiry`}>
                Email {partnerEmail}
              </a>
            ) : (
              <p className="muted">Partner contact email will appear here when configured.</p>
            )}
            {me ? (
              <Link className="button secondary" to="/">
                Open My services
              </Link>
            ) : (
              <Link className="button secondary" to="/login">
                Partner sign in
              </Link>
            )}
          </div>
        </div>
      </section>

      <section id="customers" className="welcome-section" aria-labelledby="customers-heading">
        <h2 id="customers-heading">For end customers</h2>
        <p className="welcome-section-lead">
          Download the app, subscribe there, and open your report when analysis is ready. This website
          is not the customer report storefront.
        </p>
        <div className="welcome-customer">
          <div className="welcome-qr" aria-label="App download QR code">
            {appLink ? (
              <img src={qrImageUrl(appLink)} width={168} height={168} alt="Scan to open the customer app" />
            ) : (
              <div className="welcome-qr-placeholder">
                <span>QR</span>
                <small>App link pending</small>
              </div>
            )}
          </div>
          <div className="welcome-customer-copy">
            <h3>{app?.label || "Customer app"}</h3>
            <p>
              When your report is ready, the app downloads the finished PDF from storage. Science is
              not re-run just to display the report.
            </p>
            <div className="welcome-audience-actions">
              {app?.ios_url ? (
                <a className="button" href={app.ios_url} target="_blank" rel="noreferrer">
                  App Store
                </a>
              ) : null}
              {app?.android_url ? (
                <a className="button" href={app.android_url} target="_blank" rel="noreferrer">
                  Google Play
                </a>
              ) : null}
              {appLink && !app?.ios_url && !app?.android_url ? (
                <a className="button" href={appLink} target="_blank" rel="noreferrer">
                  Open app link
                </a>
              ) : null}
              {!appLink ? (
                <p className="muted">
                  Set <code>delivery.consumer_app</code> URLs in platform config when the app is
                  published.
                </p>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <section id="services" className="welcome-section" aria-labelledby="services-heading">
        <h2 id="services-heading">Analysis services</h2>
        <p className="welcome-section-lead">
          Modules partners can run from the portal. Credits are granted by contract or admin—not bought
          on this page.
        </p>
        {error && <p className="error">{error}</p>}
        {services.length === 0 && !error ? <p className="muted">Loading services…</p> : null}
        <ul className="welcome-catalog">
          {services.map((service) => (
            <li key={service.code}>
              <div className="welcome-catalog-copy">
                <h3>{service.display_name}</h3>
                <p>{service.description || "VCF-based analysis service."}</p>
                <p className="muted">
                  About {service.estimated_minutes} minutes · {service.price} run credit
                  {service.ai ? " · report assistant" : ""}
                  {service.actions.includes("genetic_counseling") ? " · genetic counseling" : ""}
                </p>
              </div>
              {me ? (
                <Link className="button" to="/">
                  Start from My services
                </Link>
              ) : (
                <a className="button" href="#partners">
                  Partner access
                </a>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section className="welcome-section welcome-trust" aria-labelledby="trust-heading">
        <h2 id="trust-heading">Built for careful use</h2>
        <ul className="welcome-trust-list">
          <li>Reports are generated once when analysis completes, then stored for download.</li>
          <li>Partners and staff use this portal; customers open the finished PDF in the app.</li>
          <li>Demonstration builds are not a clinical diagnosis until pipelines are validated.</li>
        </ul>
      </section>
    </>
  );

  if (embedded) return <div className="welcome-page welcome-page-embedded">{body}</div>;

  return (
    <main className="welcome-page">
      <div className="welcome-chrome">
        <TopBar subtitle="Standard genetics reporting from one VCF." me={null} />
      </div>
      {body}
    </main>
  );
}

function Login({ onDone }: { onDone: (me: Me) => void }) {
  const navigate = useNavigate();
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setError("");
    try {
      const me = await api<Me>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: data.get("email"), password: data.get("password") }),
      });
      onDone(me);
      navigate("/");
    } catch (err) {
      setError(text(err));
    }
  }
  return (
    <main className="shell stack">
      <TopBar subtitle="Sign in to continue." me={null} />
      <form className="card stack" onSubmit={submit}>
        <h2>Sign in</h2>
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required minLength={8} />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit">Sign in</button>
        <p className="muted">
          New here? <Link to="/register">Create an individual account</Link>
        </p>
      </form>
    </main>
  );
}

function Register({ onDone }: { onDone: (me: Me) => void }) {
  const navigate = useNavigate();
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setError("");
    try {
      const me = await api<Me>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ email: data.get("email"), password: data.get("password") }),
      });
      onDone(me);
      navigate("/");
    } catch (err) {
      setError(text(err));
    }
  }
  return (
    <main className="shell stack">
      <TopBar subtitle="Create an individual account." me={null} />
      <form className="card stack" onSubmit={submit}>
        <h2>Create an individual account</h2>
        <p className="muted">Business accounts are added by a partner admin or a platform admin.</p>
        <label>
          Email
          <input name="email" type="email" required />
        </label>
        <label>
          Password
          <input name="password" type="password" required minLength={8} />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit">Create account</button>
        <p className="muted">
          Already registered? <Link to="/login">Sign in</Link>
        </p>
      </form>
    </main>
  );
}

function Home({ me }: { me: Me }) {
  const [balances, setBalances] = useState<Balance[]>([]);
  const [services, setServices] = useState<Service[]>([]);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [startingCode, setStartingCode] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  function load() {
    Promise.all([
      api<{ balances: Balance[] }>("/api/wallet"),
      api<{ services: Service[] }>("/api/catalog"),
      api<{ jobs: JobRecord[] }>("/api/jobs"),
    ])
      .then(([wallet, catalog, jobList]) => {
        setBalances(wallet.balances);
        setServices(catalog.services);
        setJobs(jobList.jobs);
      })
      .catch((err) => setError(text(err)));
  }

  useEffect(load, []);

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setError("");
    setNotice("");
    try {
      await api("/api/org/members", {
        method: "POST",
        body: JSON.stringify({
          email: data.get("email"),
          password: data.get("password"),
          role_code: data.get("role_code"),
        }),
      });
      setNotice("Colleague added.");
      form.reset();
    } catch (err) {
      setError(text(err));
    }
  }

  const serviceByCode = Object.fromEntries(services.map((service) => [service.code, service]));

  return (
    <div className="stack">
      <section className="card stack">
        <h2>Remaining services</h2>
        <p className="muted">
          Runs assigned to your account. Start a new case from a service when at least one run is left.
        </p>
        {balances.length === 0 ? (
          <p className="muted">
            No runs assigned yet. Credits are granted by contract or an admin—there is no self-serve buy
            on this website.
          </p>
        ) : (
          <div className="stack">
            {balances.map((row) => {
              const catalog = serviceByCode[row.service_code];
              const canStart = row.balance > 0 && row.accepting_jobs && Boolean(catalog);
              const open = startingCode === row.service_code;
              return (
                <article key={row.service_code} className="card stack">
                  <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                    <div>
                      <h2 style={{ marginBottom: "0.25rem" }}>{row.display_name}</h2>
                      <p className="muted" style={{ margin: 0 }}>
                        {row.balance} run{row.balance === 1 ? "" : "s"} left
                        {!row.accepting_jobs ? " · not accepting new runs" : ""}
                        {catalog ? ` · about ${catalog.estimated_minutes} min` : ""}
                      </p>
                    </div>
                    {canStart ? (
                      <button
                        type="button"
                        className={open ? "secondary" : undefined}
                        onClick={() => setStartingCode(open ? null : row.service_code)}
                      >
                        {open ? "Cancel" : "Start a run"}
                      </button>
                    ) : row.balance < 1 ? (
                      <p className="muted" style={{ margin: 0 }}>
                        Ask an admin for more runs
                      </p>
                    ) : null}
                  </div>
                  {open && catalog ? (
                    <StartRunForm
                      key={catalog.code}
                      me={me}
                      service={catalog}
                      onCancel={() => setStartingCode(null)}
                      onError={setError}
                    />
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="card stack">
        <h2>Processed services</h2>
        <p className="muted">Cases and runs already submitted for analysis.</p>
        {jobs.length === 0 ? (
          <p className="muted">No processed runs yet. Start a run from a remaining service above.</p>
        ) : (
          <JobTable jobs={jobs} />
        )}
      </section>

      {can(me, "users.invite_org") && (
        <form className="card stack" onSubmit={invite}>
          <h2>Add a colleague</h2>
          <label>
            Email
            <input name="email" type="email" required />
          </label>
          <label>
            Temporary password
            <input name="password" type="text" required minLength={8} />
          </label>
          <label>
            Role
            <select name="role_code" defaultValue="partner_member">
              <option value="partner_member">Partner member</option>
              <option value="partner_admin">Partner admin</option>
            </select>
          </label>
          <button type="submit">Add</button>
        </form>
      )}
      {notice && <p>{notice}</p>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

function StartRunForm({
  me,
  service,
  onCancel,
  onError,
}: {
  me: Me;
  service: Service;
  onCancel: () => void;
  onError: (message: string) => void;
}) {
  const navigate = useNavigate();
  const [queuing, setQueuing] = useState(false);
  const business = me.account_type === "business";
  const intakeFields = service.intake_fields || [];
  const adapter = useMemo(
    () => adapterForInput(service.input, { vcf: me.upload?.vcf }),
    [service.input, me.upload?.vcf],
  );
  const attachment = useInputAttachment({
    adapter,
    uploadMode: me.upload.mode,
    maxUploadMb: me.upload.max_upload_mb,
  });
  const busy = attachment.busy || queuing;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const intake: Record<string, string> = {};
    for (const field of intakeFields) {
      const value = String(data.get(`intake_${field.code}`) || "").trim();
      if (field.required && !value) {
        onError(`Enter ${field.label.toLowerCase()} for this service.`);
        return;
      }
      if (value) intake[field.code] = value;
    }
    onError("");
    setQueuing(true);
    try {
      const payload = business
        ? { external_task_id: data.get("external_task_id"), subject_name: data.get("subject_name") || null }
        : {
            subject_name: data.get("subject_name"),
            subject_contact: data.get("subject_contact"),
            subject_dob: data.get("subject_dob") || null,
          };
      const { caseId } = await attachment.ensureAttached(() =>
        api<CaseRecord>("/api/cases", { method: "POST", body: JSON.stringify(payload) }),
      );
      const job = await api<JobRecord>(`/api/cases/${caseId}/jobs`, {
        method: "POST",
        body: JSON.stringify({
          service_code: service.code,
          intake,
        }),
      });
      navigate(`/jobs/${job.id}`);
    } catch (err) {
      onError(text(err));
      setQueuing(false);
    }
  }

  const buttonLabel = (() => {
    if (attachment.status.stage === "uploading") return "Uploading…";
    if (attachment.status.stage === "validating") return "Checking file…";
    if (queuing) return "Starting…";
    return "Create case and start";
  })();

  return (
    <form className="stack" onSubmit={submit}>
      <p>
        Start <strong>{service.display_name}</strong> — enter a new case name, attach{" "}
        {adapter.shortLabel}, and queue the run after the file is accepted.
      </p>
      {business ? (
        <>
          <label>
            Task id (new identifier for this run)
            <input name="external_task_id" required disabled={busy} />
          </label>
          <label>
            Subject name (optional)
            <input name="subject_name" disabled={busy} />
          </label>
        </>
      ) : (
        <>
          <label>
            Name (new identifier for this run)
            <input name="subject_name" required disabled={busy} />
          </label>
          <label>
            Contact
            <input name="subject_contact" required disabled={busy} />
          </label>
          <label>
            Date of birth
            <input name="subject_dob" type="date" disabled={busy} />
          </label>
        </>
      )}
      <InputAttachPanel
        adapter={adapter}
        status={attachment.status}
        maxUploadMb={me.upload.max_upload_mb}
        disabled={queuing}
        onSourceChange={attachment.setSource}
        onFileChange={attachment.setSelectedFile}
        onReuseChange={attachment.setReuseFileId}
        onMetadataChange={attachment.setMetadata}
        onReset={attachment.reset}
      />
      {intakeFields.length > 0 ? (
        <div className="stack">
          <p className="muted">Service-specific details for {service.display_name}.</p>
          {intakeFields.map((field) => (
            <IntakeFieldInput key={field.code} field={field} disabled={busy} />
          ))}
        </div>
      ) : (
        <p className="muted">
          This service does not require extra metadata beyond the case name and {adapter.shortLabel}.
        </p>
      )}
      <div className="row">
        <button type="submit" disabled={busy}>
          {buttonLabel}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function IntakeFieldInput({ field, disabled }: { field: IntakeField; disabled: boolean }) {
  const name = `intake_${field.code}`;
  const help = field.help ? <span className="muted"> — {field.help}</span> : null;
  if (field.kind === "textarea") {
    return (
      <label>
        {field.label}
        {field.required ? "" : " (optional)"}
        {help}
        <textarea name={name} rows={4} required={field.required} disabled={disabled} />
      </label>
    );
  }
  if (field.kind === "select") {
    return (
      <label>
        {field.label}
        {field.required ? "" : " (optional)"}
        {help}
        <select name={name} required={field.required} disabled={disabled} defaultValue="">
          <option value="" disabled={field.required}>
            Select…
          </option>
          {field.options.map((option) => (
            <option key={option} value={option}>
              {option.replaceAll("_", " ")}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <label>
      {field.label}
      {field.required ? "" : " (optional)"}
      {help}
      <input name={name} type={field.kind === "date" ? "date" : "text"} required={field.required} disabled={disabled} />
    </label>
  );
}

function formatWhen(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function JobTable({ jobs }: { jobs: JobRecord[] }) {
  return (
    <table>
      <thead>
        <tr>
          <th>Case</th>
          <th>Service</th>
          <th>Status</th>
          <th>Started</th>
          <th>Report ready</th>
        </tr>
      </thead>
      <tbody>
        {jobs.map((job) => (
          <tr key={job.id}>
            <td>
              <Link to={`/jobs/${job.id}`}>{job.case_label}</Link>
            </td>
            <td>{job.service_name}</td>
            <td className={`status ${job.state}`}>{job.state}</td>
            <td className="muted">{formatWhen(job.created_at)}</td>
            <td className="muted">
              {job.state === "succeeded"
                ? formatWhen(job.finished_at)
                : job.state === "failed"
                  ? "—"
                  : job.expected_ready_at
                    ? `Est. ${formatWhen(job.expected_ready_at)}`
                    : "Pending"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function JobPage({ me }: { me: Me }) {
  const { jobId = "" } = useParams();
  const [job, setJob] = useState<JobRecord | null>(null);
  const [messages, setMessages] = useState<{ role: string; content: string }[]>([]);
  const [error, setError] = useState("");

  function load() {
    api<JobRecord>(`/api/jobs/${jobId}`)
      .then(async (body) => {
        setJob(body);
        if (body.ai.enabled) {
          const thread = await api<{ messages: { role: string; content: string }[] }>(`/api/jobs/${jobId}/ai`);
          setMessages(thread.messages);
        }
      })
      .catch((err) => setError(text(err)));
  }
  useEffect(load, [jobId]);
  useEffect(() => {
    if (!job || (job.state !== "queued" && job.state !== "running")) return;
    const timer = window.setInterval(load, 3000);
    return () => window.clearInterval(timer);
  }, [job?.state, jobId]);

  async function act(path: string, body?: unknown) {
    setError("");
    try {
      if (body === undefined) await api(path, { method: "POST" });
      else await api(path, { method: "POST", body: JSON.stringify(body) });
      load();
    } catch (err) {
      setError(text(err));
    }
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setError("");
    try {
      await api(`/api/jobs/${jobId}/ai`, { method: "POST", body: JSON.stringify({ message: data.get("message") }) });
      event.currentTarget.reset();
      load();
    } catch (err) {
      setError(text(err));
    }
  }

  if (!job) return error ? <p className="error">{error}</p> : <p>Loading…</p>;
  const html = job.reports.find((report) => report.kind === "html");
  const pdf = job.reports.find((report) => report.kind === "pdf");
  const counseling = job.actions.find((action) => action.action_code === "genetic_counseling");
  return (
    <div className="stack">
      <section className="card">
        <h2>
          {job.service_name} · <span className={`status ${job.state}`}>{job.state}</span>
        </h2>
        <p className="muted">
          {job.case_label}
          {job.expected_ready_at && job.state === "running" ? ` · expected ${job.expected_ready_at}` : ""}
        </p>
        {job.error_message && <p className="error">{job.error_message}</p>}
        {me.features.clinical_use_banner && job.state === "succeeded" && (
          <p className="banner">Not for clinical use.</p>
        )}
        <p>
          <Link to="/">Back to My services</Link>
        </p>
        {can(me, "jobs.retry") && job.state === "failed" && (
          <button type="button" onClick={() => act(`/api/jobs/${job.id}/retry`)}>
            Retry
          </button>
        )}
      </section>
      {html && (
        <section className="card stack">
          <h2>Report</h2>
          <iframe className="report" title="Report" src={`/api/reports/${html.id}`} />
          {pdf && (
            <a href={`/api/reports/${pdf.id}/file`}>Download PDF</a>
          )}
        </section>
      )}
      {job.state === "succeeded" &&
        can(me, "actions.request") &&
        me.features.genetic_counseling &&
        job.available_actions.includes("genetic_counseling") && (
        <section className="card stack">
          <h2>Genetic counseling</h2>
          {counseling ? (
            <p>
              Status: {counseling.status}
              {counseling.note ? ` · ${counseling.note}` : ""}
            </p>
          ) : (
            <button type="button" onClick={() => act(`/api/jobs/${job.id}/actions`, { action_code: "genetic_counseling" })}>
              Request genetic counseling
            </button>
          )}
          {counseling?.status === "requested" && can(me, "jobs.read_all") && (
            <button type="button" onClick={() => act(`/api/actions/${counseling.id}/acknowledge`)}>
              Acknowledge
            </button>
          )}
        </section>
      )}
      {job.ai.enabled && (
        <section className="card stack">
          <h2>Ask about this report</h2>
          <p className="muted">{job.ai.disclaimer}</p>
          <div className="chat">
            {messages.map((message, index) => (
              <div key={index} className={`bubble ${message.role}`}>
                {message.content}
              </div>
            ))}
          </div>
          <form className="row" onSubmit={ask}>
            <label style={{ flex: 1 }}>
              Question
              <input name="message" required />
            </label>
            <button type="submit">Ask</button>
          </form>
        </section>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

type AdminUser = {
  id: string;
  email: string;
  account_type: string;
  roles: string[];
  is_active: boolean;
  created_at?: string | null;
  organization: { id: string; name: string } | null;
};

function Admin({ me }: { me: Me }) {
  const [summary, setSummary] = useState<{
    users: number;
    users_by_status?: { active: number; inactive: number };
    users_by_account_type?: { public: number; business: number };
    organizations: number;
    jobs_by_status: Record<string, number>;
    credits_outstanding: { owner_type: string; owner_id: string; service_code: string; balance: number }[];
    services: Service[];
  } | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [orgs, setOrgs] = useState<{ id: string; name: string }[]>([]);
  const [roles, setRoles] = useState<{ code: string; active: boolean }[]>([]);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  function load() {
    if (can(me, "jobs.read_all")) {
      api<NonNullable<typeof summary>>("/api/admin/summary").then(setSummary).catch((err) => setError(text(err)));
      api<{ jobs: JobRecord[] }>("/api/jobs").then((body) => setJobs(body.jobs));
    }
    if (can(me, "users.read")) {
      api<{ users: AdminUser[] }>("/api/admin/users").then((body) => setUsers(body.users));
      api<{ organizations: { id: string; name: string }[] }>("/api/admin/organizations").then((body) => setOrgs(body.organizations));
      api<{ roles: { code: string; active: boolean }[] }>("/api/admin/roles").then((body) => setRoles(body.roles));
    }
  }
  useEffect(load, [me]);

  async function send(path: string, body: unknown, ok: string): Promise<boolean> {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await api(path, { method: "POST", body: JSON.stringify(body) });
      setNotice(ok);
      load();
      return true;
    } catch (err) {
      setError(text(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!can(me, "users.read") && !can(me, "jobs.read_all")) return <p>You do not have admin access.</p>;

  return (
    <div className="stack">
      {summary && (
        <section className="card stack">
          <h2>Overview</h2>
          <p>
            {summary.users} users
            {summary.users_by_status
              ? ` · ${summary.users_by_status.active} active · ${summary.users_by_status.inactive} inactive`
              : ""}
            {summary.users_by_account_type
              ? ` · ${summary.users_by_account_type.public} public · ${summary.users_by_account_type.business} business`
              : ""}
            {" · "}
            {summary.organizations} organizations
          </p>
          <p>{Object.entries(summary.jobs_by_status).map(([state, count]) => `${state} ${count}`).join(" · ")}</p>
          {summary.credits_outstanding.length > 0 && (
            <div>
              <p className="muted">Credits currently on accounts</p>
              <ul>
                {summary.credits_outstanding.map((row) => {
                  const owner =
                    users.find((user) => user.id === row.owner_id)?.email ||
                    orgs.find((org) => org.id === row.owner_id)?.name ||
                    row.owner_id;
                  return (
                    <li key={`${row.owner_type}-${row.owner_id}-${row.service_code}`}>
                      {owner} · {row.service_code} · {row.balance}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}
      {can(me, "users.read") && (
        <section className="card stack">
          <h2>Users overview</h2>
          <p className="muted">
            {users.length} account{users.length === 1 ? "" : "s"} loaded
            {summary ? ` · platform total ${summary.users}` : ""}. Status shows whether the account can sign in.
          </p>
          {users.length === 0 ? (
            <p className="muted">No users yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Email</th>
                  <th>Status</th>
                  <th>Account</th>
                  <th>Organization</th>
                  <th>Roles</th>
                  <th>Credits</th>
                  <th>Created</th>
                  <th>User id</th>
                </tr>
              </thead>
              <tbody>
                {users.map((user) => {
                  const creditRows = (summary?.credits_outstanding || []).filter(
                    (row) =>
                      (row.owner_type === "user" && row.owner_id === user.id) ||
                      (row.owner_type === "organization" &&
                        user.organization &&
                        row.owner_id === user.organization.id),
                  );
                  const creditLabel =
                    creditRows.length === 0
                      ? "0"
                      : creditRows.map((row) => `${row.service_code}:${row.balance}`).join(", ");
                  return (
                    <tr key={user.id}>
                      <td>{user.email}</td>
                      <td className={user.is_active ? "status succeeded" : "status failed"}>
                        {user.is_active ? "active" : "inactive"}
                      </td>
                      <td>{user.account_type}</td>
                      <td>{user.organization?.name || "—"}</td>
                      <td>{user.roles.join(", ") || "none"}</td>
                      <td>{creditLabel}</td>
                      <td className="muted">{user.created_at || "—"}</td>
                      <td className="muted">{user.id}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>
      )}
      <section className="card">
        <h2>Work in progress and recent runs</h2>
        <JobTable jobs={jobs} />
      </section>
      {can(me, "orgs.manage") && (
        <form
          className="card row"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const data = new FormData(form);
            if (await send("/api/admin/organizations", { name: data.get("name") }, "Organization created.")) {
              form.reset();
            }
          }}
        >
          <label>
            New organization
            <input name="name" required />
          </label>
          <button type="submit" disabled={busy}>
            Create
          </button>
        </form>
      )}
      {can(me, "users.create") && (
        <form
          className="card stack"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const data = new FormData(form);
            if (
              await send(
                "/api/admin/users",
                {
                  email: data.get("email"),
                  password: data.get("password"),
                  account_type: data.get("account_type"),
                  organization_id: data.get("organization_id") || null,
                  role_codes: [data.get("role_code")],
                },
                "User created.",
              )
            ) {
              form.reset();
            }
          }}
        >
          <h2>Add a user</h2>
          <div className="grid-2">
            <label>
              Email
              <input name="email" type="email" required />
            </label>
            <label>
              Password
              <input name="password" required minLength={8} />
            </label>
            <label>
              Account type
              <select name="account_type" defaultValue="public">
                <option value="public">Public</option>
                <option value="business">Business</option>
              </select>
            </label>
            <label>
              Organization id (business only)
              <input name="organization_id" list="org-ids" />
              <datalist id="org-ids">
                {orgs.map((org) => (
                  <option key={org.id} value={org.id}>
                    {org.name}
                  </option>
                ))}
              </datalist>
            </label>
            <label>
              Role
              <select name="role_code">
                {roles.filter((role) => role.active).map((role) => (
                  <option key={role.code}>{role.code}</option>
                ))}
              </select>
            </label>
          </div>
          <button type="submit" disabled={busy}>
            Add user
          </button>
        </form>
      )}
      {can(me, "users.assign_role") && (
        <form
          className="card row"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const userId = String(data.get("user_id"));
            void send(`/api/admin/users/${userId}/roles`, { role_code: data.get("role_code") }, "Role assigned.");
          }}
        >
          <label>
            User
            <select name="user_id">
              {users.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.email} ({user.roles.join(", ") || "no role"})
                </option>
              ))}
            </select>
          </label>
          <label>
            Role
            <select name="role_code">
              {roles.filter((role) => role.active).map((role) => (
                <option key={role.code}>{role.code}</option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={busy}>
            Assign role
          </button>
        </form>
      )}
      {can(me, "credits.adjust") && (
        <form
          className="card stack"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const data = new FormData(form);
            const ownerType = String(data.get("owner_type") || "user");
            const ownerRef = String(data.get("owner_id") || "").trim();
            const serviceCode = String(data.get("service_code") || "");
            const amount = Number(data.get("amount"));
            const note = String(data.get("note") || "");
            setError("");
            setNotice("");
            setBusy(true);
            try {
              const result = await api<{ balance: number }>("/api/admin/credits", {
                method: "POST",
                body: JSON.stringify({
                  owner_type: ownerType,
                  owner_id: ownerRef,
                  service_code: serviceCode,
                  amount,
                  note,
                }),
              });
              setNotice(
                `Balance updated for ${ownerRef} · ${serviceCode}: now ${result.balance} (changed by ${amount}). Form cleared so the same change is not applied twice.`,
              );
              form.reset();
              load();
            } catch (err) {
              setError(text(err));
            } finally {
              setBusy(false);
            }
          }}
        >
          <h2>Adjust credit</h2>
          <p className="muted">
            Amount is the change to apply once (+1 adds one run, -1 removes one). After a successful submit the amount and note are cleared.
          </p>
          <div className="grid-2">
            <label>
              Owner type
              <select name="owner_type" defaultValue="user">
                <option value="user">User</option>
                <option value="organization">Organization</option>
              </select>
            </label>
            <label>
              Owner (user email or id; for organizations use the organization id)
              <input name="owner_id" placeholder="admin@example.com" required />
            </label>
            <label>
              Service
              <select name="service_code">
                {(summary?.services || []).map((service) => (
                  <option key={service.code} value={service.code}>
                    {service.display_name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Amount change
              <input name="amount" type="number" required />
            </label>
          </div>
          <label>
            Note
            <input name="note" required />
          </label>
          <button type="submit" disabled={busy}>
            {busy ? "Updating…" : "Adjust"}
          </button>
        </form>
      )}
      {can(me, "services.reload") && (
        <section className="card stack">
          <h2>Services</h2>
          <p className="muted">Edit config/platform.yaml, then reload. Removing a service keeps old reports.</p>
          <ul>
            {(summary?.services || []).map((service) => (
              <li key={service.code}>
                {service.display_name} · {service.enabled ? "on sale" : "hidden"} ·{" "}
                {service.accepting_jobs ? "accepting runs" : "not accepting runs"}
              </li>
            ))}
          </ul>
          <button type="button" disabled={busy} onClick={() => void send("/api/admin/reload", {}, "Config reloaded.")}>
            Reload config
          </button>
        </section>
      )}
      {notice && <p>{notice}</p>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
