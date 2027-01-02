// Last-known answers on disk (SPEC.md Sec 5.2, 5.5). Only the 12 KeptAnswer kinds can be written.
// expo-file-system has no noBackupFilesDir, so this lives in the app-private document directory;
// app.json sets android.allowBackup=false, which keeps it off backups.
import * as FileSystem from 'expo-file-system';

import { digestOf, utf8Length } from './digest';

export const KEPT_ANSWERS = [
  'tools',
  'jobs',
  'job',
  'review',
  'questions',
  'decisions',
  'today',
  'todayNumbers',
  'tracker',
  'funnel',
  'contacts',
  'replies',
] as const;

export type KeptAnswer = (typeof KEPT_ANSWERS)[number];

const ONLY_TODAY: ReadonlyArray<KeptAnswer> = ['today', 'todayNumbers'];
const MAX_FILE = 512 * 1024;
const MAX_TOTAL = 4 * 1024 * 1024;
const MAX_FILES = 60;
const MAX_AGE_MS = 14 * 24 * 60 * 60_000;
const MAX_SKEW_MS = 5 * 60_000;
const DEDUP_MS = 60_000;

/** Files that share the server folder but are not cached answers. Quotas and expiry skip them. */
export type PrivateFile = 'taps.json' | 'queue.json';

type Json = unknown;
type Obj = Record<string, unknown>;

const isObj = (value: unknown): value is Obj => typeof value === 'object' && value !== null && !Array.isArray(value);

let serverDigest: string | null = null;
let generation = 0;
let chain: Promise<unknown> = Promise.resolve();
const recentWrites = new Map<string, { digest: string; at: number }>();

/** Runs file operations one at a time so a wipe cannot interleave with a write. */
function locked<T>(work: () => Promise<T>): Promise<T> {
  const next = chain.then(work, work);
  chain = next.catch(() => {});
  return next;
}

function rootDir(): string | null {
  return FileSystem.documentDirectory ? `${FileSystem.documentDirectory}nextrole_last_known/` : null;
}

function serverDir(): string | null {
  const root = rootDir();
  return root && serverDigest ? `${root}${serverDigest}/` : null;
}

const remove = (uri: string) => FileSystem.deleteAsync(uri, { idempotent: true }).catch(() => {});

async function atomicWrite(dir: string, name: string, text: string, startedIn: number): Promise<boolean> {
  await FileSystem.makeDirectoryAsync(dir, { intermediates: true }).catch(() => {});
  const tmp = `${dir}${name}.tmp`;
  await FileSystem.writeAsStringAsync(tmp, text);
  if (startedIn !== generation) {
    await remove(tmp);
    return false;
  }
  await FileSystem.moveAsync({ from: tmp, to: `${dir}${name}` });
  return true;
}

function fileName(kind: KeptAnswer, variant: string): string {
  return `${kind}-${digestOf(variant)}.json`;
}

function assertKept(kind: string): asserts kind is KeptAnswer {
  if (!(KEPT_ANSWERS as ReadonlyArray<string>).includes(kind)) {
    throw new Error(`Refusing to persist "${kind}": it is not on the KeptAnswer allowlist.`);
  }
}

// ---- Sanitizers (`_clean`) ----

const ACTIVE = new Set(['queued', 'running']);

function cleanJob(value: Json): Json {
  if (!isObj(value)) return value;
  const job: Obj = { ...value };
  delete job.active_run_id;
  delete job.waiting_for;
  const display = isObj(job.application_display) ? job.application_display : isObj(job.display) ? job.display : null;
  if (ACTIVE.has(String(job.status)) || (display && ACTIVE.has(String(display.state)))) {
    const was = { state: 'was_running', label: 'Was in progress', action: 'view' };
    job.status = 'was_running';
    job.display = was;
    job.application_display = was;
  }
  if (isObj(job.job)) job.job = cleanJob(job.job);
  return job;
}

function cleanList(value: Json, keys: string[], clean: (item: Json) => Json, keep?: (item: Json) => boolean): Json {
  const run = (list: Json[]) => (keep ? list.filter(keep) : list).map(clean);
  if (Array.isArray(value)) return run(value);
  if (!isObj(value)) return value;
  const next: Obj = { ...value };
  for (const key of keys) {
    const list = next[key];
    if (Array.isArray(list)) next[key] = run(list);
  }
  return next;
}

function sanitize(kind: KeptAnswer, data: Json): Json {
  switch (kind) {
    case 'jobs':
      return cleanList(data, ['jobs', 'items'], cleanJob);
    case 'job':
      return cleanJob(data);
    case 'review':
      return cleanList(data, ['items'], cleanJob);
    case 'questions':
      // Live waiting-form questions (live == true or id <= 0) are ephemeral and never written.
      return cleanList(
        data,
        ['questions'],
        (q) => q,
        (q) => isObj(q) && q.live !== true && typeof q.id === 'number' && q.id > 0
      );
    case 'todayNumbers': {
      const source = isObj(data) ? data : {};
      const picked: Obj = {};
      for (const key of ['applications', 'emails', 'limit', 'no_limit']) {
        if (key in source) picked[key] = source[key];
      }
      return picked;
    }
    default:
      return data;
  }
}

/** `status|minScore|offset|needsReview|excludeFailed|activeOnly|runId|sort` */
export function jobsVariant(query: {
  status?: string;
  minScore?: number;
  offset?: number;
  needsReview?: boolean;
  excludeFailed?: boolean;
  activeOnly?: boolean;
  runId?: string;
  sort?: string;
}): string {
  return [
    query.status ?? '',
    query.minScore ?? '',
    query.offset ?? 0,
    query.needsReview ?? false,
    query.excludeFailed ?? false,
    query.activeOnly ?? false,
    query.runId ?? '',
    query.sort ?? 'newest',
  ].join('|');
}

// ---- Public API ----

async function listAnswers(dir: string): Promise<Array<{ uri: string; size: number; modified: number }>> {
  const names = await FileSystem.readDirectoryAsync(dir).catch(() => [] as string[]);
  const out: Array<{ uri: string; size: number; modified: number }> = [];
  for (const name of names) {
    if (name === 'taps.json' || name === 'queue.json') continue;
    const uri = `${dir}${name}`;
    const info = await FileSystem.getInfoAsync(uri);
    if (info.exists) out.push({ uri, size: info.size ?? 0, modified: (info.modificationTime ?? 0) * 1000 });
  }
  return out;
}

/** Drops expired and leftover files, then evicts the oldest until the folder is inside its quotas. */
async function trim(dir: string): Promise<void> {
  const files = (await listAnswers(dir)).sort((a, b) => b.modified - a.modified);
  let total = 0;
  let kept = 0;
  for (const file of files) {
    const expired = file.uri.endsWith('.tmp') || Date.now() - file.modified > MAX_AGE_MS;
    if (expired || kept >= MAX_FILES || total + file.size > MAX_TOTAL) {
      await remove(file.uri);
    } else {
      kept += 1;
      total += file.size;
    }
  }
}

export const cacheStore = {
  get generation(): number {
    return generation;
  },

  /** Opens the folder for one server and deletes every other server's folder. */
  open(baseUrl: string): Promise<void> {
    serverDigest = digestOf(baseUrl);
    const digest = serverDigest;
    recentWrites.clear();
    return locked(async () => {
      const root = rootDir();
      if (!root) return;
      const names = await FileSystem.readDirectoryAsync(root).catch(() => [] as string[]);
      for (const name of names) if (name !== digest) await remove(`${root}${name}`);
      await trim(`${root}${digest}/`);
    });
  },

  async write(kind: KeptAnswer, variant: string, data: Json, startedIn: number = generation): Promise<boolean> {
    assertKept(kind);
    if (kind === 'jobs') {
      const parts = variant.split('|');
      if (parts[2] !== '0' || parts[6] !== '') return false; // first page, no run filter
    }
    return locked(async () => {
      const dir = serverDir();
      if (!dir || startedIn !== generation) return false;
      const name = fileName(kind, variant);
      const cleaned = JSON.stringify(sanitize(kind, data));
      if (cleaned === undefined) return false;
      const digest = digestOf(cleaned);
      const previous = recentWrites.get(`${dir}${name}`);
      if (previous && previous.digest === digest && Date.now() - previous.at < DEDUP_MS) return true;
      const envelope = `{"format":1,"kind":${JSON.stringify(kind)},"variant":${JSON.stringify(variant)},"server":${JSON.stringify(
        serverDigest
      )},"at":${Date.now()},"data":${cleaned}}`;
      if (utf8Length(envelope) > MAX_FILE) {
        await remove(`${dir}${name}`); // never leave a stale copy behind
        return false;
      }
      if (!(await atomicWrite(dir, name, envelope, startedIn))) return false;
      recentWrites.set(`${dir}${name}`, { digest, at: Date.now() });
      await trim(dir);
      return true;
    });
  },

  async read(kind: KeptAnswer, variant: string): Promise<{ data: Json; at: number } | null> {
    assertKept(kind);
    return locked(async () => {
      const dir = serverDir();
      if (!dir) return null;
      const uri = `${dir}${fileName(kind, variant)}`;
      try {
        const info = await FileSystem.getInfoAsync(uri);
        if (!info.exists) return null;
        if ((info.size ?? 0) > MAX_FILE * 2) {
          await remove(uri);
          return null;
        }
        const envelope = JSON.parse(await FileSystem.readAsStringAsync(uri)) as Obj;
        const at = Number(envelope.at);
        const age = Date.now() - at;
        const wrongDay = ONLY_TODAY.includes(kind) && new Date(at).toDateString() !== new Date().toDateString();
        if (
          envelope.format !== 1 ||
          envelope.kind !== kind ||
          envelope.server !== serverDigest ||
          !Number.isFinite(at) ||
          age > MAX_AGE_MS ||
          age < -MAX_SKEW_MS ||
          wrongDay
        ) {
          await remove(uri);
          return null;
        }
        return { data: envelope.data, at };
      } catch {
        await remove(uri);
        return null;
      }
    });
  },

  async readPrivate(name: PrivateFile): Promise<string | null> {
    return locked(async () => {
      const dir = serverDir();
      if (!dir) return null;
      return FileSystem.readAsStringAsync(`${dir}${name}`).catch(() => null);
    });
  },

  async writePrivate(name: PrivateFile, text: string, startedIn: number = generation): Promise<void> {
    await locked(async () => {
      const dir = serverDir();
      if (dir && startedIn === generation) await atomicWrite(dir, name, text, startedIn);
    });
  },

  /** Bumps the generation first so late writes are dropped, then deletes everything. */
  wipe(): Promise<void> {
    generation += 1;
    serverDigest = null;
    recentWrites.clear();
    return locked(async () => {
      const root = rootDir();
      if (root) await FileSystem.deleteAsync(root, { idempotent: true });
    });
  },
};
