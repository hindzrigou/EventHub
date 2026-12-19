export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8080').replace(/\/$/, '');

export interface ProblemDetails {
  type?: string;
  title?: string;
  status: number;
  detail: string;
  instance?: string;
  trace_id?: string;
  correlation_id?: string;
  check_in_result?: string;
  ticket?: any;
}

export class ApiProblemError extends Error {
  problem: ProblemDetails;

  constructor(problem: ProblemDetails) {
    super(problem.detail || problem.title || `HTTP ${problem.status}`);
    this.problem = problem;
  }
}

export function generateId(): string {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

interface RequestOptions extends RequestInit {
  token?: string | null;
  idempotencyKey?: string;
  locale?: string;
}

export async function apiRequest<T = any>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers = new Headers(opts.headers || {});
  headers.set('X-Correlation-ID', generateId());
  if (opts.locale) headers.set('Accept-Language', opts.locale);
  if (opts.token) headers.set('Authorization', `Bearer ${opts.token}`);
  if (opts.idempotencyKey) headers.set('Idempotency-Key', opts.idempotencyKey);
  if (opts.body && !(opts.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_URL}${path}`, {
    ...opts,
    headers,
  });

  if (res.status === 204) return undefined as T;

  const contentType = res.headers.get('content-type') || '';
  if (!res.ok) {
    if (contentType.includes('problem+json') || contentType.includes('json')) {
      const data = await res.json().catch(() => ({}));
      throw new ApiProblemError({
        status: res.status,
        title: data.title || `Error ${res.status}`,
        detail: data.detail || data.message || res.statusText,
        type: data.type,
        trace_id: data.trace_id,
        correlation_id: data.correlation_id || res.headers.get('X-Correlation-ID') || undefined,
        check_in_result: data.check_in_result,
        ticket: data.ticket,
      });
    }
    throw new ApiProblemError({
      status: res.status,
      title: `HTTP ${res.status}`,
      detail: res.statusText || 'Request failed',
    });
  }

  return res.json();
}

export async function apiDownloadBlob(path: string, token: string | null): Promise<Blob> {
  const headers = new Headers();
  headers.set('X-Correlation-ID', generateId());
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const res = await fetch(`${API_URL}${path}`, { headers });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiProblemError({
      status: res.status,
      title: data.title || 'Download Failed',
      detail: data.detail || res.statusText,
    });
  }
  return res.blob();
}
