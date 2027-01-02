// Live-mode starting values. Every slice is empty until the server answers, so no sample item can pass as real.
import type {
  AccountsOverview,
  AnalyticsFunnel,
  AnswerSourcesReport,
  AtsResult,
  AutomationStatus,
  ConversionReport,
  NaukriAlertSettings,
  NotificationStatus,
  ResumeMeta,
  SchedulerStatus,
  TodaySummary,
  UserProfile,
  WhatsAppStatus,
} from '@/types';

export const EMPTY_PROFILE: UserProfile = {
  full_name: '',
  email: '',
  phone: '',
  location: '',
  headline: '',
  years_experience: 0,
  notice_period_days: 0,
  current_ctc_inr: 0,
  expected_ctc_inr: 0,
  target_usd_min: 0,
  target_usd_max: 0,
  work_authorization: '',
  target_roles: [],
  preferred_locations: [],
  skill_years: {},
  master_prompt: '',
  master_prompt_additions: [],
  prompt_additions: [],
  answer_rules: {
    relatives_at_company: null,
    worked_at_company_before: null,
    office_days_in_my_cities: null,
    interview_on_working_days: null,
    other_paid_work: null,
    fixed_term_contract: null,
    night_or_overseas_shift: null,
    other_job_offers: null,
    restrictive_agreement: null,
    salary_without_currency: null,
  },
  title_filter: { include: [], exclude: [], source: 'job titles', left_out: [] },
  limits: {
    daily_applications: null,
    daily_emails: null,
    platform_apply_minutes: 0,
    platform_cooldown_hours: 0,
    min_job_years: 0,
    max_job_years: 0,
  },
  safety: { confirmed_by_user: false, dry_run_default: true, real_actions_allowed: false },
  version: '',
  yaml: '',
};

export const EMPTY_RESUME: ResumeMeta = {
  filename: '',
  bytes: 0,
  sha256_short: '',
  readable: false,
  pages: 0,
  extracted_skills: [],
  updated_at: '',
};

export const EMPTY_ATS: AtsResult = {
  source: 'saved',
  filename: '',
  score: 0,
  matched_keywords: [],
  missing_keywords: [],
  format_checks: [],
  checked_at: '',
};

export const EMPTY_ACCOUNTS: AccountsOverview = {
  platforms: { linkedin: false, naukri: false, indeed: false },
  gmail: { user: '', app_password: false },
  remote_browser_url: '',
};

export const EMPTY_NAUKRI_ALERTS: NaukriAlertSettings = { enabled: false, last_imported_count: 0, unread_alerts: 0 };

export const EMPTY_NOTIFICATIONS: NotificationStatus = {
  ntfy: { configured: false, server: '', topic_hint: '' },
  telegram: { configured: false },
  fcm: { configured: false, devices: 0 },
  last_test: { at: '', sent: false, message: 'No test sent yet' },
};

export const EMPTY_WHATSAPP: WhatsAppStatus = {
  gateway_online: false,
  linked: false,
  webhook_active: false,
  sent_today: 0,
  replied_count: 0,
  contacts_total: 0,
  settings: {
    template: '',
    daily_cap: 0,
    delay_sec: 0,
    default_country_code: '',
    recipients_expect_my_message: false,
  },
  contacts: [],
};

export const EMPTY_AUTOMATION: AutomationStatus = {
  state: 'Status unavailable',
  dry_run: true,
  real_actions_allowed: false,
  autopilot_stopped: false,
  scheduler_thread_running: false,
  last_seen_at: '',
};

export const EMPTY_SCHEDULER: SchedulerStatus = {
  thread_running: false,
  server_timezone: 'server local time',
  active_alarms: 0,
  max_parallel: 0,
};

export const EMPTY_TODAY: TodaySummary = {
  applications_today: 0,
  applications_limit: null,
  emails_today: 0,
  emails_limit: null,
  replies_today: 0,
  strong_matches_today: 0,
  avg_match_score: 0,
};

export const EMPTY_FUNNEL: AnalyticsFunnel = {
  discovered: 0,
  matched_70_plus: 0,
  attempted: 0,
  submission_confirmed: 0,
  emailed_hr: 0,
  replies_received: 0,
  interviews: 0,
  updated_at: '',
};

export const EMPTY_CONVERSION: ConversionReport = { platforms: [], phone_handoffs_opened: 0, phone_handoffs_completed: 0 };

export const EMPTY_ANSWER_SOURCES: AnswerSourcesReport = { days: 30, total: 0, jobs: 0, sources: [], asked_most: [] };
