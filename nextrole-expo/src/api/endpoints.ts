// Typed wrappers for the server routes in SPEC.md Sec 4. Response bodies are left as JsonObject where the spec
// gives no field list; src/api/mappers.ts reads them defensively.
import type { AnswerRuleKey, ReviewActionType } from '@/types';

import { ApiClient, ApiError, TIMEOUTS, type Method, type RequestOptions } from './client';

export interface CatalogEntry {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  path: string;
  /** Set on routes this app never calls itself. */
  notCalled?: string;
}

/** All 70 routes, paths verbatim from SPEC.md Sec 4. */
export const ENDPOINT_CATALOG: ReadonlyArray<CatalogEntry> = [
  // 4.1 System, discovery and tools
  { method: 'GET', path: '/health' },
  { method: 'GET', path: '/api/v1/tools' },
  { method: 'POST', path: '/api/v1/tools/{name}' },
  { method: 'POST', path: '/mcp' },
  // 4.2 Activity, runs, queue and analytics
  { method: 'GET', path: '/api/v1/today' },
  { method: 'GET', path: '/api/v1/runs' },
  { method: 'GET', path: '/api/v1/runs/{run_id}' },
  { method: 'GET', path: '/api/v1/queue' },
  { method: 'GET', path: '/api/v1/conversion' },
  { method: 'POST', path: '/api/v1/conversion/opened' },
  { method: 'GET', path: '/api/v1/analytics/funnel' },
  { method: 'GET', path: '/api/v1/answer-sources' },
  // 4.3 Profile, guided questions and master prompt
  { method: 'GET', path: '/api/v1/profile' },
  { method: 'PUT', path: '/api/v1/profile' },
  { method: 'PATCH', path: '/api/v1/profile' },
  { method: 'GET', path: '/api/v1/profile/guided-questions' },
  { method: 'POST', path: '/api/v1/profile/guided-questions/preview' },
  { method: 'POST', path: '/api/v1/profile/guided-questions/save' },
  { method: 'GET', path: '/api/v1/master-prompt/additions' },
  { method: 'POST', path: '/api/v1/master-prompt/generate' },
  { method: 'POST', path: '/api/v1/qa/preview' },
  // 4.4 Form questions, layouts and review
  { method: 'GET', path: '/api/v1/form-questions' },
  { method: 'POST', path: '/api/v1/form-questions/answer' },
  { method: 'POST', path: '/api/v1/form-questions/custom' },
  { method: 'DELETE', path: '/api/v1/form-questions/{qid}' },
  { method: 'GET', path: '/api/v1/form-layouts' },
  { method: 'GET', path: '/api/v1/review' },
  { method: 'POST', path: '/api/v1/review/actions' },
  { method: 'POST', path: '/api/v1/review/confirm-email' },
  // 4.5 Attention, remote browser and copilot
  { method: 'POST', path: '/api/v1/browser/session' },
  { method: 'GET', path: '/api/v1/browser/session/{run_id}/attention' },
  { method: 'GET', path: '/api/v1/browser/enter', notCalled: 'Single-use ticket link opened by the browser.' },
  { method: 'GET', path: '/internal/browser-auth', notCalled: 'Proxy forward_auth check; server internal.' },
  { method: 'GET', path: '/api/v1/attention/open', notCalled: 'HMAC-signed link from a notification.' },
  { method: 'GET', path: '/api/v1/attention/answer', notCalled: 'HMAC-signed HTML answer form.' },
  { method: 'POST', path: '/api/v1/attention/answer', notCalled: 'Submitted by that signed HTML form.' },
  { method: 'GET', path: '/api/v1/attention/{rid}/image' },
  { method: 'GET', path: '/api/v1/attention/{rid}/view/frame' },
  { method: 'POST', path: '/api/v1/attention/{rid}/view/input' },
  { method: 'GET', path: '/api/v1/copilot/payload' },
  { method: 'POST', path: '/api/v1/copilot/draft-answers' },
  { method: 'POST', path: '/api/v1/copilot/answer' },
  { method: 'POST', path: '/api/v1/copilot/mark-submitted' },
  // 4.6 Resume and document vault
  { method: 'GET', path: '/api/v1/resume' },
  { method: 'POST', path: '/api/v1/resume' },
  { method: 'GET', path: '/api/v1/resume/file' },
  { method: 'POST', path: '/api/v1/resume/ats' },
  { method: 'GET', path: '/api/v1/documents' },
  { method: 'POST', path: '/api/v1/documents/{doc_type}' },
  { method: 'GET', path: '/api/v1/documents/{doc_type}/file' },
  { method: 'DELETE', path: '/api/v1/documents/{doc_type}' },
  // 4.7 Accounts, site logins and secrets
  { method: 'GET', path: '/api/v1/accounts' },
  { method: 'GET', path: '/api/v1/site-accounts' },
  { method: 'PUT', path: '/api/v1/accounts/gmail' },
  { method: 'GET', path: '/api/v1/secrets' },
  { method: 'PUT', path: '/api/v1/secrets/{name}' },
  // 4.8 Replies, Naukri alerts, WhatsApp and notifications
  { method: 'GET', path: '/api/v1/emails/replies' },
  { method: 'POST', path: '/api/v1/emails/scan' },
  { method: 'PUT', path: '/api/v1/emails/replies/{id}/draft' },
  { method: 'POST', path: '/api/v1/emails/replies/{id}/send' },
  { method: 'POST', path: '/api/v1/email_replies/{reply_id}/ignore' },
  { method: 'GET', path: '/api/v1/naukri-alerts' },
  { method: 'PUT', path: '/api/v1/naukri-alerts' },
  { method: 'POST', path: '/api/v1/naukri-alerts/sync' },
  { method: 'POST', path: '/api/v1/whatsapp/numbers' },
  { method: 'POST', path: '/api/v1/whatsapp/webhook', notCalled: 'WhatsApp gateway webhook with its own secret.' },
  { method: 'GET', path: '/api/v1/notifications/status' },
  { method: 'POST', path: '/api/v1/notifications/ntfy/setup' },
  { method: 'POST', path: '/api/v1/notifications/test' },
  { method: 'POST', path: '/api/v1/notifications/fcm-token' },
];

export type JsonObject = Record<string, unknown>;

export interface ToolResult {
  tool: string;
  is_error: boolean;
  result: JsonObject;
}

export interface FileUpload {
  uri: string;
  name: string;
  type: string;
  size?: number;
}

/** Tools that only read: sent without an Idempotency-Key. */
const READ_TOOLS = new Set([
  'hub_status',
  'attention_list',
  'alarm_list',
  'list_jobs',
  'list_hr_contacts',
  'search_results',
  'tracker_report',
  'whatsapp_status',
  'waiting_decisions',
  'whatsapp_contacts',
]);

const LONG_TOOLS = new Set([
  'autopilot_stop',
  'cancel_run',
  'guard_job_posting',
  'apply_to_jobs',
  'apply_jobs',
  'career_apply',
  'autopilot_run',
  'alarm_run_now',
  'login_platform',
  'unlink_platform',
  'job_detail',
  'job_match',
  'send_email',
  'whatsapp_link',
  'whatsapp_unlink',
  'whatsapp_import_numbers',
]);

const SLOW_TOOLS = new Set([
  'search_jobs',
  'multi_board_search',
  'lead_finder_search',
  'find_contact',
  'find_company_emails',
  'mailscout_find_emails',
  'verdict_email_tool',
  'verify_email',
  'compose_email',
  'tailor_application',
  'generate_linkedin_pitch',
  'send_hr_emails',
  'resume_to_profile',
  'verify_resume_pdf',
]);

const id = (value: string | number) => encodeURIComponent(String(value));

function upload(files: Record<string, FileUpload | undefined>, fields: Record<string, string> = {}) {
  const data = new FormData();
  const parts: string[] = [];
  for (const [key, value] of Object.entries(fields)) {
    data.append(key, value);
    parts.push(`${key}=${value}`);
  }
  for (const [key, file] of Object.entries(files)) {
    if (!file) continue;
    // React Native reads the file from its uri when the request is sent.
    data.append(key, { uri: file.uri, name: file.name, type: file.type } as unknown as Blob);
    parts.push(`${key}:${file.uri}:${file.size ?? 0}`);
  }
  return { data, digest: parts.join('&') };
}

/** Older servers answer 404/405 for optional reads; that means "not available", not a failure. */
async function ifKnown<T>(work: Promise<T>): Promise<T | null> {
  try {
    return await work;
  } catch (error) {
    if (error instanceof ApiError && (error.status === 404 || error.status === 405)) return null;
    throw error;
  }
}

export interface ListJobsArgs {
  statuses?: string[];
  status?: string;
  min_score?: number;
  needs_review?: boolean;
  exclude_failed?: boolean;
  active_only?: boolean;
  ready_only?: boolean;
  job_ids?: number[];
  run_id?: string;
  limit?: number;
  offset?: number;
  sort?: 'newest' | 'score';
}

export interface ListJobsReply {
  counts: Record<string, number>;
  jobs: JsonObject[];
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  next_offset: number | null;
}

export interface GlobalSearchArgs {
  query?: string;
  location?: string;
  locations?: string[];
  sites?: string[];
  hours_old?: number;
  per_search?: number;
  auto_apply?: boolean;
  apply_limit?: number;
  dry_run?: boolean;
  career_urls?: string[];
}

export function createEndpoints(client: ApiClient) {
  const get = <T = JsonObject>(path: string, options?: RequestOptions) => client.request<T>('GET', path, options);
  const call = <T = JsonObject>(method: Method, path: string, options?: RequestOptions) =>
    client.request<T>(method, path, options);
  const status = { timeoutMs: TIMEOUTS.status };
  const long = { timeoutMs: TIMEOUTS.long };
  const slow = { timeoutMs: TIMEOUTS.slow };

  /** Throws ApiError when the tool reports is_error. */
  const tool = async <T = JsonObject>(
    name: string,
    args: JsonObject = {},
    options: Pick<RequestOptions, 'idempotencyKey'> = {}
  ): Promise<T> => {
    const read = READ_TOOLS.has(name);
    const timeoutMs = LONG_TOOLS.has(name)
      ? TIMEOUTS.long
      : SLOW_TOOLS.has(name)
        ? TIMEOUTS.slow
        : name === 'hub_status' || name === 'attention_list'
          ? TIMEOUTS.status
          : read
            ? TIMEOUTS.read
            : TIMEOUTS.mutation;
    const reply = await call<ToolResult>('POST', `/api/v1/tools/${id(name)}`, {
      ...options,
      json: args,
      read,
      timeoutMs,
    });
    if (reply?.is_error) {
      const message = reply.result?.error;
      throw new ApiError('refused', typeof message === 'string' ? message : `${name} failed.`, { status: 200 });
    }
    return reply?.result as T;
  };

  return {
    // 4.1
    health: () => get<{ ok: boolean; version?: string; tools?: number }>('/health', { ...status, open: true }),
    warmUp: () =>
      get('/health', { ...status, open: true }).then(
        () => true,
        () => false
      ),
    listTools: () => get<{ tools: JsonObject[] }>('/api/v1/tools', status),
    callTool: tool,
    mcp: (message: JsonObject | JsonObject[]) => call('POST', '/mcp', { json: message }),

    // Typed tool helpers matching backend/hub and mobile/lib/api/client.dart
    listJobs: (args: ListJobsArgs = {}) => tool<ListJobsReply>('list_jobs', args as unknown as JsonObject),
    globalSearch: (args: GlobalSearchArgs) => tool<JsonObject>('global_search', args as unknown as JsonObject),
    searchResults: (runId: string) => tool<JsonObject>('search_results', { run_id: runId }),
    jobMatch: (jobId: number) => tool<JsonObject>('job_match', { job_id: jobId }),
    composeEmail: (args: {
      job_id?: number;
      title?: string;
      company?: string;
      jd_text?: string;
      source?: string;
      cold?: boolean;
    }) => tool<JsonObject>('compose_email', args as unknown as JsonObject),
    findContact: (args: {
      job_id?: number;
      company?: string;
      jd_text?: string;
      website?: string;
      probe?: boolean;
    }) => tool<JsonObject>('find_contact', args as unknown as JsonObject),
    generateLinkedinPitch: (args: {
      job_id?: number;
      title?: string;
      company?: string;
      jd_text?: string;
      recruiter?: string;
    }) => tool<JsonObject>('generate_linkedin_pitch', args as unknown as JsonObject),
    reviewApplication: (args: { job_id: number; task_id?: number; outcome: string; note?: string }) =>
      tool<JsonObject>('review_application', args as unknown as JsonObject),
    addHrContact: (args: {
      email: string;
      source_url: string;
      role?: string;
      company?: string;
      city?: string;
      post_asks_for_resume?: boolean;
    }) => tool<JsonObject>('add_hr_contact', args as unknown as JsonObject),
    verifyEmail: (email: string) => tool<JsonObject>('verify_email', { email }),
    sendHrEmails: (args: { dry_run?: boolean; limit?: number; post_recipients?: string[] } = {}) =>
      tool<JsonObject>('send_hr_emails', args as unknown as JsonObject),
    runAlarm: (alarmId: string) => tool<JsonObject>('alarm_run_now', { id: alarmId }),

    // 4.2
    today: () => get('/api/v1/today'),
    runs: (limit = 30) => get<{ runs: JsonObject[] }>('/api/v1/runs', { query: { limit } }),
    run: (runId: string, tail = 120) => get(`/api/v1/runs/${id(runId)}`, { ...status, query: { tail } }),
    queue: () => get<{ running: JsonObject[]; queued: JsonObject[]; max_parallel: number }>('/api/v1/queue'),
    conversion: () => get('/api/v1/conversion'),
    conversionOpened: (taskId: number) => call('POST', '/api/v1/conversion/opened', { json: { task_id: taskId } }),
    funnel: () => get('/api/v1/analytics/funnel'),
    answerSources: (days = 30) => ifKnown(get('/api/v1/answer-sources', { query: { days } })),

    // 4.3
    profile: () => get('/api/v1/profile'),
    putProfile: (yaml: string, version?: string) =>
      call('PUT', '/api/v1/profile', {
        ...long,
        raw: { text: yaml, contentType: 'application/yaml' },
        headers: version ? { 'If-Match': version } : undefined,
      }),
    saveProfileJson: (data: JsonObject) => call('PUT', '/api/v1/profile', { ...long, json: data }),
    patchProfile: (patch: JsonObject, version?: string) =>
      call('PATCH', '/api/v1/profile', { ...long, json: patch, headers: version ? { 'If-Match': version } : undefined }),
    setAnswerRule: (key: AnswerRuleKey, value: boolean | null) =>
      call('PATCH', '/api/v1/profile', { ...long, json: { answer_rules: { [key]: value } } }),
    guidedQuestions: () => ifKnown(get('/api/v1/profile/guided-questions')),
    previewGuided: (answers: JsonObject) =>
      call('POST', '/api/v1/profile/guided-questions/preview', { json: { answers }, read: true }),
    saveGuided: (answers: JsonObject, review: string) =>
      call('POST', '/api/v1/profile/guided-questions/save', { ...long, json: { answers, review } }),
    promptAdditions: (query: { company?: string; location?: string; global_only?: boolean } = {}) =>
      ifKnown(get('/api/v1/master-prompt/additions', { query })),
    generatePrompt: (body: { brief?: string; existing_prompt?: string }) =>
      call('POST', '/api/v1/master-prompt/generate', { ...slow, json: body }),
    previewAnswer: (body: JsonObject & { question: string }) => call('POST', '/api/v1/qa/preview', { ...slow, json: body }),

    // 4.4
    formQuestions: (all = false) =>
      get<{ questions: JsonObject[] }>('/api/v1/form-questions', { query: { all: all || undefined } }),
    answerFormQuestion: (questionId: number, answer: string, country?: string) =>
      call<{ saved: boolean; declined?: boolean }>('POST', '/api/v1/form-questions/answer', {
        json: { id: questionId, answer, country },
      }),
    addCustomAnswer: (question: string, answer: string) =>
      call('POST', '/api/v1/form-questions/custom', { json: { question, answer } }),
    deleteFormQuestion: (questionId: number) =>
      call<{ deleted: boolean }>('DELETE', `/api/v1/form-questions/${id(questionId)}`),
    formLayouts: (query: { limit?: number; ats?: string; host?: string } = {}) => get('/api/v1/form-layouts', { query }),
    review: () => get<{ counts: JsonObject; items: JsonObject[] }>('/api/v1/review'),
    reviewAction: (body: {
      action: ReviewActionType;
      job_ids: number[];
      dry_run?: boolean;
      task_ids?: Record<string, number>;
    }, idempotencyKey?: string) =>
      call<{ done: number[]; skipped: Array<{ job_id: number; reason: string }>; run_id?: string }>(
        'POST',
        '/api/v1/review/actions',
        { ...long, json: body, idempotencyKey }
      ),
    confirmEmail: () => call('POST', '/api/v1/review/confirm-email', slow),

    // 4.5
    browserSession: (platform: 'linkedin' | 'naukri' | 'indeed', mode: 'vnc' | 'inapp' = 'inapp') =>
      call('POST', '/api/v1/browser/session', { ...long, json: { platform, mode } }),
    browserSessionAttention: (runId: string) => get(`/api/v1/browser/session/${id(runId)}/attention`, status),
    // Binary: pass this source to expo-image with cachePolicy="none". Never written to disk.
    attentionImageSource: (rid: number) => ({
      uri: client.url(`/api/v1/attention/${id(rid)}/image`),
      headers: client.authHeaders(),
    }),
    viewFrame: (rid: number, query: { wait_ms?: number; q?: 'low' | 'auto' | 'high'; w?: number } = {}, etag?: string) =>
      client.raw('GET', `/api/v1/attention/${id(rid)}/view/frame`, {
        query,
        headers: etag ? { 'If-None-Match': etag } : undefined,
        timeoutMs: 12_000 + (query.wait_ms ?? 0),
        read: true,
      }),
    viewInput: (rid: number, commands: JsonObject[], seq: number, idempotencyKey?: string) => {
      // create_account is irreversible and replayable; ordinary input is deduplicated by seq.
      const createsAccount = commands.some((c) => c.type === 'create_account');
      return call('POST', `/api/v1/attention/${id(rid)}/view/input`, {
        timeoutMs: 12_000,
        idempotencyKey,
        json: createsAccount ? { type: 'create_account' } : { commands, seq },
      });
    },
    copilotPayload: (jobId: number) => get('/api/v1/copilot/payload', { query: { job_id: jobId } }),
    copilotDraft: (jobId: number, questions: JsonObject[]) =>
      call('POST', '/api/v1/copilot/draft-answers', { ...slow, json: { job_id: jobId, questions } }),
    copilotAnswer: (jobId: number, question: JsonObject, answer: unknown, save: boolean) =>
      call('POST', '/api/v1/copilot/answer', {
        timeoutMs: TIMEOUTS.read,
        json: { job_id: jobId, question, answer, save },
      }),
    markSubmitted: (jobId: number, taskId?: number, url?: string, idempotencyKey?: string) =>
      call('POST', '/api/v1/copilot/mark-submitted', { json: { job_id: jobId, task_id: taskId, url }, idempotencyKey }),

    // 4.6
    resume: () => get('/api/v1/resume'),
    uploadResume: (
      file: FileUpload,
      query: { update_profile?: boolean; replace_search?: boolean; sync_naukri?: boolean } = {}
    ) => call('POST', '/api/v1/resume', { ...slow, query, form: upload({ file }) }),
    resumeFile: () => client.raw('GET', '/api/v1/resume/file', { read: true, explicit: true, timeoutMs: TIMEOUTS.long }),
    resumeFileSource: () => ({ uri: client.url('/api/v1/resume/file'), headers: client.authHeaders() }),
    atsCheck: (keywords: string, file?: FileUpload) =>
      call('POST', '/api/v1/resume/ats', { ...long, form: upload({ file }, { keywords }) }),
    documents: () => get<{ documents: JsonObject[]; max_bytes: number }>('/api/v1/documents'),
    uploadDocument: (docType: string, file: FileUpload) =>
      call('POST', `/api/v1/documents/${id(docType)}`, { ...slow, form: upload({ file }) }),
    documentFileSource: (docType: string) => ({
      uri: client.url(`/api/v1/documents/${id(docType)}/file`),
      headers: client.authHeaders(),
    }),
    deleteDocument: (docType: string, idempotencyKey?: string) =>
      call<{ deleted: boolean }>('DELETE', `/api/v1/documents/${id(docType)}`, { idempotencyKey }),

    // 4.7
    accounts: () => get('/api/v1/accounts'),
    siteAccounts: () => get<{ accounts: JsonObject[] }>('/api/v1/site-accounts'),
    saveGmail: (email: string, appPassword: string, test = true) =>
      call('PUT', '/api/v1/accounts/gmail', { ...long, json: { email, app_password: appPassword, test } }),
    secrets: () => get('/api/v1/secrets'),
    putSecret: (name: string, value: string) => call('PUT', `/api/v1/secrets/${id(name)}`, { json: { value } }),

    // 4.8
    replies: (query: { status?: string; limit?: number } = {}) =>
      get<{ replies: JsonObject[] }>('/api/v1/emails/replies', { query }),
    scanInbox: () => call('POST', '/api/v1/emails/scan', slow),
    saveReplyDraft: (replyId: number, draft: string) =>
      call('PUT', `/api/v1/emails/replies/${id(replyId)}/draft`, { json: { draft } }),
    sendReply: (
      replyId: number,
      body: { draft?: string; attach_resume?: boolean; expected_recipient?: string },
      idempotencyKey?: string
    ) =>
      call('POST', `/api/v1/emails/replies/${id(replyId)}/send`, { ...long, json: body, idempotencyKey }),
    ignoreReply: (replyId: number) => call('POST', `/api/v1/email_replies/${id(replyId)}/ignore`),
    naukriAlerts: () => get('/api/v1/naukri-alerts', status),
    setNaukriAlerts: (enabled: boolean) => call('PUT', '/api/v1/naukri-alerts', { ...status, json: { enabled } }),
    syncNaukriAlerts: () => call('POST', '/api/v1/naukri-alerts/sync', { timeoutMs: 60_000 }),
    importWhatsAppNumbers: (file: FileUpload, query: { company?: string; default_country_code?: string } = {}) =>
      call('POST', '/api/v1/whatsapp/numbers', { ...slow, query, form: upload({ file }) }),
    notificationStatus: () => get('/api/v1/notifications/status'),
    setupNtfy: (rotate = false, idempotencyKey?: string) =>
      call('POST', '/api/v1/notifications/ntfy/setup', { json: { rotate }, idempotencyKey }),
    testNotification: () => call('POST', '/api/v1/notifications/test', long),
    registerFcmToken: (token: string) =>
      call<{ saved: boolean }>('POST', '/api/v1/notifications/fcm-token', {
        ...status,
        json: { token, platform: 'android' },
      }),
  };
}

export type Endpoints = ReturnType<typeof createEndpoints>;
