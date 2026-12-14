// Typed client for the FastAPI backend. Mirrors backend/app/schemas.py.

import { trackSlow } from "./slow-requests";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type DocumentOut = {
  id: number;
  filename: string;
  content_type: string;
  page_count: number;
  uploaded_at: string;
};

export type Case = {
  id: number;
  title: string;
  client_name: string;
  counterparty: string;
  description: string;
  claim_type: ClaimType;
  /** Date of breach or, for unfair dismissal, the date employment ended. */
  breach_date: string | null;
  employment_started: string | null;
  acas_from: string | null;
  acas_to: string | null;
  /** Tribunal claims only. Worked out by the API, which knows the Acas and 2026 rules. */
  time_limit: TimeLimit | null;
  status: string;
  created_at: string;
  documents: DocumentOut[];
  /** From the latest assessment; null if there is none or the solicitor rejected it. */
  triage_band: TriageBand | null;
  /** Added by the solicitor, each with a quote checked against the judgment. */
  judgments: Judgment[];
  /** The solicitor's figures and what they come to. Null until entered. */
  value: ClaimValue | null;
  /** Set if the client sent the case in through the public form. Contact fields are blank on the public demo. */
  intake: {
    reference: string;
    contact_name: string;
    contact_email: string;
    contact_phone: string;
    submitted_at: string;
  } | null;
};

/** Mirrors ClaimValueIn in backend/app/schemas.py. Amounts are in pounds. */
export type ClaimValueIn = {
  /** Contract: the amount claimed. Dismissal: pay and benefits lost. */
  amount: number;
  own_costs: number | null;
  is_debt: boolean;
  weekly_pay: number | null;
  age: number | null;
};

export type Track = "small" | "fast" | "intermediate" | "multi" | "tribunal";
export type MoneyLine = { label: string; low: number; high: number; note: string };
export type Outcome = { result: "win" | "lose"; low: number; high: number };

export type ClaimValue = ClaimValueIn & {
  updated_at: string;
  estimate: {
    worth: number;
    track: Track;
    worth_lines: MoneyLine[];
    cost_lines: MoneyLine[];
    outcomes: Outcome[];
    notes: string[];
    rates_checked: string;
  };
};

export type TriageBand = "weak" | "unclear" | "promising";

export type Triage = {
  band: TriageBand;
  evidenced: number;
  total: number;
  reasons: { kind: "shown" | "gap" | "against"; text: string }[];
};

export type Judgment = {
  id: number;
  url: string;
  title: string;
  citation: string;
  court: string;
  decided: string | null;
  quote: string;
  note: string;
  /** Paragraph number, blank if the quote runs across paragraphs. */
  paragraph: string;
  paragraph_id: string;
  verified: boolean;
  checked_at: string;
};

export type Matter = "unpaid" | "goods" | "services" | "ended" | "dismissed" | "other";

/** Mirrors IntakeAnswers in backend/app/schemas.py. */
export type IntakeAnswers = {
  matter: Matter;
  counterparty: string;
  agreed: string;
  went_wrong: string;
  breach_date: string | null;
  employment_started: string | null;
  acas_from: string | null;
  acas_to: string | null;
  cost: string;
  contacted: string;
  client_name: string;
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  understood: boolean;
};

export type CaseCreate = Pick<
  Case,
  | "title"
  | "client_name"
  | "counterparty"
  | "description"
  | "claim_type"
  | "breach_date"
  | "employment_started"
  | "acas_from"
  | "acas_to"
>;

export type ClaimType = "contract" | "unfair_dismissal";

export const CLAIM_LABELS: Record<ClaimType, string> = {
  contract: "Contract dispute",
  unfair_dismissal: "Unfair dismissal",
};

export type TimeLimit = {
  last_day: string;
  months: number;
  extended: boolean;
  paused_since: string | null;
};

export type Element =
  | "contract_formed"
  | "terms_identified"
  | "breach"
  | "loss"
  | "causation"
  | "employment"
  | "service"
  | "dismissal"
  | "unfairness"
  | "pre_action";

export type ExtractedFact = {
  statement: string;
  element: Element;
  stance: "supports" | "undermines";
  source: { document_id: number; quote: string };
  date: string | null;
};

export type LegalIssue = { issue: string; provision_id: string; quote: string };

export type ProvisionRef = {
  id: string;
  citation: string;
  title: string;
  url: string;
  /** Found by keywords, added by a search for similar meaning, or applied by a date rule. */
  via: "search" | "meaning" | "rule";
  score: number | null;
};

export type ProvisionHit = {
  id: string;
  citation: string;
  title: string;
  url: string;
  score: number;
  text: string;
  /** Query terms (stemmed, after expansion) found in this provision. */
  matched: string[];
};

export type QueryExpansion = { matched: string; terms: string };

export type LegislationStats = {
  provisions: number;
  acts: string[];
  sections_per_act: Record<string, number>;
};

export type Provision = {
  id: string;
  act: string;
  section: string;
  citation: string;
  title: string;
  url: string;
  text: string;
};

export type Assessment = {
  id: number;
  case_id: number;
  facts: {
    parties: string[];
    facts: ExtractedFact[];
    legal_issues: LegalIssue[];
    open_questions: string[];
  };
  sources: ProvisionRef[];
  verification: { unverified_quotes: string[]; unverified_citations: string[] };
  readiness: {
    score: number;
    elements: {
      element: Element;
      status: "supported" | "weak" | "missing";
      fact_count: number;
      weight: number;
    }[];
    flags: string[];
    missing: Element[];
    excluded_facts?: number;
    /** Facts left out of the score because they help the other side. */
    adverse_facts?: number;
    /** Missing on assessments run before triage was added. */
    triage?: Triage | null;
  };
  model: string;
  review_status: "pending" | "approved" | "rejected" | "amended";
  reviewer_note: string;
  created_at: string;
  reviewed_at: string | null;
};

/** An error response from the API, with its HTTP status (404 for a missing case, say). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The API sends a sentence, or a list of problems when a field is wrong. */
function errorText(detail: unknown): string | undefined {
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return undefined;
  return detail.map((d) => String(d?.msg ?? "").replace(/^Value error, /, "")).join(". ") || undefined;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const pending = fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  // Only reads count as "waking up": an assessment or upload can be slow on its own.
  const isRead = (init?.method ?? "GET").toUpperCase() === "GET";
  const res = await (isRead ? trackSlow(pending) : pending);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(errorText(body.detail) ?? `Request failed (${res.status})`, res.status);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export type Health = { status: string; product: string; extraction: "anthropic" | "stub"; demo: boolean };

export const api = {
  health: () => request<Health>("/health"),
  listCases: () => request<Case[]>("/cases"),
  submitIntake: (answers: IntakeAnswers, files: File[], website: string) => {
    const form = new FormData();
    form.append("answers", JSON.stringify(answers));
    form.append("website", website);
    files.forEach((f) => form.append("files", f));
    return request<{ reference: string }>("/intake", { method: "POST", body: form });
  },
  getCase: (id: number) => request<Case>(`/cases/${id}`),
  createCase: (body: CaseCreate) => request<Case>("/cases", json(body)),
  setValue: (id: number, body: ClaimValueIn) =>
    request<Case>(`/cases/${id}/value`, { ...json(body), method: "PUT" }),
  uploadDocument: (caseId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentOut>(`/cases/${caseId}/documents`, { method: "POST", body: form });
  },
  getDocument: (caseId: number, documentId: number) =>
    request<DocumentOut & { text: string }>(`/cases/${caseId}/documents/${documentId}`),
  addJudgment: (caseId: number, body: { source: string; quote: string; note: string }) =>
    request<Judgment>(`/cases/${caseId}/judgments`, json(body)),
  checkJudgment: (caseId: number, id: number) =>
    request<Judgment>(`/cases/${caseId}/judgments/${id}/check`, { method: "POST" }),
  removeJudgment: (caseId: number, id: number) =>
    request<void>(`/cases/${caseId}/judgments/${id}`, { method: "DELETE" }),
  listAssessments: (caseId: number) => request<Assessment[]>(`/cases/${caseId}/assessments`),
  runAssessment: (caseId: number) =>
    request<Assessment>(`/cases/${caseId}/assessments`, { method: "POST" }),
  searchLegislation: (q: string, k = 8) =>
    request<ProvisionHit[]>(`/legislation/search?${new URLSearchParams({ q, k: String(k) })}`),
  expandQuery: (q: string) => request<QueryExpansion[]>(`/legislation/expand?${new URLSearchParams({ q })}`),
  legislationStats: () => request<LegislationStats>("/legislation/stats"),
  getProvision: (id: string) => request<Provision>(`/legislation/provisions/${id}`),
  review: (caseId: number, assessmentId: number, decision: string, note: string) =>
    request<Assessment>(
      `/cases/${caseId}/assessments/${assessmentId}/review`,
      json({ decision, note }),
    ),
};

export const reportUrl = (caseId: number, assessmentId: number) =>
  `${API_URL}/cases/${caseId}/assessments/${assessmentId}/report.pdf`;

export const ELEMENT_LABELS: Record<Element, string> = {
  contract_formed: "Contract formed",
  terms_identified: "Terms identified",
  breach: "Breach",
  loss: "Loss",
  causation: "Causation",
  employment: "Employee status",
  service: "Length of service",
  dismissal: "Dismissal",
  unfairness: "Unfairness",
  pre_action: "Pre-action steps",
};
