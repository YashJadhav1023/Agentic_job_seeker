// TapMemory (SPEC.md Sec 3.4, 5.3): keeps the Idempotency-Key of an unconfirmed tap for 10 minutes so a retry
// replays on the server. Stores {digest: [key, epochMs]} only, never request payloads.
import { generateIdempotencyKey } from '@/utils/idempotency';

import { cacheStore } from './cacheStore';
import { digestOf } from './digest';

const TTL_MS = 10 * 60_000;

/** Paths whose digests stay in memory only: they carry passwords, codes, tokens, answers or message text. */
const PRIVATE_PATH =
  /\/(secrets|accounts|browser|notifications|profile|attention)(\/|$)|\/attention_resolve|\/form_answer|\/whatsapp[_/]|\/form-questions\/answer|\/emails\/replies\/[^/]+\/send/;

export function isPrivatePath(path: string): boolean {
  return PRIVATE_PATH.test(path.split('?')[0]);
}

type Tap = [string, number];

let memory = new Map<string, Tap>();
let disk: Map<string, Tap> | null = null;
let loadedIn = -1;

async function diskTaps(): Promise<Map<string, Tap>> {
  if (disk && loadedIn === cacheStore.generation) return disk;
  const generation = cacheStore.generation;
  let parsed: Record<string, Tap> = {};
  try {
    parsed = JSON.parse((await cacheStore.readPrivate('taps.json')) ?? '{}') as Record<string, Tap>;
  } catch {
    parsed = {};
  }
  // Another caller may have loaded while we were reading; keep its map.
  if (disk && loadedIn === generation) return disk;
  disk = new Map(Object.entries(parsed));
  loadedIn = generation;
  return disk;
}

function prune(taps: Map<string, Tap>): void {
  const now = Date.now();
  for (const [digest, [, at]] of taps) {
    if (now - at > TTL_MS || at - now > TTL_MS) taps.delete(digest);
  }
}

async function persist(taps: Map<string, Tap>): Promise<void> {
  await cacheStore.writePrivate('taps.json', JSON.stringify(Object.fromEntries(taps))).catch(() => {});
}

export const idempotencyStore = {
  digest(method: string, path: string, body: string): string {
    return digestOf(`${method} ${path} ${body}`);
  },

  /** Returns the key of an unconfirmed identical tap, or a fresh one. */
  async keyFor(method: string, path: string, body: string, preferred?: string): Promise<string> {
    const digest = this.digest(method, path, body);
    const isPrivate = isPrivatePath(path);
    const taps = isPrivate ? memory : await diskTaps();
    prune(taps);
    const existing = taps.get(digest);
    if (existing) return existing[0];
    const key = preferred ?? generateIdempotencyKey();
    taps.set(digest, [key, Date.now()]);
    if (!isPrivate) await persist(taps);
    return key;
  },

  /** Call after a clear answer (status < 500 and not maybeDone) so the next tap gets a new key. */
  async settle(method: string, path: string, body: string): Promise<void> {
    const digest = this.digest(method, path, body);
    const isPrivate = isPrivatePath(path);
    const taps = isPrivate ? memory : await diskTaps();
    if (taps.delete(digest) && !isPrivate) await persist(taps);
  },

  clear(): void {
    memory = new Map();
    disk = null;
    loadedIn = -1;
  },
};
