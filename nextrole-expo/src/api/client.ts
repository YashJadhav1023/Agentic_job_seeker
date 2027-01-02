// HTTPS client (SPEC.md Sec 3.1-3.4). React Native's fetch shares one native connection pool, so the "two pools"
// are two request policies: reads may retry once, mutations never retry on their own.
import { idempotencyStore } from '@/storage/idempotencyStore';
import { normalizeBaseUrl } from '@/storage/secureStore';

export const TIMEOUTS = {
  status: 15_000,
  read: 30_000,
  mutation: 20_000,
  long: 90_000,
  slow: 300_000,
} as const;

const REFUSAL_BACKOFF_MS = 60_000;

export type Method = 'GET' | 'HEAD' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export type ApiErrorKind =
  | 'network'
  | 'timeout'
  | 'non_json'
  | 'unauthorized'
  | 'locked_out'
  | 'conflict'
  | 'busy'
  | 'refused'
  | 'server'
  | 'cancelled';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;
  readonly detail?: string;
  /** The server may have acted. Check before retrying. */
  readonly maybeDone: boolean;
  readonly retryAfter?: number;

  constructor(
    kind: ApiErrorKind,
    message: string,
    extra: { status?: number; detail?: string; maybeDone?: boolean; retryAfter?: number } = {}
  ) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = extra.status;
    this.detail = extra.detail;
    this.maybeDone = extra.maybeDone ?? false;
    this.retryAfter = extra.retryAfter;
  }

  get unauthorized(): boolean {
    return this.status === 401;
  }

  get lockedOut(): boolean {
    return this.kind === 'locked_out';
  }

  /** Cached data must not be shown as current after one of these. */
  get authRefused(): boolean {
    return this.unauthorized || this.lockedOut;
  }
}

export type Query = Record<string, string | number | boolean | undefined>;

export interface RequestOptions {
  query?: Query;
  json?: unknown;
  /** Multipart upload. `digest` identifies the content for tap dedupe. */
  form?: { data: FormData; digest: string };
  /** Pre-serialized body such as profile YAML. */
  raw?: { text: string; contentType: string };
  headers?: Record<string, string>;
  timeoutMs?: number;
  /** A POST that only reads (read tools, previews): no Idempotency-Key, cached refusal applies. */
  read?: boolean;
  /** An owner tap that may bypass the cached 401 refusal. Defaults to true for mutations. */
  explicit?: boolean;
  /** No bearer token (GET /health). */
  open?: boolean;
  idempotencyKey?: string;
}

export interface ApiClientOptions {
  baseUrl: string;
  token: string;
  onAuthRefused?: (error: ApiError) => void;
}

function serverSentence(payload: unknown): string | undefined {
  if (typeof payload !== 'object' || payload === null) return undefined;
  const record = payload as Record<string, unknown>;
  for (const key of ['detail', 'message', 'reason', 'error']) {
    const value = record[key];
    if (typeof value === 'string' && value.trim()) return value;
    if (Array.isArray(value) && value.length) {
      // FastAPI validation list: "field: message"
      return value
        .map((item) => {
          const entry = (item ?? {}) as { loc?: unknown[]; msg?: string };
          return `${entry.loc?.[entry.loc.length - 1] ?? 'input'}: ${entry.msg ?? 'invalid'}`;
        })
        .join('; ');
    }
  }
  return undefined;
}

export class ApiClient {
  readonly baseUrl: string;
  private readonly token: string;
  private readonly onAuthRefused?: (error: ApiError) => void;
  private refused: ApiError | null = null;
  private askAgainAt = 0;
  private disposed = false;
  private readonly controllers = new Set<AbortController>();
  private readonly underWay = new Map<string, Promise<unknown>>();

  constructor(options: ApiClientOptions) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl);
    this.token = options.token;
    this.onAuthRefused = options.onAuthRefused;
  }

  /** Clears the cached 401 / lockout so the next read reaches the server. */
  askAgain(): void {
    this.refused = null;
    this.askAgainAt = 0;
  }

  /** Aborts everything in flight. The client cannot be used again. */
  dispose(): void {
    this.disposed = true;
    this.controllers.forEach((controller) => controller.abort());
    this.controllers.clear();
    this.underWay.clear();
  }

  url(path: string, query?: Query): string {
    const parts = Object.entries(query ?? {})
      .filter(([, value]) => value !== undefined)
      .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
    return `${this.baseUrl}${path}${parts.length ? `?${parts.join('&')}` : ''}`;
  }

  /** Headers for native downloads and images (resume PDF, vault file, CAPTCHA). Use with cachePolicy "none". */
  authHeaders(): Record<string, string> {
    return { Authorization: `Bearer ${this.token}` };
  }

  request<T>(method: Method, path: string, options: RequestOptions = {}): Promise<T> {
    const isMutation = !options.read && method !== 'GET' && method !== 'HEAD';
    if (!isMutation) return this.send<T>(method, path, options, false);

    const body = options.form?.digest ?? options.raw?.text ?? JSON.stringify(options.json ?? null);
    const full = this.url(path, options.query).slice(this.baseUrl.length);
    const joinKey = idempotencyStore.digest(method, full, body);
    const joined = this.underWay.get(joinKey);
    if (joined) return joined as Promise<T>; // double tap shares one request

    const work = (async () => {
      // The server replays only POST and DELETE; PUT and PATCH always execute again.
      const replayable = method === 'POST' || method === 'DELETE';
      // An unconfirmed identical tap keeps its first key, so a retry from a new receipt is replayed, not repeated.
      const key = replayable
        ? await idempotencyStore.keyFor(method, full, body, options.idempotencyKey)
        : undefined;
      try {
        const result = await this.send<T>(method, path, { ...options, idempotencyKey: key }, true);
        if (replayable) await idempotencyStore.settle(method, full, body);
        return result;
      } catch (error) {
        const unclear = !(error instanceof ApiError) || error.maybeDone || (error.status ?? 0) >= 500;
        if (replayable && !unclear) await idempotencyStore.settle(method, full, body);
        throw error;
      }
    })().finally(() => this.underWay.delete(joinKey));
    this.underWay.set(joinKey, work);
    return work;
  }

  /** Binary or conditional GET/POST. Returns the raw response for 2xx and 304. */
  async raw(method: Method, path: string, options: RequestOptions = {}): Promise<Response> {
    const { response } = await this.fetchOnce(method, path, options, false, true);
    return response;
  }

  private async send<T>(method: Method, path: string, options: RequestOptions, isMutation: boolean): Promise<T> {
    const { response, text } = await this.fetchOnce(method, path, options, isMutation, false);
    if (response.status === 204 || (response.ok && text === '')) return null as T;
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new ApiError(
        'non_json',
        'Something other than your server answered, such as a Wi-Fi sign-in page or a proxy.',
        { status: response.status, maybeDone: isMutation }
      );
    }
  }

  private async fetchOnce(
    method: Method,
    path: string,
    options: RequestOptions,
    isMutation: boolean,
    binary: boolean
  ): Promise<{ response: Response; text: string }> {
    if (this.disposed) throw new ApiError('cancelled', 'This server connection was closed.');
    const explicit = options.explicit ?? isMutation;
    if (!options.open && !explicit && this.refused && Date.now() < this.askAgainAt) throw this.refused;

    const headers: Record<string, string> = { Accept: 'application/json', ...options.headers };
    if (!options.open) headers.Authorization = `Bearer ${this.token}`;
    if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey;
    let body: BodyInit | undefined;
    if (options.form) body = options.form.data;
    else if (options.raw) {
      body = options.raw.text;
      headers['Content-Type'] = options.raw.contentType;
    } else if (options.json !== undefined) {
      body = JSON.stringify(options.json);
      headers['Content-Type'] = 'application/json';
    }

    const timeoutMs = options.timeoutMs ?? (isMutation ? TIMEOUTS.mutation : TIMEOUTS.read);
    const attempts = method === 'GET' || method === 'HEAD' ? 2 : 1;

    for (let attempt = 1; ; attempt += 1) {
      const controller = new AbortController();
      let timedOut = false;
      const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, timeoutMs);
      this.controllers.add(controller);
      let response: Response;
      let text = '';
      try {
        response = await fetch(this.url(path, options.query), { method, headers, body, signal: controller.signal });
        if (!binary || (!response.ok && response.status !== 304)) text = await response.text();
      } catch {
        if (this.disposed) {
          throw new ApiError('cancelled', 'This server connection was closed.', { maybeDone: isMutation });
        }
        if (!timedOut && attempt < attempts) continue;
        // fetch cannot tell "never sent" from "dropped", so a failed mutation may have happened.
        throw new ApiError(
          timedOut ? 'timeout' : 'network',
          isMutation
            ? 'No answer from the server. It may or may not have been done; check before retrying.'
            : timedOut
              ? 'The server took too long to answer.'
              : 'Could not reach the server.',
          { maybeDone: isMutation }
        );
      } finally {
        clearTimeout(timer);
        this.controllers.delete(controller);
      }

      if (response.ok || response.status === 304) {
        if (!options.open) this.askAgain();
        return { response, text };
      }
      throw this.toError(response, text, isMutation, Boolean(options.open));
    }
  }

  private toError(response: Response, text: string, isMutation: boolean, open: boolean): ApiError {
    const status = response.status;
    let payload: unknown;
    let isJson = true;
    try {
      payload = JSON.parse(text);
    } catch {
      isJson = false;
    }
    const sentence = isJson ? serverSentence(payload) : undefined;
    const retryAfter = Number(response.headers.get('Retry-After')) || undefined;
    const busy = status === 503 && retryAfter !== undefined;
    const maybeDone = isMutation && (busy || (status >= 500 && !sentence) || !isJson);

    let kind: ApiErrorKind = status >= 500 ? 'server' : 'refused';
    if (status === 401) kind = 'unauthorized';
    else if (status === 429 && sentence?.includes('auth attempts')) kind = 'locked_out';
    else if (status === 409) kind = 'conflict';
    else if (busy) kind = 'busy';
    else if (!isJson) kind = 'non_json';

    const error = new ApiError(kind, sentence ?? `The server answered HTTP ${status}.`, {
      status,
      maybeDone,
      retryAfter,
    });
    if (!open && error.authRefused) {
      this.refused = error;
      this.askAgainAt = Date.now() + Math.max(REFUSAL_BACKOFF_MS, (retryAfter ?? 0) * 1000);
      this.onAuthRefused?.(error);
    }
    return error;
  }
}
