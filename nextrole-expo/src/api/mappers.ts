// Defensive server-JSON to UI-model mapping. Unknown or missing fields become neutral values, never invented ones.
import type {
  AttentionItem,
  AttentionKind,
  FormQuestion,
  HrContact,
  Job,
  JobDisplay,
  JobPipelineStatus,
  NeedCategory,
  PlatformName,
  RecruiterReply,
  RunStatus,
  RunSummary,
} from '@/types';

type Obj = Record<string, unknown>;

const obj = (v: unknown): Obj => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown, fallback = ''): string => (typeof v === 'string' ? v : fallback);
const num = (v: unknown, fallback = 0): number => (Number.isFinite(Number(v)) ? Number(v) : fallback);
const oneOf = <T extends string>(v: unknown, allowed: readonly T[], fallback: T): T =>
  allowed.includes(v as T) ? (v as T) : fallback;

/** Server times are ISO strings or epoch seconds. */
const time = (v: unknown): string => (typeof v === 'number' && v > 0 ? new Date(v * 1000).toISOString() : str(v));

/** Accepts either a bare array or `{ [key]: [...] }`. */
export function listOf(payload: unknown, ...keys: string[]): Obj[] {
  if (Array.isArray(payload)) return payload.map(obj);
  for (const key of keys) {
    const list = obj(payload)[key];
    if (Array.isArray(list)) return list.map(obj);
  }
  return [];
}

export interface ListJobsMeta {
  total: number;
  counts: Record<string, number>;
  hasMore: boolean;
  nextOffset: number | null;
}

export function mapListJobsMeta(payload: unknown): ListJobsMeta {
  const root = obj(payload);
  const rawCounts = obj(root.counts);
  const counts: Record<string, number> = {};
  for (const [key, value] of Object.entries(rawCounts)) {
    const n = Number(value);
    if (Number.isFinite(n)) counts[key] = n;
  }
  const list = listOf(payload, 'jobs', 'items');
  const totalRaw = Number(root.total);
  const nextRaw = root.next_offset === null || root.next_offset === undefined ? null : Number(root.next_offset);
  return {
    total: Number.isFinite(totalRaw) ? totalRaw : list.length,
    counts,
    hasMore: root.has_more === true,
    nextOffset: nextRaw !== null && Number.isFinite(nextRaw) ? nextRaw : null,
  };
}

function stringList(value: unknown): string[] {
  if (Array.isArray(value)) return value.map((s) => String(s).trim()).filter(Boolean);
  if (typeof value === 'string' && value.trim()) return value.split(',').map((s) => s.trim()).filter(Boolean);
  return [];
}

export function mapDuplicateOf(value: unknown): Job['duplicate_of'] {
  const d = obj(value);
  if (!Object.keys(d).length) return undefined;
  const idVal = Number(d.job_id ?? d.id);
  const out: NonNullable<Job['duplicate_of']> = {
    job_id: Number.isFinite(idVal) && idVal > 0 ? idVal : undefined,
    title: str(d.title) || undefined,
    company: str(d.company) || undefined,
    message: str(d.message) || undefined,
  };
  return Object.values(out).some((v) => v !== undefined) ? out : undefined;
}

const PLATFORMS: readonly PlatformName[] = ['linkedin', 'naukri', 'indeed', 'wellfound', 'direct'];
const STATUSES: readonly JobPipelineStatus[] = [
  'new', 'scored', 'previewed', 'queued', 'running', 'retryable', 'applied', 'already_applied', 'emailed', 'replied',
  'error', 'failed', 'skip', 'closed',
];

/** Server states the pipeline has no status for. Each one waits for the owner, so none may offer Apply. */
const STATE_DISPLAY: Record<string, JobDisplay> = {
  form_unconfirmed: { state: 'check_sent', label: 'Check if sent', action: 'confirm_sent' },
  form_submitted: { state: 'check_sent', label: 'Check if sent', action: 'confirm_sent' },
  needs_review: { state: 'check_sent', label: 'Check if sent', action: 'confirm_sent' },
  requires_input: { state: 'requires_input', label: 'Needs your answers', action: 'answer' },
  human_check: { state: 'human_check', label: 'Human check', action: 'solve_on_site' },
  login_required: { state: 'sign_in', label: 'Sign in needed', action: 'sign_in' },
};

const NEED_OF: Partial<Record<JobDisplay['state'], NeedCategory>> = {
  check_sent: 'check_sent',
  requires_input: 'answer',
  company_site: 'company_site',
  human_check: 'human_check',
  sign_in: 'sign_in',
};

export const needOf = (display: JobDisplay): NeedCategory | undefined => NEED_OF[display.state];

/** Apply is offered only when both the pipeline status and the server's own next action allow it. */
export function canApply(job: Job): boolean {
  const open = job.status === 'new' || job.status === 'scored' || job.status === 'previewed' || job.status === 'retryable';
  const offered = job.display.action === 'apply' || job.display.action === 'retry';
  return open && offered && !job.need && !job.active_run_id && job.submission_confirmed !== true && job.guard.safe;
}

const DISPLAY: Record<JobPipelineStatus, JobDisplay> = {
  new: { state: 'ready', label: 'Ready to apply', action: 'apply' },
  scored: { state: 'ready', label: 'Ready to apply', action: 'apply' },
  previewed: { state: 'previewed', label: 'Preview only', action: 'apply' },
  queued: { state: 'running', label: 'Applying…', action: 'view_progress' },
  running: { state: 'running', label: 'Applying…', action: 'view_progress' },
  retryable: { state: 'retryable', label: 'Will retry later', action: 'retry' },
  applied: { state: 'applied', label: 'Applied', action: 'view' },
  already_applied: { state: 'already_applied', label: 'Applied earlier', action: 'view' },
  emailed: { state: 'emailed', label: 'Emailed HR', action: 'view' },
  replied: { state: 'emailed', label: 'Replied', action: 'view' },
  error: { state: 'failed', label: 'Failed', action: 'view_reason' },
  failed: { state: 'failed', label: 'Failed', action: 'view_reason' },
  skip: { state: 'skipped', label: 'Skipped', action: 'view' },
  closed: { state: 'closed', label: 'Job closed', action: 'archive' },
};

export function mapStopped(value: unknown): Job['stopped'] {
  const s = obj(value);
  if (!str(s.what)) return undefined;
  return {
    answered: num(s.answered),
    answers_kept: s.answers_kept === true,
    site_words: str(s.site_words) || undefined,
    what: str(s.what),
    sent: s.sent === 'maybe' ? 'maybe' : 'no',
    options: (Array.isArray(s.options) ? s.options : []) as NonNullable<Job['stopped']>['options'],
    retry_blocked: str(s.retry_blocked) || undefined,
  };
}

function mapExpect(value: unknown): AttentionItem['expect'] {
  let parsed = value;
  if (typeof value === 'string') {
    try {
      parsed = JSON.parse(value);
    } catch {
      return undefined;
    }
  }
  const e = obj(parsed);
  const choices = Array.isArray(e.choices) ? e.choices.map(String).filter(Boolean) : [];
  const suggest = obj(e.suggest);
  const out: NonNullable<AttentionItem['expect']> = {
    max: e.max === undefined || e.max === null || !Number.isFinite(Number(e.max)) ? undefined : Number(e.max),
    choices: choices.length ? choices : undefined,
    multi: e.multi === true || undefined,
    suggest: str(suggest.answer)
      ? { asked: str(suggest.asked), question: str(suggest.question), answer: str(suggest.answer) }
      : undefined,
  };
  return Object.values(out).some((v) => v !== undefined) ? out : undefined;
}

export function mapJob(raw: Obj): Job {
  const source = str(raw.platform) || str(raw.source);
  const company = str(raw.company, 'Unknown company');
  const location = str(raw.location);
  const wasRunning = raw.status === 'was_running';
  // A saved 'was in progress' job stays non-actionable: no apply and no skip until the server answers.
  // application_state is the server's effective state; the bare status can lag behind a run.
  const state = wasRunning ? '' : str(raw.application_state);
  const status: JobPipelineStatus = wasRunning
    ? 'running'
    : oneOf(state, STATUSES, oneOf(raw.status, STATUSES, 'scored'));
  const shown = obj(raw.application_display ?? raw.display);
  const unknownState = state !== '' && !STATUSES.includes(state as JobPipelineStatus) && state !== 'cancelled';
  const fallback: JobDisplay = wasRunning
    ? { state: 'was_running', label: 'Was in progress', action: 'view' }
    : unknownState
      ? (STATE_DISPLAY[state] ?? { state: 'check_sent', label: 'Check status', action: 'view' })
      : DISPLAY[status];
  const display: JobDisplay = typeof shown.state === 'string' ? ({ ...fallback, ...shown } as JobDisplay) : fallback;
  const outcome = obj(raw.application_outcome);
  const waiting = obj(raw.waiting_for);
  const retry = obj(raw.retry);
  const undo = obj(raw.undo);
  const running = status === 'running' || status === 'queued';
  const guard = obj(raw.guard);
  const checked = typeof guard.safe === 'boolean';
  const matched = stringList(raw.matched ?? raw.matched_skills);
  const missing = stringList(raw.missing_skills ?? raw.skills_not_found_in_resume ?? raw.missing);
  return {
    id: num(raw.job_id ?? raw.id),
    title: str(raw.title, 'Untitled role'),
    company,
    location,
    work_mode: /remote/i.test(location) ? 'remote' : /hybrid/i.test(location) ? 'hybrid' : 'onsite',
    platform: oneOf(source, PLATFORMS, 'direct'),
    url: str(raw.url),
    apply_url: str(raw.apply_url) || undefined,
    handoff_url: str(raw.handoff_url) || undefined,
    posted_at: str(raw.posted) || str(raw.found_at),
    discovered_at: str(raw.found_at),
    status,
    display,
    score: Math.round(num(raw.score)),
    experience_range: str(raw.experience_range, 'Not stated'),
    description: str(raw.description),
    matched_skills: matched,
    missing_skills: missing,
    match_notes: str(raw.reason),
    need: running || status === 'skip' || status === 'closed' ? undefined : needOf(display),
    latest_task_id: num(raw.application_task_id) || undefined,
    active_run_id: wasRunning ? undefined : str(raw.active_run_id) || undefined,
    waiting_for: !wasRunning && str(waiting.text) ? (waiting as unknown as Job['waiting_for']) : undefined,
    retry: str(retry.text) ? (retry as unknown as Job['retry']) : undefined,
    undo: str(undo.action) ? (undo as unknown as Job['undo']) : undefined,
    stopped: mapStopped(raw.stopped),
    reason: str(outcome.reason) || undefined,
    duplicate_of: mapDuplicateOf(raw.duplicate_of),
    application_method: str(raw.application_method) || undefined,
    manual_employer_link: raw.manual_employer_link === true || undefined,
    employer_url: str(raw.employer_url) || undefined,
    board_url: str(raw.board_url) || undefined,
    can_reopen_form: raw.can_reopen_form === true || undefined,
    likely_not_sent: raw.likely_not_sent === true || undefined,
    not_sent: raw.not_sent === true || undefined,
    guard: {
      safe: checked ? guard.safe === true : true,
      checked,
      flags: Array.isArray(guard.flags) ? guard.flags.map(String) : [],
      summary: checked ? str(guard.summary) : 'This posting has not been checked on this phone.',
    },
    submission_confirmed: raw.submission_confirmed === true || outcome.submission_confirmed === true,
    logo_initials: company.slice(0, 2).toUpperCase(),
  };
}

export function mapReply(raw: Obj): RecruiterReply {
  const from = str(raw.from_email) || str(raw.sender) || str(raw.from_addr);
  const body = str(raw.incoming_body) || str(raw.body) || str(raw.snippet);
  return {
    id: num(raw.id),
    from_name: str(raw.from_name) || from,
    from_email: from,
    company: str(raw.company),
    job_id: raw.job_id ? num(raw.job_id) : undefined,
    job_title: str(raw.job_title) || undefined,
    subject: str(raw.subject),
    received_at: str(raw.received_at) || str(raw.created_at),
    snippet: str(raw.snippet) || body.slice(0, 140),
    incoming_body: body,
    draft: str(raw.draft) || str(raw.draft_reply),
    attach_resume: raw.attach_resume === true || raw.attach_resume === 1,
    status: oneOf(raw.status, ['pending_review', 'sending', 'sent', 'send_uncertain', 'ignored'], 'send_uncertain'),
  };
}

export function mapContact(raw: Obj, index: number): HrContact {
  return {
    id: num(raw.id, index + 1),
    name: str(raw.name) || str(raw.email),
    email: str(raw.email),
    company: str(raw.company),
    role: str(raw.role),
    city: str(raw.city),
    confidence: oneOf(raw.confidence, ['low', 'medium', 'high'], 'low'),
    status: oneOf(raw.status, ['verified', 'new', 'emailed', 'replied', 'bounced', 'suppressed'], 'new'),
    source_url: str(raw.source_url),
  };
}

export function mapQuestion(raw: Obj): FormQuestion {
  const id = num(raw.id);
  const answer = str(raw.answer);
  const options = Array.isArray(raw.options) ? raw.options.map((x) => String(x)).filter(Boolean) : undefined;
  return {
    id,
    live: raw.live === true || id < 0,
    question: str(raw.question) || str(raw.label),
    hint: str(raw.hint) || str(raw.context) || undefined,
    answer,
    job_id: raw.job_id ? num(raw.job_id) : undefined,
    scope: str(raw.scope) || undefined,
    options: options && options.length ? options : undefined,
    multi: raw.multi === true || undefined,
    max_chars: 1000,
    updated_at: str(raw.updated_at) || str(raw.seen),
    status: answer ? 'answered' : 'pending',
  };
}

export function mapAttention(raw: Obj): AttentionItem {
  const job = obj(raw.job);
  // attention_list replaces `expires` with `minutes_left`, rounded down: 0 still means up to 59 seconds.
  const exact = time(raw.expires);
  const minutes = exact ? undefined : Math.max(0, num(raw.minutes_left));
  const expires = exact || new Date(Date.now() + ((minutes ?? 0) + 1) * 60_000).toISOString();
  const expect = mapExpect(raw.expect);
  return {
    id: num(raw.id),
    kind: oneOf<AttentionKind>(raw.kind, ['otp', 'question', 'login', 'human_check'], 'question'),
    site: str(raw.site),
    url: str(raw.url),
    job_id: job.id ? num(job.id) : undefined,
    job_title: str(job.title) || str(raw.job) || undefined,
    company: str(job.company) || undefined,
    reason: str(raw.reason),
    status: oneOf(raw.status, ['open', 'done', 'skipped', 'expired'], 'open'),
    created_at: time(raw.created),
    expires_at: expires,
    has_image: raw.has_image === true,
    qtype: oneOf(raw.qtype, ['', 'captcha', 'checkbox_group', 'radio'], ''),
    run_id: str(raw.run_id),
    location: str(raw.location) || undefined,
    expect,
    options: expect?.choices,
    minutes_left: minutes,
  };
}

export function mapRun(raw: Obj): RunSummary {
  const state = str(raw.state) || str(raw.status);
  const status: RunStatus =
    raw.queued === true || state === 'queued'
      ? 'queued'
      : raw.running === true || state === 'running'
        ? 'running'
        : state === 'cancelled'
          ? 'cancelled'
          : state === 'ok' || state === 'completed'
            ? 'completed'
            : 'failed';
  const kind = str(raw.kind) || str(raw.tool, 'run');
  const outcomes = listOf(raw.application_outcomes);
  return {
    run_id: str(raw.run_id),
    title: str(raw.title) || kind.replace(/[-_]+/g, ' '),
    tool: kind,
    status,
    dry_run: raw.dry_run !== false,
    // Summaries without counters still list one outcome per job.
    done: num(raw.done ?? outcomes.filter((o) => !['queued', 'running'].includes(str(o.state))).length),
    total: num(raw.total ?? outcomes.length),
    started_at: str(raw.started) || str(raw.queued_at),
    updated_at: new Date().toISOString(),
    can_stop: status === 'running' || status === 'queued',
  };
}
