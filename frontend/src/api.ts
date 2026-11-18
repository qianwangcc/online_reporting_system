export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export type Me = {
  id: string;
  email: string;
  account_type: "public" | "business";
  organization: { id: string; name: string } | null;
  roles: string[];
  permissions: string[];
  features: {
    checkout: string;
    clinical_use_banner: boolean;
    genetic_counseling: boolean;
    ai_assistant: boolean;
  };
  upload: {
    mode: string;
    max_upload_mb: number;
    vcf?: { genome_builds: string[]; panels: string[] };
  };
  ai_disclaimer: string;
};

export type IntakeField = {
  code: string;
  label: string;
  kind: "text" | "textarea" | "select" | "date" | string;
  required: boolean;
  options: string[];
  help?: string;
};

export type Service = {
  code: string;
  display_name: string;
  price: number;
  estimated_minutes: number;
  ai: boolean;
  actions: string[];
  /** Platform input kind (e.g. vcf_single_sample); drives the inputAttach adapter. */
  input: string;
  intake_fields: IntakeField[];
  required_intake: string[];
  accepting_jobs: boolean;
  enabled: boolean;
};

export type Balance = {
  service_code: string;
  display_name: string;
  balance: number;
  accepting_jobs: boolean;
};

export type CaseRecord = {
  id: string;
  label: string;
  external_task_id: string | null;
  subject_name: string | null;
  subject_contact: string | null;
  subject_dob: string | null;
  created_at: string;
  job_count: number;
  vcf: {
    id: string;
    original_name: string;
    sample_name: string;
    genome_build: string;
    panel: string;
    size_bytes: number;
  } | null;
};

export type ReusableVcf = {
  id: string;
  case_id: string;
  case_label: string;
  original_name: string;
  sample_name: string;
  size_bytes: number;
  created_at: string;
};

export type JobRecord = {
  id: string;
  case_id: string;
  case_label: string;
  service_code: string;
  service_name: string;
  state: string;
  intake: { clinical_note?: string };
  error_message: string | null;
  expected_ready_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  reports: { id: string; kind: string }[];
  available_actions: string[];
  actions: { id: string; action_code: string; status: string; note: string }[];
  ai: { enabled: boolean; disclaimer: string };
};

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* response had no JSON body */
  }
  return "The request could not be completed.";
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && typeof options.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...options, headers, credentials: "include" });
  if (!response.ok) throw new ApiError(response.status, await parseError(response));
  return (await response.json()) as T;
}

export function can(me: Me | null, permission: string): boolean {
  return Boolean(me?.permissions.includes(permission));
}

/** @deprecated Prefer inputAttach adapters; kept for thin call sites/tests. */
export async function uploadVcf(caseId: string, file: File, mode: string): Promise<CaseRecord> {
  if (mode !== "presigned") {
    const body = new FormData();
    body.append("upload", file);
    const response = await fetch(`/api/cases/${caseId}/vcf`, { method: "POST", body, credentials: "include" });
    if (!response.ok) throw new ApiError(response.status, await parseError(response));
    return (await response.json()) as CaseRecord;
  }
  const ticket = await api<{ ticket: string; upload_url: string }>(`/api/cases/${caseId}/uploads`, { method: "POST" });
  const local = ticket.upload_url.startsWith("/");
  const put = await fetch(ticket.upload_url, {
    method: "PUT",
    body: file,
    credentials: local ? "include" : "omit",
  });
  if (!put.ok) throw new ApiError(put.status, "The file did not upload.");
  return api<CaseRecord>(`/api/cases/${caseId}/uploads/complete`, {
    method: "POST",
    body: JSON.stringify({ ticket: ticket.ticket, original_name: file.name }),
  });
}
