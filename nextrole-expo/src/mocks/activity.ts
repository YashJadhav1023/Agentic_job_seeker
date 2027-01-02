import type {
  Alarm,
  AnalyticsFunnel,
  AnswerSourcesReport,
  AutomationStatus,
  ConversionReport,
  PausedService,
  QueueSnapshot,
  RunDetail,
  RunSummary,
  SchedulerStatus,
  TodaySummary,
} from '@/types';

const now = Date.now();
const minsAgo = (m: number) => new Date(now - m * 60_000).toISOString();
const hoursAgo = (h: number) => new Date(now - h * 3_600_000).toISOString();
const minsAhead = (m: number) => new Date(now + m * 60_000).toISOString();

export const MOCK_TODAY_SUMMARY: TodaySummary = {
  applications_today: 7,
  applications_limit: 15,
  emails_today: 4,
  emails_limit: 10,
  replies_today: 2,
  strong_matches_today: 11,
  avg_match_score: 88,
};

export const MOCK_AUTOMATION_STATUS: AutomationStatus = {
  state: 'Running',
  dry_run: true,
  real_actions_allowed: true,
  autopilot_stopped: false,
  scheduler_thread_running: true,
  next_scheduled_at: minsAhead(140),
  last_seen_at: minsAgo(0),
};

export const MOCK_PAUSED_SERVICES: PausedService[] = [
  {
    service: 'ai',
    label: 'Groq fallback model',
    reason: 'Temporary 429 cooldown — primary LLM remains active.',
    open_until: minsAhead(18),
  },
  {
    service: 'browser',
    label: 'LinkedIn session',
    reason: 'Sign-in checkpoint needed before LinkedIn jobs can resume.',
  },
];

export const MOCK_RUNS: RunSummary[] = [
  {
    run_id: 'run-2027-0101-a1',
    title: 'Apply batch · Platform roles',
    tool: 'apply_to_jobs',
    status: 'running',
    dry_run: true,
    done: 4,
    total: 12,
    started_at: minsAgo(9),
    updated_at: minsAgo(0),
    can_stop: true,
    answers_kept: true,
    summary_note: 'Practice mode — no external forms submitted.',
  },
  {
    run_id: 'run-2027-0101-b2',
    title: 'Career page scan · Bengaluru',
    tool: 'career_scan',
    status: 'queued',
    dry_run: true,
    done: 0,
    total: 18,
    started_at: minsAgo(2),
    updated_at: minsAgo(2),
    can_stop: true,
  },
  {
    run_id: 'run-2027-0101-a0',
    title: 'Morning multi-board search',
    tool: 'global_search',
    status: 'completed',
    dry_run: true,
    done: 24,
    total: 24,
    started_at: hoursAgo(3),
    updated_at: hoursAgo(2.7),
    can_stop: false,
    summary_note: 'Saved 11 roles scored >= 80.',
  },
  {
    run_id: 'run-2026-1231-d4',
    title: 'Apply batch · FinTech remote',
    tool: 'apply_to_jobs',
    status: 'failed',
    dry_run: false,
    done: 2,
    total: 3,
    started_at: hoursAgo(9),
    updated_at: hoursAgo(8.5),
    can_stop: false,
    answers_kept: true,
    summary_note: 'Solstice FinTech stopped before confirmation receipt.',
  },
  {
    run_id: 'run-2026-1230-c1',
    title: 'HR outreach · Cloud Infra',
    tool: 'send_hr_emails',
    status: 'completed',
    dry_run: false,
    done: 5,
    total: 5,
    started_at: hoursAgo(26),
    updated_at: hoursAgo(25.8),
    can_stop: false,
    summary_note: '5 emails accepted by Gmail SMTP.',
  },
];

export const MOCK_QUEUE_SNAPSHOT: QueueSnapshot = {
  running: [MOCK_RUNS[0]],
  queued: [MOCK_RUNS[1]],
  max_parallel: 3,
};

export const MOCK_RUN_DETAILS: Record<string, RunDetail> = {
  'run-2027-0101-a1': {
    ...MOCK_RUNS[0],
    logs: [
      '[16:20:04] INFO  run-2027-0101-a1 started (tool=apply_to_jobs, dry_run=true, count=12)',
      '[16:20:06] INFO  safety check: daily_cap=7/15, stop_switch=off, real_actions=allowed',
      '[16:21:18] INFO  [4123] Deccan Grid Labs — skipped (already_applied)',
      '[16:22:41] INFO  [4144] Loomis Compute — practice form passed (8/8 fields mapped)',
      '[16:24:05] INFO  [4111] Quillmark Data — practice preview completed (source=master_prompt)',
      '[16:26:12] INFO  [4102] Northwind Cloud India — stage=filling (nothing_sent_yet=true)',
      '[16:28:55] WARN  [4108] Kestrel Systems — waiting_for=your_answer (attention_id=702)',
      '[16:29:19] INFO  [4102] filling step 3/4 (Kubernetes experience: 5 yrs)',
    ],
    application_outcomes: [
      { job_id: 4144, title: 'Developer Experience Engineer', company: 'Loomis Compute', status: 'queued', submission_confirmed: false, note: 'Practice preview passed; nothing submitted.' },
      { job_id: 4111, title: 'Cloud Infrastructure Architect', company: 'Quillmark Data', status: 'queued', submission_confirmed: false, note: 'Practice preview passed.' },
      { job_id: 4108, title: 'Principal Site Reliability Engineer', company: 'Kestrel Systems', status: 'needs_input', submission_confirmed: false, note: 'Paused for notice buyout question.' },
      { job_id: 4102, title: 'Staff Platform Engineer', company: 'Northwind Cloud India', status: 'queued', submission_confirmed: false, note: 'Currently filling step 3 of 4.' },
    ],
  },
  'run-2026-1231-d4': {
    ...MOCK_RUNS[3],
    logs: [
      '[07:10:02] INFO  run-2026-1231-d4 started (tool=apply_to_jobs, dry_run=false, count=3)',
      '[07:14:22] INFO  [4123] Deccan Grid Labs — submission_confirmed=true (receipt #DG-8841)',
      '[07:19:47] INFO  [4125] Verbena Payments — HR outreach recorded',
      '[07:28:11] ERROR [4116] Solstice FinTech — confirmation timed out after submit click',
      '[07:28:12] WARN  [4116] marked sent=maybe; do not blindly retry without checking Sent mail',
    ],
    application_outcomes: [
      { job_id: 4123, title: 'Senior Cloud Security & Platform Eng', company: 'Deccan Grid Labs', status: 'applied', submission_confirmed: true, note: 'Verified confirmation email #DG-8841.' },
      { job_id: 4125, title: 'Staff Infrastructure Engineer', company: 'Verbena Payments', status: 'applied', submission_confirmed: true, note: 'Emailed HR lead with resume.' },
      { job_id: 4116, title: 'Senior Release & Reliability Engineer', company: 'Solstice FinTech', status: 'unconfirmed', submission_confirmed: false, note: 'Timed out after submit — verify receipt first.' },
    ],
  },
};

export const MOCK_ALARMS: Alarm[] = [
  {
    id: 'alm-morning-search',
    label: 'Morning discovery sweep',
    time: '09:15',
    days: ['mon', 'tue', 'wed', 'thu', 'fri'],
    tasks: ['global_search', 'scan_posts'],
    enabled: true,
    dry_run: true,
    auto_apply: false,
    bulk_limit: 25,
    next_run_at: minsAhead(140),
    last_run_at: hoursAgo(3),
  },
  {
    id: 'alm-midday-apply',
    label: 'Practice apply batch',
    time: '13:30',
    days: ['mon', 'wed', 'fri'],
    tasks: ['linkedin_apply', 'naukri_apply'],
    enabled: true,
    dry_run: true,
    auto_apply: true,
    bulk_limit: 10,
    next_run_at: minsAhead(320),
    last_run_at: hoursAgo(22),
  },
  {
    id: 'alm-hr-live',
    label: 'Live HR outreach wave',
    time: '10:45',
    days: ['tue', 'thu'],
    tasks: ['send_emails'],
    enabled: false,
    dry_run: false,
    auto_apply: false,
    bulk_limit: 6,
    last_run_at: hoursAgo(50),
  },
];

export const MOCK_SCHEDULER_STATUS: SchedulerStatus = {
  thread_running: true,
  server_timezone: 'Asia/Kolkata (IST)',
  active_alarms: 2,
  next_fire_at: minsAhead(140),
  max_parallel: 3,
};

export const MOCK_FUNNEL: AnalyticsFunnel = {
  discovered: 184,
  matched_70_plus: 76,
  attempted: 41,
  submission_confirmed: 28,
  emailed_hr: 19,
  replies_received: 7,
  interviews: 3,
  updated_at: minsAgo(4),
};

export const MOCK_CONVERSION: ConversionReport = {
  platforms: [
    { platform: 'linkedin', attempted: 16, confirmed: 11, needs_owner: 2, failed: 3, conversion_pct: 69 },
    { platform: 'naukri', attempted: 12, confirmed: 9, needs_owner: 1, failed: 2, conversion_pct: 75 },
    { platform: 'wellfound', attempted: 8, confirmed: 6, needs_owner: 1, failed: 1, conversion_pct: 75 },
    { platform: 'direct', attempted: 5, confirmed: 2, needs_owner: 2, failed: 1, conversion_pct: 40 },
  ],
  phone_handoffs_opened: 6,
  phone_handoffs_completed: 4,
};

export const MOCK_ANSWER_SOURCES: AnswerSourcesReport = {
  days: 30,
  total: 164,
  jobs: 34,
  sources: [
    { source: 'profile', label: 'Profile YAML', count: 62, percent: 38 },
    { source: 'saved_answer', label: 'Memory Vault', count: 38, percent: 23 },
    { source: 'rule', label: 'Standing rules', count: 29, percent: 18 },
    { source: 'master_prompt', label: 'Master prompt', count: 21, percent: 13 },
    { source: 'owner', label: 'Answered by you', count: 10, percent: 6 },
    { source: 'ai', label: 'Drafted by AI', count: 4, percent: 2 },
  ],
  asked_most: [
    { topic: 'notice_period', count: 24 },
    { topic: 'expected_compensation', count: 19 },
    { topic: 'kubernetes_years', count: 14 },
    { topic: 'hybrid_overlap', count: 11 },
    { topic: 'work_authorization', count: 9 },
  ],
};
