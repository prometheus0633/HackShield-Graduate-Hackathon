import type {
  AgreementReport,
  AttachmentOption,
  ClaimDecision,
  ClaimSubmission,
  ClaimSummary,
  Clause,
  Decision,
  EvaluationReport,
  FraudRuleDescription,
  HumanReview,
  MetricsSnapshot,
  Policy,
  ProcessedClaim,
  SyntheticCase,
  SystemDescription,
} from './types';

/** An HTTP failure carrying the backend's own message, so the UI can show it as-is. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const TOKEN_KEY = 'vericlaim.reviewerToken';

/**
 * The reviewer token guards recording a verdict and resetting the counters. It is kept for the
 * browser tab only (sessionStorage), never in localStorage and never in the code.
 */
export const reviewerToken = {
  get: (): string => sessionStorage.getItem(TOKEN_KEY) ?? '',
  set: (value: string) => {
    if (value.trim()) sessionStorage.setItem(TOKEN_KEY, value.trim());
    else sessionStorage.removeItem(TOKEN_KEY);
  },
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  const token = init?.method === 'POST' ? reviewerToken.get() : '';
  try {
    response = await fetch(`./api${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { 'X-Reviewer-Token': token } : {}),
      },
    });
  } catch {
    throw new ApiError(0, 'The backend is not reachable. Start it with: cd backend && mvn spring-boot:run');
  }
  const text = await response.text();
  const body = text ? safeJson(text) : undefined;
  if (response.status === 401) {
    throw new ApiError(
      401,
      'This action needs the reviewer token: the value of VERICLAIM_REVIEWER_TOKEN, or the one printed in the backend log at startup.',
    );
  }
  if (!response.ok) {
    throw new ApiError(response.status, messageOf(body) ?? `${response.status} ${response.statusText}`);
  }
  return body as T;
}

/** The backend's ApiError carries `message`; Spring's own errors carry `error`. */
function messageOf(body: unknown): string | undefined {
  if (body && typeof body === 'object') {
    const record = body as Record<string, unknown>;
    if (typeof record.message === 'string' && record.message) return record.message;
    if (typeof record.error === 'string' && record.error) return record.error;
  }
  return typeof body === 'string' && body.length < 300 ? body : undefined;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  claims: () => request<ClaimSummary[]>('/claims'),
  claim: (id: string) => request<ProcessedClaim>(`/claims/${encodeURIComponent(id)}`),
  decision: (id: string) => request<ClaimDecision>(`/claims/${encodeURIComponent(id)}/decision`),
  submit: (claim: ClaimSubmission) => post<ProcessedClaim>('/claims', claim),
  runSynthetic: (id: string) => post<ProcessedClaim>(`/claims/synthetic/${encodeURIComponent(id)}/run`),
  runAllSynthetic: () => post<ClaimSummary[]>('/claims/synthetic/run-all'),
  runSample: () => post<ProcessedClaim>('/claims/sample/run'),
  attachmentUrl: (id: string, index: number) => `./api/claims/${encodeURIComponent(id)}/attachments/${index}`,

  reviewQueue: () => request<ClaimSummary[]>('/review/queue'),
  reviews: () => request<HumanReview[]>('/review'),
  agreement: () => request<AgreementReport>('/review/agreement'),
  review: (id: string, body: { decision: Decision; approved_amount_eur?: number; reviewer?: string; rationale?: string }) =>
    post<HumanReview>(`/review/${encodeURIComponent(id)}`, body),

  metrics: () => request<MetricsSnapshot>('/metrics'),
  resetMetrics: () => post<MetricsSnapshot>('/metrics/reset'),
  fraudRules: () => request<FraudRuleDescription[]>('/fraud/rules'),
  clauses: () => request<Clause[]>('/contract/clauses'),
  system: () => request<SystemDescription>('/system'),
  evaluate: () => post<EvaluationReport>('/evaluation/run?write_artefacts=false'),

  policies: () => request<Policy[]>('/catalog/policies'),
  cases: () => request<SyntheticCase[]>('/catalog/cases'),
  attachmentOptions: () => request<AttachmentOption[]>('/catalog/attachments'),
};
