import type { Job, QuickFindEntry, Tool } from '@/types';

const FILLER_WORDS = new Set(['a', 'an', 'the', 'to', 'for', 'my', 'on', 'in', 'of', 'and', 'open', 'go', 'show']);

function normalizeQueryText(input: string): string {
  return input
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    // Preserve C++, C#, .NET tokens cleanly
    .replace(/c\+\+/g, 'cpp')
    .replace(/c#/g, 'csharp')
    .replace(/\.net/g, 'dotnet')
    .replace(/[^a-z0-9\s_-]+/g, ' ')
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function tokenize(input: string): string[] {
  const norm = normalizeQueryText(input);
  if (!norm) return [];
  const raw = norm.split(' ');
  const filtered = raw.filter((w) => !FILLER_WORDS.has(w));
  return filtered.length > 0 ? filtered : raw;
}

export function editDistance(a: string, b: string): number {
  if (a === b) return 0;
  if (a.length === 0) return b.length;
  if (b.length === 0) return a.length;

  const prev = new Array<number>(b.length + 1);
  const curr = new Array<number>(b.length + 1);
  for (let j = 0; j <= b.length; j += 1) prev[j] = j;

  for (let i = 1; i <= a.length; i += 1) {
    curr[0] = i;
    for (let j = 1; j <= b.length; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      curr[j] = Math.min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
    }
    for (let j = 0; j <= b.length; j += 1) prev[j] = curr[j];
  }
  return prev[b.length];
}

function scoreField(queryToken: string, candidateText: string): number {
  if (!candidateText) return 0;
  if (candidateText === queryToken) return 100;
  if (candidateText.startsWith(queryToken)) return 85;
  if (candidateText.includes(queryToken)) return 65;

  const words = candidateText.split(' ');
  let best = 0;
  for (const w of words) {
    if (w.startsWith(queryToken)) {
      best = Math.max(best, 80);
    } else if (queryToken.length >= 3 && Math.abs(w.length - queryToken.length) <= 2) {
      const dist = editDistance(queryToken, w);
      const maxAllowed = queryToken.length >= 6 ? 2 : 1;
      if (dist <= maxAllowed) {
        best = Math.max(best, 52 - dist * 12);
      }
    }
  }
  return best;
}

export const STATIC_QUICK_FIND_ENTRIES: QuickFindEntry[] = [
  { id: 'scr-home', kind: 'screen', title: 'Home', subtitle: 'Today KPIs, alerts, and recent runs', keywords: ['today', 'dashboard', 'status'], route: '/(tabs)/home' },
  { id: 'scr-review', kind: 'screen', title: 'Review inbox', subtitle: 'Jobs waiting for your confirmation', keywords: ['review', 'receipts', 'stopped', 'check'], route: '/(tabs)/home/review' },
  { id: 'scr-decisions', kind: 'screen', title: 'Waiting decisions', subtitle: 'Unsure messages and outage jobs', keywords: ['unsure', 'outage', 'decide', 'duplicate'], route: '/(tabs)/home/decisions' },
  { id: 'scr-analytics', kind: 'screen', title: 'Analytics', subtitle: 'Funnel, conversion, and answer sources', keywords: ['funnel', 'conversion', 'metrics', 'sources'], route: '/(tabs)/home/analytics' },
  { id: 'scr-runs', kind: 'screen', title: 'Runs and queue', subtitle: 'Active parallel runs and log history', keywords: ['runs', 'queue', 'logs', 'progress'], route: '/(tabs)/home/runs' },
  { id: 'scr-jobs', kind: 'screen', title: 'Jobs pipeline', subtitle: 'To apply, applied, failed, and archived', keywords: ['jobs', 'pipeline', 'apply', 'list'], route: '/(tabs)/jobs' },
  { id: 'scr-search', kind: 'screen', title: 'Search jobs', subtitle: 'Multi-board, LinkedIn, and career scans', keywords: ['search', 'discover', 'scan', 'linkedin', 'naukri'], route: '/(tabs)/jobs/search' },
  { id: 'scr-contacts', kind: 'screen', title: 'HR contacts', subtitle: 'Discovered recruiters and suppression list', keywords: ['hr', 'contacts', 'recruiters', 'suppress'], route: '/(tabs)/jobs/contacts' },
  { id: 'scr-replies', kind: 'screen', title: 'Recruiter replies', subtitle: 'Inbox drafts and Gmail scan', keywords: ['replies', 'email', 'gmail', 'inbox'], route: '/(tabs)/jobs/replies' },
  { id: 'scr-whatsapp', kind: 'screen', title: 'WhatsApp outreach', subtitle: 'Pairing code, consent lock, and bulk sends', keywords: ['whatsapp', 'qr', 'pair', 'outreach'], route: '/(tabs)/jobs/whatsapp' },
  { id: 'scr-agent', kind: 'screen', title: 'All 66 tools', subtitle: 'Browse and invoke every hub tool', keywords: ['tools', 'mcp', 'agent', 'catalog'], route: '/(tabs)/agent' },
  { id: 'scr-questions', kind: 'screen', title: 'Form questions', subtitle: 'Live waits and saved Memory Vault Q&A', keywords: ['questions', 'qa', 'memory', 'vault', 'answers'], route: '/(tabs)/agent/questions' },
  { id: 'scr-alarms', kind: 'screen', title: 'Scheduled alarms', subtitle: 'Server-local automation schedules', keywords: ['alarms', 'schedule', 'cron', 'autopilot'], route: '/(tabs)/agent/alarms' },
  { id: 'scr-prompt', kind: 'screen', title: 'Master prompt', subtitle: 'Profile prompt editor and Q&A preview', keywords: ['master', 'prompt', 'preview', 'simulate'], route: '/(tabs)/agent/master-prompt' },
  { id: 'scr-layouts', kind: 'screen', title: 'Form layouts', subtitle: 'Zero-PII employer form recipes', keywords: ['layouts', 'ats', 'recipes', 'structure'], route: '/(tabs)/agent/layouts' },
  { id: 'scr-mcp', kind: 'screen', title: 'MCP inspector', subtitle: 'Raw JSON-RPC diagnostics', keywords: ['mcp', 'rpc', 'json', 'debug'], route: '/(tabs)/agent/mcp-inspector' },
  { id: 'scr-attention', kind: 'screen', title: 'Attention queue', subtitle: 'OTP codes, sign-ins, and human checks', keywords: ['otp', 'captcha', 'login', 'human', 'wait'], route: '/attention' },
  { id: 'set-profile', kind: 'setting', title: 'Profile and theme', subtitle: 'Identity, appearance, and disconnect', keywords: ['profile', 'theme', 'dark', 'light', 'disconnect'], route: '/(tabs)/profile' },
  { id: 'set-editor', kind: 'setting', title: 'YAML profile editor', subtitle: 'Full 64 KB schema with If-Match lock', keywords: ['yaml', 'json', 'profile', 'editor'], route: '/(tabs)/profile/editor' },
  { id: 'set-guided', kind: 'setting', title: 'Guided questions', subtitle: 'Preview diff before saving answers', keywords: ['guided', 'onboarding', 'setup'], route: '/(tabs)/profile/guided' },
  { id: 'set-rules', kind: 'setting', title: 'Standing answer rules', subtitle: '10 yes/no/ask policy switches', keywords: ['rules', 'salary', 'relatives', 'contract'], route: '/(tabs)/profile/rules' },
  { id: 'set-resume', kind: 'setting', title: 'Active resume PDF', subtitle: 'Upload, download, or sync to Naukri', keywords: ['resume', 'pdf', 'cv', 'naukri'], route: '/(tabs)/profile/resume' },
  { id: 'set-ats', kind: 'setting', title: 'ATS checker', subtitle: 'Match resume keywords up to 12k chars', keywords: ['ats', 'keywords', 'score'], route: '/(tabs)/profile/ats' },
  { id: 'set-vault', kind: 'setting', title: 'Document vault', subtitle: 'Auto, ask, and blocked KYC files', keywords: ['documents', 'vault', 'kyc', 'pan', 'aadhaar'], route: '/(tabs)/profile/vault' },
  { id: 'set-accounts', kind: 'setting', title: 'Accounts and site logins', subtitle: 'Platforms, Gmail SMTP, and saved hosts', keywords: ['accounts', 'gmail', 'smtp', 'linkedin', 'naukri'], route: '/(tabs)/profile/accounts' },
  { id: 'set-secrets', kind: 'setting', title: 'API keys and secrets', subtitle: '13 write-only keys and cooldown status', keywords: ['secrets', 'keys', 'api', 'groq', 'openai', 'gemini'], route: '/(tabs)/profile/secrets' },
  { id: 'set-naukri', kind: 'setting', title: 'Naukri alerts', subtitle: 'Email sync toggle and manual pull', keywords: ['naukri', 'alerts', 'email'], route: '/(tabs)/profile/naukri-alerts' },
  { id: 'set-notif', kind: 'setting', title: 'Notifications', subtitle: 'FCM, ntfy topic, and Telegram test', keywords: ['notifications', 'fcm', 'ntfy', 'telegram', 'push'], route: '/(tabs)/profile/notifications' },
];

export function buildQuickFindIndex(jobs: Job[], tools: Tool[]): QuickFindEntry[] {
  const jobEntries: QuickFindEntry[] = jobs.slice(0, 100).map((job) => ({
    id: `job-${job.id}`,
    kind: 'job',
    title: job.title,
    subtitle: `${job.company}  ${job.location}`,
    keywords: [job.platform, ...job.matched_skills.slice(0, 5), job.status],
    route: `/(tabs)/jobs/${job.id}`,
    jobId: job.id,
  }));

  const toolEntries: QuickFindEntry[] = tools.map((tool) => ({
    id: `tool-${tool.name}`,
    kind: 'tool',
    title: tool.name,
    subtitle: tool.description,
    keywords: [tool.category, tool.goesOut ? 'live send external' : 'safe'],
    route: `/(tabs)/agent/tool/${tool.name}`,
    toolName: tool.name,
    goesOut: tool.goesOut,
    destructive: tool.destructive,
  }));

  return [...STATIC_QUICK_FIND_ENTRIES, ...jobEntries, ...toolEntries];
}

export function searchQuickFind(entries: QuickFindEntry[], query: string): QuickFindEntry[] {
  const tokens = tokenize(query);
  if (tokens.length === 0) {
    const screens = entries.filter((e) => e.kind === 'screen' || e.kind === 'setting').slice(0, 8);
    const jobs = entries.filter((e) => e.kind === 'job').slice(0, 4);
    const tools = entries.filter((e) => e.kind === 'tool').slice(0, 6);
    return [...screens, ...jobs, ...tools];
  }

  const scored: Array<{ entry: QuickFindEntry; score: number }> = [];
  for (const entry of entries) {
    const titleNorm = normalizeQueryText(entry.title);
    const subtitleNorm = normalizeQueryText(entry.subtitle);
    const kwNorm = normalizeQueryText(entry.keywords.join(' '));

    let total = 0;
    let matchedAll = true;
    for (const token of tokens) {
      const sTitle = scoreField(token, titleNorm) * 1.6;
      const sKw = scoreField(token, kwNorm) * 1.1;
      const sSub = scoreField(token, subtitleNorm) * 0.7;
      const best = Math.max(sTitle, sKw, sSub);
      if (best < 28) {
        matchedAll = false;
        break;
      }
      total += best;
    }

    if (matchedAll && total > 0) {
      scored.push({ entry, score: total });
    }
  }

  scored.sort((a, b) => b.score - a.score);

  // Enforce SPEC.md Sec 6.6 result caps: max 8 jobs, max 20 tools
  const out: QuickFindEntry[] = [];
  let jobCount = 0;
  let toolCount = 0;
  for (const { entry } of scored) {
    if (entry.kind === 'job') {
      if (jobCount >= 8) continue;
      jobCount += 1;
    } else if (entry.kind === 'tool') {
      if (toolCount >= 20) continue;
      toolCount += 1;
    }
    out.push(entry);
    if (out.length >= 36) break;
  }
  return out;
}
