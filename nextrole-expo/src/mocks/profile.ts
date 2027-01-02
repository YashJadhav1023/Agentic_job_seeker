import type {
  AccountsOverview,
  AnswerRuleMeta,
  AtsResult,
  DocumentItem,
  GuidedQuestion,
  ResumeMeta,
  SecretStatus,
  SiteAccount,
  UserProfile,
} from '@/types';

const now = Date.now();
const daysAgo = (d: number) => new Date(now - d * 86_400_000).toISOString();
const hoursAgo = (h: number) => new Date(now - h * 3_600_000).toISOString();

// All 10 exact Standing Answer Rules (SPEC.md Sec 6.4)
export const ANSWER_RULES_META: AnswerRuleMeta[] = [
  {
    key: 'relatives_at_company',
    label: 'Relatives working at the company',
    description: 'Answer whether immediate family members work at the employer.',
    inGuidedQuestions: true,
  },
  {
    key: 'worked_at_company_before',
    label: 'Worked at the company before',
    description: 'State if you were previously employed or contracted there.',
    inGuidedQuestions: true,
  },
  {
    key: 'office_days_in_my_cities',
    label: 'Office days in preferred cities',
    description: 'Accept hybrid schedules inside Bengaluru or Pune.',
    inGuidedQuestions: true,
  },
  {
    key: 'interview_on_working_days',
    label: 'Interview on working days',
    description: 'Available for interview slots Monday through Friday.',
    inGuidedQuestions: true,
  },
  {
    key: 'other_paid_work',
    label: 'Other paid work or consulting',
    description: 'Disclose active side employment when asked.',
    inGuidedQuestions: true,
  },
  {
    key: 'fixed_term_contract',
    label: 'Open to fixed-term contracts',
    description: 'Accept contract roles alongside full-time positions.',
    inGuidedQuestions: true,
  },
  {
    key: 'night_or_overseas_shift',
    label: 'Night or overseas shift overlap',
    description: 'Accept extended US/EU timezone overlap shifts.',
    inGuidedQuestions: true,
  },
  {
    key: 'other_job_offers',
    label: 'Currently holding other job offers',
    description: 'Report active competing written offers.',
    inGuidedQuestions: true,
  },
  {
    key: 'restrictive_agreement',
    label: 'Bound by non-compete or restrictive agreement',
    description: 'Answer non-compete and IP restriction disclosures.',
    inGuidedQuestions: true,
  },
  {
    key: 'salary_without_currency',
    label: 'Format salary as INR/year when form omits currency',
    description: 'Dedicated switch (not in guided setup). Sends "<amount> INR per year" when a form lacks a currency picker.',
    inGuidedQuestions: false,
  },
];

const MASTER_PROMPT = `Candidate: Asha Kulkarni, Senior Platform & DevOps Engineer based in Bengaluru, India (6.5 years experience).
Primary strengths: multi-region AWS EKS / Kubernetes, Terraform modules, GitHub Actions CI/CD, Argo CD, Go/Python tooling, Prometheus/OpenTelemetry observability, FinOps cost reduction (34% compute savings).
Compensation floor: ₹34 LPA INR (India FTE) or $125,000 USD/year (global remote contractor/EOR).
Notice period: 30 days (negotiable to 15 days for strong matches).
Tone rules: concise, factual, metric-backed, zero buzzwords. Never claim unverified certifications or management headcount above 3 engineers.
Refuse silent auto-answers for: PAN/Aadhaar/passport/bank IDs, legal disputes, or equity vesting concessions.`;

const PROFILE_YAML = `version: "2027-01-01T09:15:00Z"
applicant:
  full_name: "Asha Kulkarni"
  email: "asha.kulkarni@example.com"
  phone: "+91 98450 00142"
  location: "Bengaluru, India"
  years_experience: 6.5
  notice_period_days: 30
  work_authorization: "India (citizen); remote global contractor eligible"
compensation:
  currency: "INR"
  current_annual: 3100000
  expected_annual: 4200000
  usd_target_min: 125000
  usd_target_max: 170000
search:
  roles:
    - "Staff Platform Engineer"
    - "Senior DevOps Engineer"
    - "Principal SRE"
    - "Cloud Infrastructure Architect"
  locations:
    - "Bengaluru"
    - "Remote"
    - "Pune"
limits:
  daily_applications: 15
  daily_emails: 10
  platform_apply_minutes: 25
  platform_cooldown_hours: 12
  min_job_years: 4
  max_job_years: 10
hr_outreach:
  attach_resume: true
  api_key: "***"
safety:
  confirmed_by_user: true
  dry_run_default: true
  real_actions_allowed: true
`;

export const MOCK_PROFILE: UserProfile = {
  full_name: 'Asha Kulkarni',
  email: 'asha.kulkarni@example.com',
  phone: '+91 98450 00142',
  location: 'Bengaluru, India',
  headline: 'Senior Platform & DevOps Engineer',
  years_experience: 6.5,
  notice_period_days: 30,
  current_ctc_inr: 3100000,
  expected_ctc_inr: 4200000,
  target_usd_min: 125000,
  target_usd_max: 170000,
  work_authorization: 'India citizen · remote global contractor eligible',
  target_roles: [
    'Staff Platform Engineer',
    'Senior DevOps Engineer',
    'Principal Site Reliability Engineer',
    'Cloud Infrastructure Architect',
  ],
  preferred_locations: ['Bengaluru', 'Remote', 'Pune', 'Hyderabad'],
  skill_years: {
    Kubernetes: 5,
    AWS: 6,
    Terraform: 5,
    'GitHub Actions': 4,
    Go: 3,
    Python: 5,
    Prometheus: 4,
    PostgreSQL: 4,
  },
  master_prompt: MASTER_PROMPT,
  master_prompt_additions: [
    'Mention reducing EKS NAT gateway and idle node spend by 34% across 42 microservices.',
    'If asked about on-call, confirm comfort with weekly rotating primary/secondary schedules.',
    'For US/EU remote postings, clarify UTC+5:30 with 4h daily overlap until 10:30 PM IST.',
  ],
  answer_rules: {
    relatives_at_company: false,
    worked_at_company_before: false,
    office_days_in_my_cities: true,
    interview_on_working_days: true,
    other_paid_work: false,
    fixed_term_contract: null,
    night_or_overseas_shift: null,
    other_job_offers: false,
    restrictive_agreement: false,
    salary_without_currency: true,
  },
  title_filter: {
    include: ['Platform', 'DevOps', 'SRE', 'Infrastructure', 'Cloud'],
    exclude: ['Intern', 'Support L1', 'Mainframe', 'SAP Basis'],
    source: 'own',
    left_out: ['Build & Release Engineer (Desktop Installers)'],
  },
  limits: {
    daily_applications: 15,
    daily_emails: 10,
    platform_apply_minutes: 25,
    platform_cooldown_hours: 12,
    min_job_years: 4,
    max_job_years: 10,
  },
  safety: {
    confirmed_by_user: true,
    dry_run_default: true,
    real_actions_allowed: true,
  },
  version: 'v-2027-01-01-0915',
  yaml: PROFILE_YAML,
};

export const MOCK_GUIDED_QUESTIONS: GuidedQuestion[] = [
  {
    key: 'notice_period_days',
    group: 'Availability',
    type: 'number',
    question: 'What is your official notice period in days?',
    options: [],
    unit: 'days',
    min: 0,
    max: 120,
    whole: true,
    required: true,
    current_value: '30',
  },
  {
    key: 'expected_ctc_inr',
    group: 'Compensation',
    type: 'money',
    question: 'Minimum expected annual base compensation (India FTE)?',
    options: [],
    required: true,
    current_value: '4200000 INR / year',
  },
  {
    key: 'work_mode_pref',
    group: 'Location',
    type: 'choice',
    question: 'Which work arrangement do you prioritize first?',
    options: [
      { value: 'remote', label: 'Remote first' },
      { value: 'hybrid', label: 'Hybrid in Bengaluru or Pune' },
      { value: 'either', label: 'Remote or hybrid' },
    ],
    required: true,
    current_value: 'either',
  },
  {
    key: 'fixed_term_contract',
    group: 'Standing rules',
    type: 'yes_no_ask',
    question: 'Should NextRole accept fixed-term contract roles?',
    options: [
      { value: 'yes', label: 'Yes' },
      { value: 'no', label: 'No' },
      { value: 'ask', label: 'Ask each time' },
    ],
    required: false,
    current_value: 'ask',
  },
  {
    key: 'skill_years.Crossplane',
    group: 'Missing skill years',
    type: 'number',
    question: 'How many years of hands-on Crossplane experience do you have?',
    options: [],
    unit: 'years',
    min: 0,
    max: 15,
    whole: false,
    required: false,
    current_value: '',
  },
  {
    key: 'preferred_locations',
    group: 'Location',
    type: 'list',
    question: 'List preferred cities (no commas inside entries).',
    options: [],
    required: true,
    current_value: 'Bengaluru, Remote, Pune, Hyderabad',
  },
];

export const MOCK_RESUME: ResumeMeta = {
  filename: 'asha-kulkarni-platform-2027.pdf',
  bytes: 186_420,
  sha256_short: '9f4b21c8e3d7',
  readable: true,
  pages: 2,
  extracted_skills: [
    'Kubernetes',
    'AWS',
    'Terraform',
    'GitHub Actions',
    'Argo CD',
    'Go',
    'Python',
    'Prometheus',
    'OpenTelemetry',
    'PostgreSQL',
    'Linux',
    'Docker',
  ],
  updated_at: daysAgo(2),
  naukri_synced_at: daysAgo(5),
};

export const MOCK_ATS_RESULT: AtsResult = {
  source: 'saved',
  filename: 'asha-kulkarni-platform-2027.pdf',
  score: 88,
  matched_keywords: ['Kubernetes', 'Terraform', 'AWS', 'GitHub Actions', 'Go', 'Prometheus', 'OpenTelemetry', 'Argo CD'],
  missing_keywords: ['Crossplane', 'eBPF', 'Backstage'],
  format_checks: [
    { label: 'Extractable text layer', passed: true, note: 'All 2 pages parsed cleanly.' },
    { label: 'Single-column ATS layout', passed: true, note: 'Zero tables or clipped text boxes.' },
    { label: 'Contact header readable', passed: true, note: 'Email and phone parsed without artifacts.' },
    { label: 'File size under 5 MB', passed: true, note: '182 KB PDF/A compliant.' },
  ],
  checked_at: hoursAgo(3),
};

// All 3 Document Vault tiers incl. all 5 blocked KYC types (SPEC.md Sec 6.6)
export const MOCK_DOCUMENTS: DocumentItem[] = [
  // auto
  {
    doc_type: 'cover_letter',
    label: 'Cover letter',
    tier: 'auto',
    allowed_extensions: ['.pdf', '.docx', '.doc'],
    description: 'Attached automatically when an application requests a cover letter.',
    uploaded: true,
    filename: 'asha-cover-letter.pdf',
    bytes: 64_100,
    mime: 'application/pdf',
    uploaded_at: daysAgo(6),
  },
  {
    doc_type: 'certifications',
    label: 'Certifications (CKA / AWS)',
    tier: 'auto',
    allowed_extensions: ['.pdf', '.png', '.jpg', '.jpeg'],
    description: 'Attached when certificate proof is requested.',
    uploaded: true,
    filename: 'cka-aws-sa-pro.pdf',
    bytes: 412_800,
    mime: 'application/pdf',
    uploaded_at: daysAgo(19),
  },
  {
    doc_type: 'degree',
    label: 'University degree',
    tier: 'auto',
    allowed_extensions: ['.pdf', '.png', '.jpg', '.jpeg'],
    description: 'B.E. Computer Science transcript summary.',
    uploaded: false,
  },
  {
    doc_type: 'photo',
    label: 'Profile headshot',
    tier: 'auto',
    allowed_extensions: ['.jpg', '.jpeg', '.png'],
    description: 'Square photo used only by portals requiring headshots.',
    uploaded: false,
  },
  {
    doc_type: 'portfolio',
    label: 'Architecture portfolio',
    tier: 'auto',
    allowed_extensions: ['.pdf'],
    description: 'Redacted Terraform & Kubernetes case studies.',
    uploaded: true,
    filename: 'platform-case-studies.pdf',
    bytes: 1_240_500,
    mime: 'application/pdf',
    uploaded_at: daysAgo(11),
  },
  // ask
  {
    doc_type: 'payslips',
    label: 'Recent payslips',
    tier: 'ask',
    allowed_extensions: ['.pdf'],
    description: 'Never attached silently — requires explicit approval per employer.',
    uploaded: true,
    filename: 'payslips-q4-redacted.pdf',
    bytes: 298_000,
    mime: 'application/pdf',
    uploaded_at: daysAgo(14),
  },
  {
    doc_type: 'offer_letter',
    label: 'Previous offer letter',
    tier: 'ask',
    allowed_extensions: ['.pdf'],
    description: 'Held for manual approval only.',
    uploaded: false,
  },
  {
    doc_type: 'relieving_letter',
    label: 'Relieving letter',
    tier: 'ask',
    allowed_extensions: ['.pdf'],
    description: 'Held for manual approval only.',
    uploaded: false,
  },
  // blocked KYC (server rejects 403)
  {
    doc_type: 'pan',
    label: 'PAN card',
    tier: 'blocked',
    allowed_extensions: [],
    description: 'Government tax ID',
    uploaded: false,
    blocked_reason: 'PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.',
  },
  {
    doc_type: 'aadhaar',
    label: 'Aadhaar card',
    tier: 'blocked',
    allowed_extensions: [],
    description: 'National identity card',
    uploaded: false,
    blocked_reason: 'PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.',
  },
  {
    doc_type: 'passport',
    label: 'Passport',
    tier: 'blocked',
    allowed_extensions: [],
    description: 'International travel document',
    uploaded: false,
    blocked_reason: 'PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.',
  },
  {
    doc_type: 'form16',
    label: 'Form 16',
    tier: 'blocked',
    allowed_extensions: [],
    description: 'Annual tax filing statement',
    uploaded: false,
    blocked_reason: 'PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.',
  },
  {
    doc_type: 'bank_details',
    label: 'Bank account details',
    tier: 'blocked',
    allowed_extensions: [],
    description: 'Cancelled cheque or account statement',
    uploaded: false,
    blocked_reason: 'PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.',
  },
];

// ALL 13 exact ALLOWED_SECRETS names (write-only booleans, zero values!) — SPEC.md Sec 4.7
export const MOCK_SECRETS: SecretStatus[] = [
  { name: 'gmail_app_password', label: 'Gmail app password', group: 'Mail & Alerts', configured: true, updated_at: daysAgo(12) },
  { name: 'telegram_bot_token', label: 'Telegram bot token', group: 'Mail & Alerts', configured: true, updated_at: daysAgo(21) },
  { name: 'reacher.env', label: 'Reacher verifier config', group: 'Mail & Alerts', configured: false },
  { name: 'kiro_api_key', label: 'Kiro API key', group: 'AI Models', configured: false },
  { name: 'llm_api_key', label: 'Primary LLM API key', group: 'AI Models', configured: true, updated_at: daysAgo(4) },
  { name: 'groq_api_key', label: 'Groq API key', group: 'AI Models', configured: true, cooldown_until: new Date(now + 18 * 60_000).toISOString(), cooldown_reason: 'Rate limited (429) — cooling down' },
  { name: 'openai_api_key', label: 'OpenAI API key', group: 'AI Models', configured: true, updated_at: daysAgo(15) },
  { name: 'gemini_api_key', label: 'Gemini API key', group: 'AI Models', configured: true, updated_at: daysAgo(7) },
  { name: 'grok_api_key', label: 'Grok API key', group: 'AI Models', configured: false },
  { name: 'firecrawl_api_key', label: 'Firecrawl API key', group: 'Search & Discovery', configured: true, updated_at: daysAgo(9) },
  { name: 'jina_api_key', label: 'Jina reader API key', group: 'Search & Discovery', configured: false },
  { name: 'openwebninja_api_key', label: 'OpenWebNinja API key', group: 'Search & Discovery', configured: true, updated_at: daysAgo(17) },
  { name: 'serpapi_api_key', label: 'SerpAPI key', group: 'Search & Discovery', configured: false },
];

export const MOCK_ACCOUNTS: AccountsOverview = {
  platforms: {
    linkedin: false,
    naukri: true,
    indeed: true,
  },
  gmail: {
    user: 'asha.kulkarni@example.com',
    app_password: true,
    last_verified_at: hoursAgo(2),
  },
  remote_browser_url: 'https://hub.nextrole.example/browser',
};

// Zero-credential view (no emails, passwords, or cookies!)
export const MOCK_SITE_ACCOUNTS: SiteAccount[] = [
  {
    id: 'sa-naukri',
    host: 'www.naukri.com',
    platform_label: 'Naukri',
    source: 'signed_in_by_you',
    status: 'confirmed',
    state: 'signed_in',
    updated_at: hoursAgo(3),
    detail: 'Session cookie valid for auto-apply and resume sync.',
  },
  {
    id: 'sa-linkedin',
    host: 'www.linkedin.com',
    platform_label: 'LinkedIn',
    source: 'signed_in_by_you',
    status: 'pending',
    state: 'needs_sign_in',
    updated_at: hoursAgo(1),
    detail: 'Session expired on checkpoint redirect; open remote sign-in.',
  },
  {
    id: 'sa-indeed',
    host: 'in.indeed.com',
    platform_label: 'Indeed',
    source: 'signed_in_by_you',
    status: 'confirmed',
    state: 'saved',
    updated_at: daysAgo(2),
    detail: 'Discovery enabled; applications open on phone handoff.',
  },
  {
    id: 'sa-northwind',
    host: 'careers.northwind-cloud.example',
    platform_label: 'Northwind Careers',
    source: 'created_by_app',
    status: 'pending',
    state: 'unfinished',
    updated_at: hoursAgo(5),
    detail: 'Done was tapped before server confirmed signed-in state.',
  },
];
