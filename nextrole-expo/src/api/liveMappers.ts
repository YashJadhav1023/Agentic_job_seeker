// Server JSON to UI models for the slices beyond jobs/replies/contacts/questions (see mappers.ts). Shapes follow the
// hub's api.py; every field is read defensively, and unknown values become neutral ones, never invented ones.
import type {
  AccountsOverview,
  Alarm,
  AlarmDay,
  AlarmTask,
  AnalyticsFunnel,
  AnswerRulesMap,
  AnswerSource,
  AnswerSourcesReport,
  AtsBreakdownItem,
  AtsResult,
  ConversionReport,
  DocumentItem,
  FormLayout,
  GuidedQuestion,
  GuidedQuestionType,
  Job,
  NaukriAlertSettings,
  NotificationStatus,
  PausedService,
  PlatformName,
  PromptAddition,
  ResumeMeta,
  RunDetail,
  RunOutcomeRow,
  SecretName,
  SecretStatus,
  SiteAccount,
  Tool,
  ToolCategory,
  ToolParamSchema,
  UserProfile,
  WaitingDecision,
  WhatsAppContact,
  WhatsAppStatus,
} from '@/types';

import { listOf, mapDuplicateOf, mapJob, mapRun, mapStopped, needOf } from './mappers';

type Obj = Record<string, unknown>;

export const asObj = (v: unknown): Obj => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown, fallback = ''): string =>
  typeof v === 'string' ? v : typeof v === 'number' ? String(v) : fallback;
const num = (v: unknown, fallback = 0): number =>
  v !== null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : fallback;
const limit = (v: unknown): number | null => (v === null || v === undefined || v === '' ? null : num(v));
const strings = (v: unknown): string[] => (Array.isArray(v) ? v.map((x) => str(x)).filter(Boolean) : []);
const oneOf = <T extends string>(v: unknown, allowed: readonly T[], fallback: T): T =>
  allowed.includes(v as T) ? (v as T) : fallback;

// ---- Tools ----

const CATEGORY: Array<[RegExp, ToolCategory]> = [
  [/^(hub_status|run_status|queue_status|tracker_report|scheduler_status|attention_|waiting_decisions|alarm_list)/, 'Status'],
  [/^(search_|global_search|multi_board|career_(scan|page)|scan_hiring|job_|list_jobs|hiring_post|guard_job)/, 'Discover jobs'],
  [/^(apply_|career_apply|login_platform|unlink_platform|review_application|prepare_linkedin|tailor_|sync_resume|resume_|verify_resume|form_)/, 'Apply'],
  [/^(autopilot_|alarm_)/, 'Autopilot'],
  [/(contact|_email|emails|lead_finder)/, 'Find contacts'],
  [/^(send_|whatsapp_|compose_|generate_linkedin)/, 'Outreach'],
];

const NATIVE_ROUTES: Record<string, string> = {
  hub_status: '/(tabs)/home',
  run_status: '/(tabs)/home/runs',
  queue_status: '/(tabs)/home/runs',
  tracker_report: '/(tabs)/home/analytics',
  waiting_decisions: '/(tabs)/home/decisions',
  attention_list: '/attention',
  alarm_list: '/(tabs)/agent/alarms',
  list_jobs: '/(tabs)/jobs',
  list_hr_contacts: '/(tabs)/jobs/contacts',
  whatsapp_status: '/(tabs)/jobs/whatsapp',
  form_questions: '/(tabs)/agent/questions',
};

const OUTBOUND = new Set([
  'apply_jobs', 'apply_to_jobs', 'career_apply', 'autopilot_run', 'send_hr_emails', 'send_email', 'whatsapp_send',
  'sync_resume', 'alarm_run_now', 'retry_outage_jobs',
]);

export function mapTool(raw: Obj): Tool {
  const name = str(raw.name);
  const schema = asObj(raw.inputSchema);
  const annotations = asObj(raw.annotations);
  const properties: Record<string, ToolParamSchema> = {};
  for (const [key, value] of Object.entries(asObj(schema.properties))) {
    const p = asObj(value);
    const type = str(p.type);
    properties[key] = {
      type: type === 'integer' ? 'number' : oneOf(type, ['string', 'number', 'boolean', 'array', 'object'], 'string'),
      description: str(p.description),
      default: p.default as ToolParamSchema['default'],
      enum: Array.isArray(p.enum) ? p.enum.map((x) => str(x)) : undefined,
    };
  }
  const readOnly = annotations.readOnlyHint === true;
  const destructive = annotations.destructiveHint === true;
  const acceptsDryRun = 'dry_run' in properties;
  return {
    name,
    category: CATEGORY.find(([pattern]) => pattern.test(name))?.[1] ?? 'Other',
    description: str(raw.description),
    readOnly,
    destructive,
    idempotent: annotations.idempotentHint === true,
    openWorld: annotations.openWorldHint === true,
    acceptsDryRun,
    goesOut: !readOnly && (OUTBOUND.has(name) || (destructive && acceptsDryRun)),
    required: strings(schema.required),
    properties,
    nativeRoute: NATIVE_ROUTES[name],
  };
}

// ---- Profile ----

export function mapProfile(
  payload: unknown,
  additions: string[] = [],
  promptAdditions?: PromptAddition[]
): UserProfile {
  const root = asObj(payload);
  const p = asObj(root.profile);
  const applicant = asObj(p.applicant);
  const pay = asObj(p.compensation);
  const search = asObj(p.search);
  const limits = asObj(p.limits);
  const outreach = asObj(p.hr_outreach);
  const auto = asObj(p.autopilot);
  const safety = asObj(p.safety);
  const rules = asObj(p.answer_rules);
  const filter = asObj(root.title_filter);
  const rule = (key: string) => (typeof rules[key] === 'boolean' ? (rules[key] as boolean) : null);
  const answerRules: AnswerRulesMap = {
    relatives_at_company: rule('relatives_at_company'),
    worked_at_company_before: rule('worked_at_company_before'),
    office_days_in_my_cities: rule('office_days_in_my_cities'),
    interview_on_working_days: rule('interview_on_working_days'),
    other_paid_work: rule('other_paid_work'),
    fixed_term_contract: rule('fixed_term_contract'),
    night_or_overseas_shift: rule('night_or_overseas_shift'),
    other_job_offers: rule('other_job_offers'),
    restrictive_agreement: rule('restrictive_agreement'),
    salary_without_currency: rule('salary_without_currency'),
  };
  const place = (v: unknown) =>
    typeof v === 'string' ? v : [asObj(v).city, asObj(v).state, asObj(v).country].map((x) => str(x)).filter(Boolean).join(', ');
  return {
    full_name: str(applicant.name),
    email: str(applicant.email),
    phone: str(applicant.phone),
    location: str(applicant.current_location) || place(applicant.location),
    headline: str(applicant.headline),
    years_experience: num(applicant.experience_years),
    notice_period_days: num(pay.notice_period_days),
    current_ctc_inr: num(pay.current_ctc_inr),
    expected_ctc_inr: num(pay.expected_ctc_inr),
    target_usd_min: num(pay.usd_target_min),
    target_usd_max: num(pay.usd_target_max),
    work_authorization: str(applicant.work_authorization),
    target_roles: strings(search.keywords),
    preferred_locations: (Array.isArray(search.locations) ? search.locations : []).map(place).filter(Boolean),
    skill_years: Object.fromEntries(Object.entries(asObj(asObj(p.screening).skill_years)).map(([k, v]) => [k, num(v)])),
    master_prompt: str(applicant.master_prompt),
    master_prompt_additions: additions,
    prompt_additions: promptAdditions,
    answer_rules: answerRules,
    title_filter: {
      include: str(filter.include).split('|').filter(Boolean),
      exclude: str(filter.exclude).split('|').filter(Boolean),
      source: filter.source === 'own' ? 'own' : 'job titles',
      left_out: strings(filter.left_out),
    },
    limits: {
      daily_applications: limit(limits.max_applies_per_day_total),
      daily_emails: limit(outreach.max_emails_per_day),
      platform_apply_minutes: num(auto.platform_apply_minutes),
      platform_cooldown_hours: num(auto.platform_cooldown_hours),
      min_job_years: num(limits.min_job_years),
      max_job_years: num(limits.max_job_years),
    },
    safety: {
      confirmed_by_user: safety.confirmed_by_user === true,
      dry_run_default: safety.dry_run_default !== false,
      real_actions_allowed: safety.confirmed_by_user === true,
    },
    version: str(root.version),
    yaml: str(root.yaml),
  };
}

export function formatAdditionAnswer(raw: unknown): string {
  if (raw === null || raw === undefined) return '';
  if (typeof raw === 'boolean') return raw ? 'Yes' : 'No';
  if (Array.isArray(raw)) return raw.map(formatAdditionAnswer).filter(Boolean).join(', ');
  if (typeof raw === 'object') {
    return Object.entries(raw as Obj)
      .map(([k, v]) => `${k}: ${formatAdditionAnswer(v)}`)
      .filter((entry) => !entry.endsWith(': '))
      .join(', ');
  }
  const text = str(raw).trim();
  if ((text.startsWith('[') && text.endsWith(']')) || (text.startsWith('{') && text.endsWith('}'))) {
    try {
      const parsed: unknown = JSON.parse(text);
      if (Array.isArray(parsed) || (typeof parsed === 'object' && parsed !== null)) {
        return formatAdditionAnswer(parsed);
      }
    } catch {
      return text;
    }
  }
  return text;
}

export const mapAdditionObjects = (payload: unknown): PromptAddition[] =>
  listOf(payload, 'additions').map((a, index) => {
    const scope = str(a.scope);
    const idVal = num(a.id, index + 1);
    return {
      id: idVal,
      question: str(a.question).trim(),
      answer: formatAdditionAnswer(a.answer),
      scope,
      scope_label: str(a.scope_label) || (scope ? scope : 'global'),
      answered_at: str(a.answered_at),
    };
  });

export const mapAdditions = (payload: unknown): string[] =>
  mapAdditionObjects(payload).map((a) => (a.question ? `${a.question}: ${a.answer}` : a.answer));

const GUIDED_TYPES: readonly GuidedQuestionType[] = [
  'text', 'email', 'phone', 'url', 'number', 'yes_no', 'yes_no_ask', 'choice', 'list', 'money', 'unknown',
];

export function mapGuidedQuestion(raw: Obj): GuidedQuestion {
  const type = oneOf(raw.type, GUIDED_TYPES, 'unknown');
  let options = listOf(raw.options).map((o) => ({ value: str(o.value), label: str(o.label) }));
  if (!options.length && type.startsWith('yes_no')) {
    options = [{ value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }];
    if (type === 'yes_no_ask') options.push({ value: 'ask', label: 'Ask me' });
  }
  return {
    key: str(raw.key),
    group: str(raw.group),
    type,
    question: str(raw.question),
    options,
    unit: str(raw.unit) || undefined,
    min: raw.min === null || raw.min === undefined ? undefined : num(raw.min),
    max: raw.max === null || raw.max === undefined ? undefined : num(raw.max),
    whole: raw.whole === true,
    required: raw.required === true,
  };
}

// ---- Resume, ATS, documents ----

export function mapResume(payload: unknown): ResumeMeta {
  const r = asObj(payload);
  return {
    filename: r.exists === false ? '' : str(r.original_filename) || str(r.attachment_name),
    bytes: num(r.bytes),
    sha256_short: str(r.sha256),
    readable: r.readable === true,
    pages: num(r.pages),
    extracted_skills: strings(r.skills),
    updated_at: str(r.uploaded_at) || str(r.modified),
  };
}

export function mapAts(payload: unknown, filename: string): AtsResult {
  const r = asObj(payload);
  const breakdown: AtsBreakdownItem[] = [];
  if (Array.isArray(r.breakdown)) {
    for (const rawItem of r.breakdown) {
      const item = asObj(rawItem);
      const key = str(item.key) || str(item.part);
      const maxVal = num(item.max, 0);
      const pointsVal = num(item.points, 0);
      if (!key && !str(item.part)) continue;
      breakdown.push({
        key: key || `part-${breakdown.length}`,
        part: str(item.part) || key,
        points: pointsVal,
        max: maxVal > 0 ? maxVal : 100,
        reason: str(item.reason) || undefined,
      });
    }
  } else {
    for (const [k, v] of Object.entries(asObj(r.breakdown))) {
      const n = Number(v);
      if (v !== null && v !== '' && Number.isFinite(n)) {
        breakdown.push({ key: k, part: k, points: n, max: 100 });
      }
    }
  }
  const layoutIssues = strings(r.layout_issues);
  const fixes = strings(r.fixes);
  const roles = strings(r.roles);
  const skillsFound = strings(r.skills_found);
  const covRaw = r.keyword_coverage_pct;
  const keywordCoveragePct =
    covRaw === null || covRaw === undefined || covRaw === ''
      ? null
      : Number.isFinite(Number(covRaw))
        ? Number(covRaw)
        : null;
  return {
    source: r.source === 'upload' ? 'upload' : 'saved',
    filename,
    score: Math.round(num(r.score)),
    matched_keywords: strings(r.matched_keywords),
    missing_keywords: strings(r.missing_keywords),
    format_checks: [
      { label: 'Readable text', passed: r.readable === true, note: str(r.note) },
      ...layoutIssues.map((note, i) => ({ label: `Layout issue ${i + 1}`, passed: false, note })),
    ],
    checked_at: new Date().toISOString(),
    breakdown: breakdown.length ? breakdown : undefined,
    roles: roles.length ? roles : undefined,
    roles_source: str(r.roles_source) || undefined,
    keyword_coverage_pct: keywordCoveragePct,
    words: r.words === undefined || r.words === null ? undefined : num(r.words),
    pages: r.pages === undefined || r.pages === null ? undefined : num(r.pages),
    chars: r.chars === undefined || r.chars === null ? undefined : num(r.chars),
    fixes: fixes.length ? fixes : undefined,
    layout_issues: layoutIssues.length ? layoutIssues : undefined,
    skills_found: skillsFound.length ? skillsFound : undefined,
    note: str(r.note) || undefined,
  };
}

export function mapDocument(raw: Obj): DocumentItem {
  return {
    doc_type: str(raw.doc_type),
    label: str(raw.label) || str(raw.doc_type),
    tier: oneOf(raw.tier, ['auto', 'ask', 'blocked'], 'blocked'),
    allowed_extensions: strings(raw.allowed_exts ?? raw.allowed_extensions).map((e) =>
      e.startsWith('.') ? e.toLowerCase() : `.${e.toLowerCase()}`
    ),
    description: str(raw.description),
    uploaded: raw.exists === true || raw.uploaded === true,
    filename: str(raw.filename) || undefined,
    bytes: raw.size_bytes === undefined ? undefined : num(raw.size_bytes),
    mime: str(raw.mime_type) || undefined,
    uploaded_at: str(raw.uploaded_at) || undefined,
  };
}

// ---- Accounts, secrets, notifications, Naukri alerts ----

export function mapAccounts(payload: unknown): AccountsOverview {
  const a = asObj(payload);
  const platforms = asObj(a.platforms);
  const gmail = asObj(a.gmail);
  return {
    platforms: {
      linkedin: platforms.linkedin === true,
      naukri: platforms.naukri === true,
      indeed: platforms.indeed === true,
    },
    gmail: { user: str(gmail.user), app_password: gmail.app_password === true },
    remote_browser_url: str(a.remote_browser_url),
  };
}

export function mapSiteAccount(raw: Obj): SiteAccount {
  return {
    id: str(raw.id) || `${str(raw.host)}|${str(raw.label)}`,
    host: str(raw.host),
    platform_label: str(raw.label) || str(raw.platform_label) || str(raw.host),
    source: raw.source === 'created_by_app' ? 'created_by_app' : 'signed_in_by_you',
    status: raw.status === 'confirmed' ? 'confirmed' : 'pending',
    state: oneOf(raw.state, ['unfinished', 'needs_sign_in', 'signed_in', 'saved'], 'needs_sign_in'),
    updated_at: str(raw.last_checked) || str(raw.last_signed_in) || str(raw.created),
    detail: str(raw.detail),
  };
}

const SECRETS: Record<SecretName, [string, SecretStatus['group']]> = {
  gmail_app_password: ['Gmail app password', 'Mail & Alerts'],
  'reacher.env': ['Reacher settings', 'Mail & Alerts'],
  telegram_bot_token: ['Telegram bot token', 'Mail & Alerts'],
  kiro_api_key: ['Kiro API key', 'AI Models'],
  llm_api_key: ['LLM API key', 'AI Models'],
  groq_api_key: ['Groq API key', 'AI Models'],
  openai_api_key: ['OpenAI API key', 'AI Models'],
  gemini_api_key: ['Gemini API key', 'AI Models'],
  grok_api_key: ['Grok API key', 'AI Models'],
  firecrawl_api_key: ['Firecrawl API key', 'Search & Discovery'],
  jina_api_key: ['Jina API key', 'Search & Discovery'],
  openwebninja_api_key: ['OpenWeb Ninja API key', 'Search & Discovery'],
  serpapi_api_key: ['SerpApi API key', 'Search & Discovery'],
};

export function mapSecrets(payload: unknown): SecretStatus[] {
  const present = asObj(asObj(payload).secrets);
  const cooldowns = asObj(asObj(payload).cooldowns);
  return Object.entries(present)
    .filter(([name]) => name in SECRETS)
    .map(([name, set]) => {
      const [label, group] = SECRETS[name as SecretName];
      const cool = cooldowns[name.replace(/_api_key$|_bot_token$/, '')];
      const until = str(asObj(cool).until);
      return {
        name: name as SecretName,
        label,
        group,
        configured: set === true,
        cooldown_until: until || undefined,
        cooldown_reason: str(asObj(cool).reason) || undefined,
      };
    });
}

export function mapNotifications(payload: unknown): NotificationStatus {
  const s = asObj(payload);
  const ntfy = asObj(s.ntfy);
  const fcm = asObj(s.fcm);
  const last = asObj(s.last_test);
  return {
    ntfy: { configured: ntfy.configured === true, server: str(ntfy.server), topic_hint: str(ntfy.topic_hint) },
    telegram: { configured: asObj(s.telegram).configured === true },
    fcm: { configured: fcm.configured === true, devices: num(fcm.devices) },
    last_test: {
      at: str(last.at),
      sent: last.sent === true,
      message: !last.at ? 'No test sent yet' : last.sent === true ? 'Test alert sent' : 'Test alert failed',
    },
  };
}

export function mapNaukriAlerts(payload: unknown): NaukriAlertSettings {
  const n = asObj(payload);
  const last = asObj(n.last_sync);
  return {
    enabled: n.enabled === true,
    last_synced_at: str(last.at) || (typeof n.last_sync === 'string' ? n.last_sync : undefined),
    last_imported_count: num(last.saved),
    unread_alerts: num(n.unread_alerts),
  };
}

// ---- WhatsApp and alarms ----

export function mapWhatsApp(payload: unknown): WhatsAppStatus {
  const s = asObj(payload);
  const settings = asObj(s.settings);
  const counts = asObj(s.contacts);
  const delay = Array.isArray(settings.delay_sec) ? settings.delay_sec[0] : settings.delay_sec;
  return {
    gateway_online: s.configured === true && !s.gateway_error,
    linked: s.linked === true,
    webhook_active: s.webhook_active === true,
    account_label: str(s.name) || undefined,
    sent_today: num(s.sent_today),
    replied_count: num(counts.replied),
    contacts_total: Object.values(counts).reduce<number>((sum, v) => sum + num(v), 0),
    settings: {
      template: str(settings.template),
      daily_cap: num(s.daily_cap ?? settings.daily_cap),
      delay_sec: num(delay),
      default_country_code: str(settings.default_country_code),
      recipients_expect_my_message: settings.recipients_expect_my_message === true,
    },
    contacts: [],
  };
}

export function mapWhatsAppContacts(payload: unknown): WhatsAppContact[] {
  return listOf(payload, 'contacts').map((c, index) => ({
    id: num(c.id, index + 1),
    name: str(c.name) || str(c.number),
    phone: str(c.number),
    company: str(c.company),
    role: str(c.role),
    status: oneOf(c.status, ['new', 'sent', 'replied', 'optout', 'no_whatsapp', 'failed'], 'failed'),
    last_message_at: str(c.sent_at) || undefined,
  }));
}

const DAYS: readonly AlarmDay[] = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const TASKS: readonly AlarmTask[] = [
  'find_emails', 'send_emails', 'bulk_email', 'whatsapp_send', 'linkedin_apply', 'naukri_apply', 'scan_posts',
  'global_search', 'autopilot', 'all',
];

/** An alarm saved without dry_run follows the profile's default on the server. */
export function mapAlarm(raw: Obj, dryDefault = false): Alarm {
  return {
    id: str(raw.id),
    label: str(raw.label),
    time: str(raw.time),
    days: strings(raw.days).filter((d): d is AlarmDay => DAYS.includes(d as AlarmDay)),
    tasks: strings(raw.tasks).filter((t): t is AlarmTask => TASKS.includes(t as AlarmTask)),
    enabled: raw.enabled !== false,
    dry_run: typeof raw.dry_run === 'boolean' ? raw.dry_run : dryDefault,
    auto_apply: raw.auto_apply === true,
    bulk_limit: num(raw.bulk_limit, 20),
    next_run_at: str(raw.next_at) || str(raw.next) || undefined,
    last_run_at: str(asObj(raw.last).at) || undefined,
  };
}

// ---- Review, decisions, runs ----

/** Review rows describe the latest attempt of a job: they add `need` and proof details to the job list. */
function mapReceipt(value: unknown): Job['maybe_receipt'] {
  const r = asObj(value);
  if (!Object.keys(r).length) return undefined;
  return {
    from: str(r.from),
    subject: str(r.subject),
    at: str(r.at),
    key: str(r.key) || undefined,
    // The server omits `also` when the mail fits only one job.
    also: listOf(r.also).map((o) => ({ job_id: num(o.job_id), title: str(o.title), company: str(o.company) })),
  };
}

export function mergeReview(jobs: Job[], review: unknown): Job[] {
  const rows = listOf(review, 'items');
  const byId = new Map(rows.map((row) => [num(row.job_id), row]));
  const extras = (row: Obj): Partial<Job> => {
    const display = asObj(row.display);
    const found: Partial<Job> = {
      latest_task_id: num(row.task_id) || undefined,
      stopped: mapStopped(row.stopped),
      retry_blocked_reason: str(row.retry_blocked_reason) || undefined,
      retry_after: str(row.retry_after) || undefined,
      handoff_url: str(row.handoff_url) || undefined,
      reason: str(row.reason) || undefined,
      duplicate_of: mapDuplicateOf(row.duplicate_of),
      manual_employer_link: row.manual_employer_link === true || undefined,
      employer_url: str(row.employer_url) || undefined,
      board_url: str(row.board_url) || undefined,
      can_reopen_form: row.can_reopen_form === true || undefined,
      likely_not_sent: row.likely_not_sent === true || undefined,
      not_sent: row.not_sent === true || undefined,
      ...(typeof display.state === 'string' ? { display: display as unknown as Job['display'] } : {}),
    };
    // A field the row does not carry must not erase what the job list said.
    const kept = Object.fromEntries(Object.entries(found).filter(([, v]) => v !== undefined));
    return { ...kept, need: (str(row.need) || undefined) as Job['need'], maybe_receipt: mapReceipt(row.maybe_receipt) };
  };
  const merged = jobs.map((job) => {
    const row = byId.get(job.id);
    byId.delete(job.id);
    if (row) return { ...job, ...extras(row) };
    const running = job.status === 'running' || job.status === 'queued';
    const own = running || job.status === 'skip' || job.status === 'closed' ? undefined : needOf(job.display);
    return job.need === own && !job.maybe_receipt ? job : { ...job, need: own, maybe_receipt: undefined };
  });
  const missing = [...byId.values()].map((row) => ({
    ...mapJob({ ...row, status: 'retryable', application_display: row.display }),
    ...extras(row),
  }));
  return [...merged, ...missing];
}

/** Unsure-message ids repeat across kinds, so the UI id is `kind:id`. */
export function mapDecisions(payload: unknown): WaitingDecision {
  const d = asObj(payload);
  return {
    unsure_messages: listOf(d.messages ?? d.unsure_messages).map((m) => {
      const kind = oneOf(m.kind, ['email', 'whatsapp', 'reply'], 'email');
      return {
        id: `${kind}:${str(m.id)}`,
        kind,
        to: str(m.to),
        subject: str(m.subject) || 'Message',
        check: str(m.check),
        at: str(m.at),
      };
    }),
    outage_jobs: listOf(d.outage_jobs).map((j) => ({
      job_id: num(j.job_id),
      title: str(j.title),
      company: str(j.company),
      to: str(j.to),
      at: str(j.at),
      maybe_sent: j.maybe_sent === true,
    })),
  };
}

function outcomeStatus(state: string): RunOutcomeRow['status'] {
  if (state === 'applied' || state === 'already_applied') return 'applied';
  if (state === 'queued' || state === 'running') return 'queued';
  if (state === 'requires_input' || state === 'human_check' || state === 'login_required') return 'needs_input';
  if (state === 'failed') return 'failed';
  if (state === 'form_unconfirmed' || state === 'needs_review') return 'unconfirmed';
  return 'skipped';
}

export function mapRunDetail(payload: unknown): RunDetail {
  const r = asObj(payload);
  const outcomes = listOf(r.application_outcomes);
  return {
    ...mapRun(r),
    done: outcomes.filter((o) => !['queued', 'running'].includes(str(o.state))).length,
    total: outcomes.length,
    logs: strings(r.log_tail),
    application_outcomes: outcomes.map((o) => ({
      job_id: num(o.job_id),
      title: str(o.title),
      company: str(o.company),
      status: outcomeStatus(str(o.state)),
      submission_confirmed: o.submission_confirmed === true,
      note: str(o.reason) || str(asObj(o.display).label),
    })),
  };
}

// ---- Reports ----

export function mapFunnel(funnel: unknown, tracker: unknown): AnalyticsFunnel {
  const stages = new Map(listOf(funnel, 'stages').map((s) => [str(s.key), num(s.count)]));
  const hr = asObj(asObj(tracker).hr_contacts_by_status);
  return {
    discovered: stages.get('discovered') ?? 0,
    matched_70_plus: stages.get('high_fit') ?? 0,
    attempted: stages.get('attempted') ?? 0,
    submission_confirmed: stages.get('confirmed') ?? 0,
    emailed_hr: num(hr.emailed) + num(hr.replied),
    replies_received: stages.get('replied') ?? 0,
    interviews: 0, // the server does not report interviews
    updated_at: funnel ? new Date().toISOString() : '',
  };
}

const PLATFORMS: readonly PlatformName[] = ['linkedin', 'naukri', 'indeed', 'wellfound', 'direct'];

export function mapConversion(payload: unknown): ConversionReport {
  const c = asObj(payload);
  const phone = asObj(c.phone);
  const rows = new Map<PlatformName, ConversionReport['platforms'][number]>();
  // The server counts jobs and applied per source; unknown sources are added into "direct".
  for (const row of listOf(c.platforms)) {
    const platform = oneOf(row.source, PLATFORMS, 'direct');
    const prev = rows.get(platform);
    const attempted = num(row.jobs) + (prev?.attempted ?? 0);
    const confirmed = num(row.applied) + (prev?.confirmed ?? 0);
    rows.set(platform, {
      platform,
      attempted,
      confirmed,
      needs_owner: 0,
      failed: 0,
      conversion_pct: attempted ? (confirmed / attempted) * 100 : 0,
    });
  }
  return {
    platforms: [...rows.values()],
    phone_handoffs_opened: num(phone.opened),
    phone_handoffs_completed: num(phone.confirmed),
  };
}

const SOURCE_LABEL: Record<AnswerSource, string> = {
  profile: 'Your profile',
  saved_answer: 'Saved answers',
  rule: 'Standing rules',
  master_prompt: 'Master prompt',
  ai: 'AI',
  owner: 'Typed by you',
};

export function mapAnswerSources(payload: unknown): AnswerSourcesReport {
  const r = asObj(payload);
  return {
    days: num(r.days, 30),
    total: num(r.total),
    jobs: num(r.jobs),
    sources: listOf(r.sources)
      .filter((s) => str(s.source) in SOURCE_LABEL)
      .map((s) => {
        const source = s.source as AnswerSource;
        return { source, label: SOURCE_LABEL[source], count: num(s.count), percent: num(s.percent) };
      }),
    asked_most: listOf(r.asked_most).map((a) => ({ topic: str(a.topic), count: num(a.count) })),
  };
}

export function mapFormLayout(raw: Obj): FormLayout {
  const recipe = asObj(raw.recipe);
  const fields = listOf(recipe.fields);
  return {
    id: str(raw.id),
    ats: str(raw.ats),
    host: str(raw.host),
    field_count: fields.length,
    steps: Array.isArray(recipe.steps) ? recipe.steps.length : 1,
    resume_slot: str(recipe.resume_slot) || 'Not recorded',
    last_verified_at: str(raw.updated_at),
    notes: `${num(raw.success_count)} worked, ${num(raw.fail_count)} failed. ${str(raw.last_status)}`.trim(),
    structure_fields: fields.map((f) => str(f.label) || str(f.name) || str(f.type)).filter(Boolean),
  };
}

// ---- hub_status ----

const SERVICE_LABEL: Record<PausedService['service'], string> = {
  mail: 'Email is not working',
  mail_read: 'The app cannot read your Gmail',
  browser: 'Applications are paused: the browser does not start',
  whatsapp: 'WhatsApp is not working',
  disk: "The server's disk is almost full",
  naukri_search: 'Naukri search finds nothing',
  ai: 'AI is paused',
};

export function mapPausedServices(hub: unknown): PausedService[] {
  const h = asObj(hub);
  return Object.entries(asObj(h.services_down))
    .filter(([name]) => name in SERVICE_LABEL)
    .map(([name, value]) => {
      const v = asObj(value);
      return {
        service: name as PausedService['service'],
        label: SERVICE_LABEL[name as PausedService['service']],
        reason: str(v.error) || str(v.reason) || str(v.detail),
        open_until: str(v.until) || undefined,
        disk_free_mb: name === 'disk' ? num(h.disk_free_mb) : undefined,
      };
    });
}
