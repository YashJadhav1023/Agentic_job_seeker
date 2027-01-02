// Pure helpers for the Live copilot: which pages may be loaded, how the server's page scripts are run, and how their
// reports are read. Nothing here writes a page script of its own.

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown): string => (typeof v === 'string' ? v : '');

/** `https://host[:port]`, or '' for anything else. React Native's URL has no `origin`. */
export function originOf(url: string): string {
  const match = /^https:\/\/([^/?#\\]+)/i.exec(url);
  if (!match || /[@\s%]/.test(match[1])) return '';
  return `https://${match[1].toLowerCase().replace(/:443$/, '')}`;
}

export function isAllowed(url: string, allowed: readonly string[]): boolean {
  const origin = originOf(url);
  return origin !== '' && allowed.includes(origin);
}

export interface CopilotPlan {
  url: string;
  allowed: string[];
  /** Set when the page must not be loaded. */
  refusal?: string;
  js: string;
  statusJs: string;
  resumeJs: string;
  resume: { available: boolean; name: string; reason: string; maxBytes: number };
  fields: Array<{ id: string; label: string; value: string }>;
  taskId?: number;
}

export function readPayload(payload: unknown): CopilotPlan {
  const p = obj(payload);
  const url = str(p.url);
  const allowed = (Array.isArray(p.allowed_origins) ? p.allowed_origins : [])
    .map((entry) => originOf(str(entry)))
    .filter(Boolean);
  const resume = obj(p.resume);
  const refusal = !url
    ? 'Your server has no verified employer page for this job.'
    : !allowed.length
      ? 'Your server did not say which addresses are approved, so the page was not loaded.'
      : !isAllowed(url, allowed)
        ? `The page address ${originOf(url) || '(not https)'} is not approved for this job, so it was not loaded.`
        : undefined;
  return {
    url,
    allowed,
    refusal,
    js: str(p.js),
    statusJs: str(p.status_js),
    resumeJs: str(p.resume_js),
    resume: {
      available: resume.available === true,
      name: str(resume.name),
      reason: str(resume.reason),
      maxBytes: Number(resume.max_bytes) || 0,
    },
    fields: Object.entries(obj(p.fields)).map(([id, value]) => ({
      id,
      label: id.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()),
      value: String(value),
    })),
    taskId: typeof p.task_id === 'number' ? p.task_id : undefined,
  };
}

/** Runs one server script and posts its result back. The page's own origin is checked again at run time. */
export function wrapScript(script: string, tag: string, allowed: readonly string[]): string {
  const body = script.trim().replace(/;+$/, '');
  return `(function(){
var send=function(m){m.nr=${JSON.stringify(tag)};window.ReactNativeWebView.postMessage(JSON.stringify(m));};
try{
if(location.protocol!=='https:'||${JSON.stringify(allowed)}.indexOf('https://'+location.host.toLowerCase())<0){send({error:'origin'});return;}
var r=(
${body}
);
send({result:r});
}catch(e){send({error:'script'});}
})();true;`;
}

export interface PageQuestion {
  id: string;
  title: string;
  options: string[];
  multi: boolean;
  required: boolean;
  now: string;
  /** Exactly as the page listed it; sent back unchanged. */
  raw: Obj;
}

export interface PageReport {
  state: string;
  filled: number;
  missing: number;
  pending: boolean;
  /** undefined when this report carries no list. */
  questions?: PageQuestion[];
  manual?: string[];
  resume?: { status: string; reason: string; message: string };
}

function readReport(value: unknown): PageReport {
  const r = obj(value);
  // The resume script answers with {status, reason}; the other scripts nest it under `resume`.
  const resume = obj(typeof r.status === 'string' ? r : r.resume);
  return {
    state: str(r.state),
    filled: Number(r.filled) || 0,
    missing: Number(r.missing) || 0,
    pending: r.pending === true,
    questions: Array.isArray(r.questions)
      ? r.questions.map(obj).map((q) => ({
          id: str(q.id),
          title: str(q.title) || str(q.label),
          options: Array.isArray(q.options) ? q.options.map(String) : [],
          multi: q.multi === true,
          required: q.required === true,
          now: str(q.now),
          raw: q,
        })).filter((q) => q.id && q.title)
      : undefined,
    manual: Array.isArray(r.manual) ? r.manual.map((m) => str(obj(m).label)).filter(Boolean) : undefined,
    resume: str(resume.status)
      ? { status: str(resume.status), reason: str(resume.reason), message: str(resume.message) }
      : undefined,
  };
}

export type PageMessage = { error: 'origin' | 'script' } | { report: PageReport };

/** null for anything that is not the answer to the script tagged `tag`. */
export function readMessage(data: string, tag: string): PageMessage | null {
  try {
    const message = obj(JSON.parse(data));
    if (message.nr !== tag) return null;
    if (message.error) return { error: message.error === 'origin' ? 'origin' : 'script' };
    return { report: readReport(JSON.parse(str(message.result))) };
  } catch {
    return null;
  }
}

/** Words for a page state in which nothing was filled. */
export const PAGE_STATE_TEXT: Record<string, string> = {
  login: 'Sign in on this page, then tap Autofill again.',
  verification: 'Complete the human check on this page, then tap Autofill again.',
  receipt: 'This page says the application was already received.',
  other_job: 'This page is for a different job. Nothing was filled.',
  foreign: 'This page is not this job. Nothing was filled.',
  rate_limited: 'The site asked to slow down. Try again later.',
  denied: 'The site refused this request.',
  upload: 'This page asks for your resume first.',
  listing: 'This is the job listing. Tap Apply on the page, then Autofill again.',
  embedded: 'The form is shown inside the page. Open it from the page, then Autofill again.',
  none: 'No form was found on this page yet.',
};

export const RESUME_DONE = new Set(['attached', 'uploaded', 'already_attached']);
