// Strict domain models mirroring SPEC.md Sec 6 & DESIGN.md Sec 7.3

export type DataAdapterMode = 'content' | 'loading' | 'empty' | 'stale' | 'error';

export type PlatformName = 'linkedin' | 'naukri' | 'indeed' | 'wellfound' | 'direct';

export type JobPipelineStatus =
  | 'new'
  | 'scored'
  | 'previewed'
  | 'queued'
  | 'running'
  | 'retryable'
  | 'applied'
  | 'already_applied'
  | 'emailed'
  | 'replied'
  | 'error'
  | 'failed'
  | 'skip'
  | 'closed';

export type JobFilter =
  | 'to_apply_group'
  | 'applied_group'
  | 'failed_group'
  | 'archived_group'
  | 'needs_review';

export type JobDisplayState =
  | 'running'
  | 'applied'
  | 'already_applied'
  | 'check_sent'
  | 'requires_input'
  | 'human_check'
  | 'sign_in'
  | 'company_site'
  | 'retryable'
  | 'failed'
  | 'closed'
  | 'previewed'
  | 'emailed'
  | 'skipped'
  | 'ready'
  | 'was_running';

export type JobDisplayAction =
  | 'view_progress'
  | 'view'
  | 'confirm_sent'
  | 'answer'
  | 'solve_on_site'
  | 'sign_in'
  | 'open_site'
  | 'retry'
  | 'view_reason'
  | 'archive'
  | 'apply';

export type NeedCategory =
  | 'answer'
  | 'check_sent'
  | 'company_site'
  | 'human_check'
  | 'sign_in'
  | 'error';

export type WaitingKind =
  | 'your_sign_in'
  | 'your_check'
  | 'your_code'
  | 'your_answer'
  | 'your_choice'
  | 'queue'
  | 'other_job'
  | 'starting'
  | 'pause'
  | 'other';

export interface WaitingFor {
  kind: WaitingKind;
  text: string;
  job_id?: number;
  position?: number;
  attention_id?: number;
}

export interface RetryInfo {
  automatic: boolean;
  possible: boolean;
  text: string;
  waiting?: boolean;
}

export interface UndoInfo {
  action: 'applied' | 'not_sent';
  at: string;
  label: string;
}

export type StoppedOption = 'retry' | 'open_on_phone' | 'skip' | 'sent' | 'not_sent';

export interface StoppedInfo {
  answered: number;
  answers_kept: boolean;
  site_words?: string;
  what: string;
  sent: 'no' | 'maybe';
  options: StoppedOption[];
  retry_blocked?: string;
}

export interface OfferedReceiptCandidate {
  job_id: number;
  title: string;
  company: string;
}

export interface OfferedReceipt {
  from: string;
  subject: string;
  at: string;
  key?: string;
  also: OfferedReceiptCandidate[];
}

export interface JobDisplay {
  state: JobDisplayState;
  label: string;
  action: JobDisplayAction;
  url?: string;
}

export interface JobGuardReport {
  safe: boolean;
  /** false when no safety check has run for this posting. */
  checked?: boolean;
  flags: string[];
  summary: string;
}

export interface SalaryRange {
  min: number;
  max: number;
  currency: 'INR' | 'USD' | 'EUR' | 'GBP';
  period: 'year' | 'month';
}

export type JobSort = 'newest' | 'score';

export type JobBucketTotals = Record<string, number>;

export interface JobDuplicateInfo {
  job_id?: number;
  title?: string;
  company?: string;
  message?: string;
}

export interface Job {
  id: number;
  title: string;
  company: string;
  location: string;
  work_mode: 'remote' | 'hybrid' | 'onsite';
  platform: PlatformName;
  url: string;
  apply_url?: string;
  handoff_url?: string;
  posted_at: string;
  discovered_at: string;
  status: JobPipelineStatus;
  display: JobDisplay;
  need?: NeedCategory;
  score: number; // 0..100
  salary?: SalaryRange;
  experience_range: string;
  description: string;
  matched_skills: string[];
  missing_skills: string[];
  match_notes: string;
  guard: JobGuardReport;
  active_run_id?: string;
  latest_task_id?: number;
  waiting_for?: WaitingFor;
  retry?: RetryInfo;
  undo?: UndoInfo;
  stopped?: StoppedInfo;
  maybe_receipt?: OfferedReceipt;
  retry_blocked_reason?: string;
  retry_after?: string;
  submission_confirmed?: boolean;
  reason_code?: string;
  reason?: string;
  duplicate_of?: JobDuplicateInfo;
  application_method?: string;
  manual_employer_link?: boolean;
  employer_url?: string;
  board_url?: string;
  can_reopen_form?: boolean;
  likely_not_sent?: boolean;
  not_sent?: boolean;
  logo_initials: string;
  blurhash?: string;
}

export type ApplicationStage =
  | 'browser_start'
  | 'session_check'
  | 'navigation'
  | 'form_scan'
  | 'apply_click'
  | 'sign_in'
  | 'filling'
  | 'drawer'
  | 'confirmation';

export interface MissingField {
  label: string;
  kind: string;
  group: string;
  options: string[];
}

export interface TaskOutcome {
  reason_code?: string;
  reason?: string;
  site_message?: string;
  account_issue?: string;
  sign_in_site?: string;
  resume_action?: 'upload_later';
  missing_fields?: MissingField[];
  submission_confirmed: boolean;
  submission_attempted: boolean;
  receipt_text?: string;
}

export interface Application {
  id: number;
  job_id: number;
  run_id: string;
  job_title: string;
  company: string;
  platform: PlatformName;
  state:
    | 'queued'
    | 'running'
    | 'requires_input'
    | 'human_check'
    | 'login_required'
    | 'needs_review'
    | 'form_unconfirmed'
    | 'failed'
    | 'applied'
    | 'already_applied'
    | 'previewed'
    | 'retryable'
    | 'closed'
    | 'cancelled'
    | 'emailed'
    | 'skip';
  stage: ApplicationStage;
  nothing_sent_yet: boolean;
  dry_run: boolean;
  updated_at: string;
  outcome: TaskOutcome;
}

export interface AutoAnswerTask {
  id: number;
  run_id: string;
  job_id: number;
  job_title: string;
  company: string;
  stage: ApplicationStage;
  answered_count: number;
  total_questions: number;
  pending_question_id?: number;
  status: 'running' | 'waiting_owner' | 'completed' | 'stopped';
  updated_at: string;
}

export type ToolCategory =
  | 'Status'
  | 'Discover jobs'
  | 'Apply'
  | 'Autopilot'
  | 'Find contacts'
  | 'Outreach'
  | 'Other';

export interface ToolParamSchema {
  type: 'string' | 'number' | 'boolean' | 'array' | 'object';
  description: string;
  default?: string | number | boolean | string[];
  enum?: string[];
  core?: boolean; // First 2-3 fields shown outside progressive-disclosure sheet
}

export interface Tool {
  name: string;
  category: ToolCategory;
  description: string;
  readOnly: boolean;
  destructive: boolean;
  idempotent: boolean;
  openWorld: boolean;
  acceptsDryRun: boolean;
  goesOut: boolean;
  missingServerAnnot?: boolean;
  required: string[];
  properties: Record<string, ToolParamSchema>;
  nativeRoute?: string;
}

export type AnswerRuleKey =
  | 'relatives_at_company'
  | 'worked_at_company_before'
  | 'office_days_in_my_cities'
  | 'interview_on_working_days'
  | 'other_paid_work'
  | 'fixed_term_contract'
  | 'night_or_overseas_shift'
  | 'other_job_offers'
  | 'restrictive_agreement'
  | 'salary_without_currency';

export type AnswerRuleValue = boolean | null;

export interface AnswerRuleMeta {
  key: AnswerRuleKey;
  label: string;
  description: string;
  inGuidedQuestions: boolean;
}

export type AnswerRulesMap = Record<AnswerRuleKey, AnswerRuleValue>;

export interface TitleFilter {
  include: string[];
  exclude: string[];
  source: 'own' | 'job titles';
  left_out: string[];
}

export type GuidedQuestionType =
  | 'text'
  | 'email'
  | 'phone'
  | 'url'
  | 'number'
  | 'yes_no'
  | 'yes_no_ask'
  | 'choice'
  | 'list'
  | 'money'
  | 'unknown';

export interface GuidedQuestionOption {
  value: string;
  label: string;
}

export interface GuidedQuestion {
  key: string;
  group: string;
  type: GuidedQuestionType;
  question: string;
  options: GuidedQuestionOption[];
  unit?: string;
  min?: number;
  max?: number;
  whole?: boolean;
  required: boolean;
  current_value?: string;
}

export interface PromptAddition {
  id: number;
  question: string;
  answer: string;
  scope: string;
  scope_label: string;
  answered_at: string;
}

export interface UserProfile {
  full_name: string;
  email: string;
  phone: string;
  location: string;
  headline: string;
  years_experience: number;
  notice_period_days: number;
  current_ctc_inr: number;
  expected_ctc_inr: number;
  target_usd_min: number;
  target_usd_max: number;
  work_authorization: string;
  target_roles: string[];
  preferred_locations: string[];
  skill_years: Record<string, number>;
  master_prompt: string;
  master_prompt_additions: string[];
  prompt_additions?: PromptAddition[];
  answer_rules: AnswerRulesMap;
  title_filter: TitleFilter;
  limits: {
    daily_applications: number | null;
    daily_emails: number | null;
    platform_apply_minutes: number;
    platform_cooldown_hours: number;
    min_job_years: number;
    max_job_years: number;
  };
  safety: {
    confirmed_by_user: boolean;
    dry_run_default: boolean;
    real_actions_allowed: boolean;
  };
  version: string;
  yaml: string;
}

export type RecruiterReplyStatus =
  | 'pending_review'
  | 'sending'
  | 'sent'
  | 'send_uncertain'
  | 'ignored';

export interface RecruiterReply {
  id: number;
  from_name: string;
  from_email: string;
  company: string;
  job_id?: number;
  job_title?: string;
  subject: string;
  received_at: string;
  snippet: string;
  incoming_body: string;
  draft: string;
  attach_resume: boolean;
  status: RecruiterReplyStatus;
}

export interface HrContact {
  id: number;
  name: string;
  email: string;
  company: string;
  role: string;
  city: string;
  confidence: 'low' | 'medium' | 'high';
  status: 'verified' | 'new' | 'emailed' | 'replied' | 'bounced' | 'suppressed';
  source_url: string;
  last_contacted_at?: string;
}

export type WhatsAppContactStatus =
  | 'new'
  | 'sent'
  | 'replied'
  | 'optout'
  | 'no_whatsapp'
  | 'failed';

export interface WhatsAppContact {
  id: number;
  name: string;
  phone: string;
  company: string;
  role: string;
  status: WhatsAppContactStatus;
  last_message_at?: string;
  last_reply?: string;
}

export interface WhatsAppSettings {
  template: string;
  daily_cap: number;
  delay_sec: number;
  default_country_code: string;
  recipients_expect_my_message: boolean;
}

export interface WhatsAppStatus {
  gateway_online: boolean;
  linked: boolean;
  webhook_active: boolean;
  account_label?: string;
  pairing_code?: string;
  pairing_expires_at?: string;
  qr_hint?: string;
  sent_today: number;
  replied_count: number;
  contacts_total: number;
  settings: WhatsAppSettings;
  contacts: WhatsAppContact[];
}

export type AlarmDay = 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat' | 'sun';

export type AlarmTask =
  | 'find_emails'
  | 'send_emails'
  | 'bulk_email'
  | 'whatsapp_send'
  | 'linkedin_apply'
  | 'naukri_apply'
  | 'scan_posts'
  | 'global_search'
  | 'autopilot'
  | 'all';

export interface Alarm {
  id: string;
  label: string;
  time: string; // HH:MM 24h server-local
  days: AlarmDay[]; // empty = every day
  tasks: AlarmTask[];
  enabled: boolean;
  dry_run: boolean;
  auto_apply: boolean;
  bulk_limit: number;
  next_run_at?: string;
  last_run_at?: string;
}

export interface SchedulerStatus {
  thread_running: boolean;
  server_timezone: string;
  active_alarms: number;
  next_fire_at?: string;
  max_parallel: number;
}

export type DocTier = 'auto' | 'ask' | 'blocked';

export interface DocumentItem {
  doc_type: string;
  label: string;
  tier: DocTier;
  allowed_extensions: string[];
  description: string;
  uploaded: boolean;
  filename?: string;
  bytes?: number;
  mime?: string;
  uploaded_at?: string;
  blocked_reason?: string;
}

export interface ResumeMeta {
  filename: string;
  bytes: number;
  sha256_short: string;
  readable: boolean;
  pages: number;
  extracted_skills: string[];
  updated_at: string;
  naukri_synced_at?: string;
}

export interface AtsBreakdownItem {
  key: string;
  part: string;
  points: number;
  max: number;
  reason?: string;
}

export interface AtsResult {
  source: 'saved' | 'upload';
  filename: string;
  score: number;
  matched_keywords: string[];
  missing_keywords: string[];
  format_checks: Array<{ label: string; passed: boolean; note: string }>;
  checked_at: string;
  breakdown?: AtsBreakdownItem[];
  roles?: string[];
  roles_source?: string;
  keyword_coverage_pct?: number | null;
  words?: number;
  pages?: number;
  chars?: number;
  fixes?: string[];
  layout_issues?: string[];
  skills_found?: string[];
  note?: string;
}

export interface SiteAccount {
  id: string;
  host: string;
  platform_label: string;
  source: 'created_by_app' | 'signed_in_by_you';
  status: 'pending' | 'confirmed';
  state: 'unfinished' | 'needs_sign_in' | 'signed_in' | 'saved';
  updated_at: string;
  detail: string;
}

export type SecretName =
  | 'gmail_app_password'
  | 'reacher.env'
  | 'kiro_api_key'
  | 'llm_api_key'
  | 'groq_api_key'
  | 'openai_api_key'
  | 'gemini_api_key'
  | 'grok_api_key'
  | 'telegram_bot_token'
  | 'firecrawl_api_key'
  | 'jina_api_key'
  | 'openwebninja_api_key'
  | 'serpapi_api_key';

export interface SecretStatus {
  name: SecretName;
  label: string;
  group: 'Mail & Alerts' | 'AI Models' | 'Search & Discovery';
  configured: boolean;
  cooldown_until?: string;
  cooldown_reason?: string;
  updated_at?: string;
}

export interface AccountsOverview {
  platforms: {
    linkedin: boolean;
    naukri: boolean;
    indeed: boolean;
  };
  gmail: {
    user: string;
    app_password: boolean;
    last_verified_at?: string;
  };
  remote_browser_url: string;
}

export interface NaukriAlertSettings {
  enabled: boolean;
  last_synced_at?: string;
  last_imported_count: number;
  unread_alerts: number;
}

export interface NotificationStatus {
  ntfy: {
    configured: boolean;
    server: string;
    topic_hint: string;
  };
  telegram: {
    configured: boolean;
  };
  fcm: {
    configured: boolean;
    devices: number;
  };
  last_test: {
    at: string;
    sent: boolean;
    message: string;
  };
}

export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface RunSummary {
  run_id: string;
  title: string;
  tool: string;
  status: RunStatus;
  dry_run: boolean;
  done: number;
  total: number;
  started_at: string;
  updated_at: string;
  can_stop: boolean;
  answers_kept?: boolean;
  summary_note?: string;
}

export interface RunOutcomeRow {
  job_id: number;
  title: string;
  company: string;
  status: 'applied' | 'queued' | 'needs_input' | 'failed' | 'skipped' | 'unconfirmed';
  submission_confirmed: boolean;
  note: string;
}

export interface RunDetail extends RunSummary {
  logs: string[];
  application_outcomes: RunOutcomeRow[];
}

export interface QueueSnapshot {
  running: RunSummary[];
  queued: RunSummary[];
  max_parallel: number;
}

export interface PausedService {
  service: 'mail' | 'mail_read' | 'whatsapp' | 'ai' | 'browser' | 'naukri_search' | 'disk';
  label: string;
  reason: string;
  open_until?: string;
  disk_free_mb?: number;
}

export interface AutomationStatus {
  state: 'Paused' | 'Running' | 'Scheduler offline' | 'Scheduled' | 'Status unavailable' | 'Idle';
  dry_run: boolean;
  real_actions_allowed: boolean;
  autopilot_stopped: boolean;
  scheduler_thread_running: boolean;
  next_scheduled_at?: string;
  last_seen_at: string;
}

export interface TodaySummary {
  applications_today: number;
  applications_limit: number | null;
  emails_today: number;
  emails_limit: number | null;
  replies_today: number;
  strong_matches_today: number;
  avg_match_score: number;
}

export type AttentionKind = 'otp' | 'question' | 'login' | 'human_check';
export type AttentionStatus = 'open' | 'done' | 'skipped' | 'expired';

export interface AttentionExpect {
  /** Largest number the answer may be. */
  max?: number;
  choices?: string[];
  multi?: boolean;
  /** A saved answer to a similar question, offered for confirmation. */
  suggest?: { asked: string; question: string; answer: string };
}

export interface AttentionItem {
  id: number;
  kind: AttentionKind;
  site: string;
  url: string;
  job_id?: number;
  job_title?: string;
  company?: string;
  reason: string;
  status: AttentionStatus;
  created_at: string;
  expires_at: string;
  has_image: boolean;
  qtype: '' | 'captcha' | 'checkbox_group' | 'radio';
  options?: string[];
  run_id: string;
  location?: string;
  expect?: AttentionExpect;
  /** Set for server requests, which report whole minutes rounded down; `expires_at` is then an upper bound. */
  minutes_left?: number;
  google_sign_in_blocked?: boolean;
  can_create_account?: boolean;
  remote_features?: string[];
}

export interface UnsureMessage {
  kind: 'email' | 'whatsapp' | 'reply';
  id: string;
  to: string;
  subject: string;
  check: string;
  at: string;
}

export interface OutageJob {
  job_id: number;
  title: string;
  company: string;
  to: string;
  at: string;
  maybe_sent: boolean;
}

export interface WaitingDecision {
  unsure_messages: UnsureMessage[];
  outage_jobs: OutageJob[];
}

export type AnswerSource =
  | 'profile'
  | 'saved_answer'
  | 'rule'
  | 'master_prompt'
  | 'ai'
  | 'owner';

export interface FormQuestion {
  id: number; // id < 0 = live ephemeral waiting form question; id > 0 = persistent saved/pending
  live: boolean;
  question: string;
  hint?: string;
  answer: string;
  source?: AnswerSource;
  job_id?: number;
  job_title?: string;
  company?: string;
  scope?: string;
  options?: string[];
  multi?: boolean;
  max_chars: number;
  updated_at: string;
  status: 'pending' | 'answered';
}

export interface FormLayout {
  id: string;
  ats: string;
  host: string;
  field_count: number;
  steps: number;
  resume_slot: string;
  last_verified_at: string;
  notes: string;
  structure_fields: string[];
}

export interface AnalyticsFunnel {
  discovered: number;
  matched_70_plus: number;
  attempted: number;
  submission_confirmed: number;
  emailed_hr: number;
  replies_received: number;
  interviews: number;
  updated_at: string;
}

export interface ConversionRow {
  platform: PlatformName;
  attempted: number;
  confirmed: number;
  needs_owner: number;
  failed: number;
  conversion_pct: number;
}

export interface ConversionReport {
  platforms: ConversionRow[];
  phone_handoffs_opened: number;
  phone_handoffs_completed: number;
}

export interface AnswerSourceRow {
  source: AnswerSource;
  label: string;
  count: number;
  percent: number;
}

export interface AnswerSourcesReport {
  days: number;
  total: number;
  jobs: number;
  sources: AnswerSourceRow[];
  asked_most: Array<{ topic: string; count: number }>;
}

export type QuickFindEntryKind = 'screen' | 'action' | 'setting' | 'job' | 'tool';

export interface QuickFindEntry {
  id: string;
  kind: QuickFindEntryKind;
  title: string;
  subtitle: string;
  keywords: string[];
  route?: string;
  toolName?: string;
  jobId?: number;
  goesOut?: boolean;
  destructive?: boolean;
}
