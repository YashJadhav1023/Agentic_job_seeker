// Last-known answers on disk (SPEC.md Sec 5.2, 5.5). Only the 12 KeptAnswer kinds can be written.
// expo-file-system has no noBackupFilesDir, so this lives in the app-private document directory;
// app.json sets android.allowBackup=false, which keeps it off backups.
import * as FileSystem from 'expo-file-system';

import { digestOf, exceedsUtf8Bytes, fastHash } from './digest';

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
const COALESCE_MS = 120;
const TRIM_IDLE_MS = 1_500;

/** Files that share the server folder but are not cached answers. Quotas and expiry skip them. */
export type PrivateFile = 'taps.json' | 'queue.json';

type Json = unknown;
type Obj = Record<string, unknown>;

const isObj = (value: unknown): value is Obj => typeof value === 'object' && value !== null && !Array.isArray(value);

let serverDigest: string | null = null;
let generation = 0;
let chain: Promise<unknown> = Promise.resolve();
const MAX_MEMORY_ENTRIES = 60;
const recentWrites = new Map<string, { hash: string; at: number }>();
const memoryCache = new Map<string, { data: Json; at: number; kind: KeptAnswer }>();

function setBounded<T>(map: Map<string, T>, key: string, value: T, limit = MAX_MEMORY_ENTRIES): void {
  if (map.has(key)) map.delete(key);
  map.set(key, value);
  while (map.size > limit) {
    const oldest = map.keys().next().value;
    if (oldest === undefined) break;
    map.delete(oldest);
  }
}

interface PendingWrite {
  kind: KeptAnswer;
  variant: string;
  data: Json;
  startedIn: number;
  resolvers: Array<(ok: boolean) => void>;
}

const pendingWrites = new Map<string, PendingWrite>();
let flushTimer: ReturnType<typeof setTimeout> | null = null;
let trimTimer: ReturnType<typeof setTimeout> | null = null;
let trimDir: string | null = null;

function cancelTimers(): void {
  if (flushTimer) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  if (trimTimer) {
    clearTimeout(trimTimer);
    trimTimer = null;
  }
  trimDir = null;
  for (const entry of pendingWrites.values()) {
    for (const resolve of entry.resolvers) resolve(false);
  }
  pendingWrites.clear();
}

function isExpiredEntry(kind: KeptAnswer, at: number): boolean {
  const age = Date.now() - at;
  const wrongDay = ONLY_TODAY.includes(kind) && new Date(at).toDateString() !== new Date().toDateString();
  return !Number.isFinite(at) || age > MAX_AGE_MS || age < -MAX_SKEW_MS || wrongDay;
}

function scheduleTrim(dir: string): void {
  trimDir = dir;
  if (trimTimer) clearTimeout(trimTimer);
  const startedIn = generation;
  trimTimer = setTimeout(() => {
    trimTimer = null;
    const target = trimDir;
    trimDir = null;
    if (!target || startedIn !== generation) return;
    void locked(async () => {
      if (startedIn === generation) await trim(target);
    }).catch(() => {});
  }, TRIM_IDLE_MS);
}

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
    cancelTimers();
    serverDigest = digestOf(baseUrl);
    const digest = serverDigest;
    recentWrites.clear();
    memoryCache.clear();
    return locked(async () => {
      const root = rootDir();
      if (!root) return;
      const names = await FileSystem.readDirectoryAsync(root).catch(() => [] as string[]);
      for (const name of names) if (name !== digest) await remove(`${root}${name}`);
      await trim(`${root}${digest}/`);
    });
  },

  write(kind: KeptAnswer, variant: string, data: Json, startedIn: number = generation): Promise<boolean> {
    assertKept(kind);
    if (kind === 'jobs') {
      const parts = variant.split('|');
      if (parts[2] !== '0' || parts[6] !== '') return Promise.resolve(false); // first page, no run filter
    }
    const dir = serverDir();
    if (!dir || startedIn !== generation) return Promise.resolve(false);
    const name = fileName(kind, variant);
    const uri = `${dir}${name}`;
    const existing = pendingWrites.get(uri);
    return new Promise<boolean>((resolve) => {
      if (existing) {
        existing.data = data;
        existing.startedIn = startedIn;
        existing.resolvers.push(resolve);
      } else {
        pendingWrites.set(uri, { kind, variant, data, startedIn, resolvers: [resolve] });
      }
      if (!flushTimer) {
        flushTimer = setTimeout(() => {
          flushTimer = null;
          const batch = [...pendingWrites.entries()];
          pendingWrites.clear();
          void locked(async () => {
            let wroteAny = false;
            let lastDir: string | null = null;
            for (const [entryUri, entry] of batch) {
              let ok = false;
              try {
                const activeDir = serverDir();
                if (!activeDir || entry.startedIn !== generation) {
                  ok = false;
                } else {
                  const entryName = fileName(entry.kind, entry.variant);
                  const sanitized = sanitize(entry.kind, entry.data);
                  const cleaned = JSON.stringify(sanitized);
                  if (cleaned === undefined) {
                    ok = false;
                  } else if (cleaned.length > MAX_FILE) {
                    // Rough length check BEFORE hashing or building the envelope.
                    recentWrites.delete(entryUri);
                    memoryCache.delete(entryUri);
                    await remove(entryUri);
                    ok = false;
                  } else {
                    const hash = fastHash(cleaned);
                    const now = Date.now();
                    const previous = recentWrites.get(entryUri);
                    if (previous && previous.hash === hash && now - previous.at < DEDUP_MS) {
                      setBounded(memoryCache, entryUri, { data: sanitized, at: now, kind: entry.kind });
                      ok = true;
                    } else {
                      const envelope = `{"format":1,"kind":${JSON.stringify(entry.kind)},"variant":${JSON.stringify(
                        entry.variant
                      )},"server":${JSON.stringify(serverDigest)},"at":${now},"data":${cleaned}}`;
                      if (exceedsUtf8Bytes(envelope, MAX_FILE)) {
                        recentWrites.delete(entryUri);
                        memoryCache.delete(entryUri);
                        await remove(entryUri); // never leave a stale copy behind
                        ok = false;
                      } else if (await atomicWrite(activeDir, entryName, envelope, entry.startedIn)) {
                        setBounded(recentWrites, entryUri, { hash, at: now });
                        setBounded(memoryCache, entryUri, { data: sanitized, at: now, kind: entry.kind });
                        wroteAny = true;
                        lastDir = activeDir;
                        ok = true;
                      }
                    }
                  }
                }
              } catch {
                ok = false;
              }
              for (const done of entry.resolvers) done(ok);
            }
            if (wroteAny && lastDir) scheduleTrim(lastDir);
          }).catch(() => {
            for (const [, entry] of batch) {
              for (const done of entry.resolvers) done(false);
            }
          });
        }, COALESCE_MS);
      }
    });
  },

  async read(kind: KeptAnswer, variant: string): Promise<{ data: Json; at: number } | null> {
    assertKept(kind);
    const dirNow = serverDir();
    if (!dirNow) return null;
    const uriNow = `${dirNow}${fileName(kind, variant)}`;
    const cached = memoryCache.get(uriNow);
    if (cached && cached.kind === kind) {
      if (!isExpiredEntry(kind, cached.at)) return { data: cached.data, at: cached.at };
      memoryCache.delete(uriNow);
    }
    return locked(async () => {
      const dir = serverDir();
      if (!dir) return null;
      const uri = `${dir}${fileName(kind, variant)}`;
      const mem = memoryCache.get(uri);
      if (mem && mem.kind === kind && !isExpiredEntry(kind, mem.at)) return { data: mem.data, at: mem.at };
      try {
        const info = await FileSystem.getInfoAsync(uri);
        if (!info.exists) return null;
        if ((info.size ?? 0) > MAX_FILE * 2) {
          memoryCache.delete(uri);
          await remove(uri);
          return null;
        }
        const envelope = JSON.parse(await FileSystem.readAsStringAsync(uri)) as Obj;
        const at = Number(envelope.at);
        if (
          envelope.format !== 1 ||
          envelope.kind !== kind ||
          envelope.server !== serverDigest ||
          isExpiredEntry(kind, at)
        ) {
          memoryCache.delete(uri);
          await remove(uri);
          return null;
        }
        setBounded(memoryCache, uri, { data: envelope.data, at, kind });
        return { data: envelope.data, at };
      } catch {
        memoryCache.delete(uri);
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
    cancelTimers();
    recentWrites.clear();
    memoryCache.clear();
    return locked(async () => {
      const root = rootDir();
      if (root) await FileSystem.deleteAsync(root, { idempotent: true });
    });
  },
};
