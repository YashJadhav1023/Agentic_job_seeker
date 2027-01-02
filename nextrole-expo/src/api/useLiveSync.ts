// Stale-while-revalidate loader, tiered hydration, foreground run poller and reversible-queue flusher (SPEC.md Sec 5.4, 7.2).
import { useCallback, useEffect, useRef } from 'react';
import { AppState, InteractionManager } from 'react-native';

import { cacheStore, jobsVariant, type KeptAnswer } from '@/storage/cacheStore';
import { fastHash } from '@/storage/digest';
import { offlineQueue, type QueuedItem, type SendOutcome } from '@/storage/offlineQueue';

import { ApiError } from './client';
import type { Endpoints, JsonObject } from './endpoints';

/** One loaded answer. `current` is true only for data the server returned in this session. */
export interface Known<T> {
  value?: T;
  at?: number;
  refreshing: boolean;
  failed?: ApiError;
  current: boolean;
  /** Monotonic; an older response never overwrites a newer one. */
  order: number;
}

let sequence = 0;
const latest = new Map<string, number>();

interface SeenEntry {
  hash: string;
  value: unknown;
  generation: number;
  current: boolean;
}
const lastSeen = new Map<string, SeenEntry>();

function payloadHash(value: unknown): string | null {
  try {
    const json = JSON.stringify(value);
    return json === undefined ? null : fastHash(json);
  } catch {
    return null;
  }
}

/** Checks if a server response matches the last emitted payload for `slot`; reuses the reference if unchanged. */
function reuseIfUnchanged<T>(
  slot: string,
  value: T,
  generation: number
): { value: T; unchanged: boolean } {
  const hash = payloadHash(value);
  if (!hash) return { value, unchanged: false };
  const prev = lastSeen.get(slot);
  if (prev && prev.generation === generation && prev.current && prev.hash === hash) {
    return { value: prev.value as T, unchanged: true };
  }
  lastSeen.set(slot, { hash, value, generation, current: true });
  return { value, unchanged: false };
}

/** Clears payload memoization when switching servers or disconnecting. */
export function resetLiveSyncCache(): void {
  lastSeen.clear();
  latest.clear();
}

/** Emits the saved answer first (marked not current), then the server's. */
export async function loadKnown<T>(
  kind: KeptAnswer,
  variant: string,
  fetcher: () => Promise<T>,
  emit: (known: Known<T>) => void
): Promise<void> {
  sequence += 1;
  const order = sequence;
  const generation = cacheStore.generation;
  const slot = `${kind}|${variant}`;
  latest.set(slot, order);
  const superseded = () => latest.get(slot) !== order || generation !== cacheStore.generation;

  const prev = lastSeen.get(slot);
  const hasCurrent = prev && prev.generation === generation && prev.current;
  const saved = hasCurrent ? null : await cacheStore.read(kind, variant).catch(() => null);
  if (superseded()) return;
  const stale = saved ? { value: saved.data as T, at: saved.at } : {};
  if (saved) emit({ ...stale, refreshing: true, current: false, order });

  try {
    const raw = await fetcher();
    if (superseded()) return;
    const { value, unchanged } = reuseIfUnchanged(slot, raw, generation);
    if (!unchanged) {
      emit({ value, at: Date.now(), refreshing: false, current: true, order });
      void cacheStore.write(kind, variant, value, generation).catch(() => false);
    }
  } catch (caught) {
    if (superseded()) return;
    const failed = caught instanceof ApiError ? caught : new ApiError('server', 'Could not load this data.');
    // After a 401 or lockout, saved data must not be presented at all.
    emit({ ...(failed.authRefused ? {} : stale), refreshing: false, failed, current: false, order });
  }
}

/** Reads that are applied to the screen but never written to disk: profile, accounts, secrets and the like. */
export type DirectKind =
  | 'profile'
  | 'guided'
  | 'additions'
  | 'layouts'
  | 'conversion'
  | 'answerSources'
  | 'resume'
  | 'documents'
  | 'accounts'
  | 'siteAccounts'
  | 'secrets'
  | 'naukriAlerts'
  | 'notifications'
  | 'whatsapp'
  | 'whatsappContacts'
  | 'alarms'
  | 'answerVault';

export interface HydratedAnswer {
  kind: KeptAnswer | DirectKind;
  known: Known<unknown>;
}

/** Like loadKnown without the disk copy. A null answer (older server without the route) is ignored. */
async function loadDirect(
  kind: DirectKind,
  fetcher: () => Promise<unknown>,
  onAnswer: (answer: HydratedAnswer) => void,
  force = false
): Promise<void> {
  sequence += 1;
  const order = sequence;
  const generation = cacheStore.generation;
  const slot = `direct|${kind}`;
  latest.set(slot, order);
  const superseded = () => latest.get(slot) !== order || generation !== cacheStore.generation;
  try {
    const raw = await fetcher();
    if (superseded() || raw === null) return;
    const { value, unchanged } = force
      ? { value: raw, unchanged: false }
      : reuseIfUnchanged(slot, raw, generation);
    if (force) {
      const hash = payloadHash(raw);
      if (hash) lastSeen.set(slot, { hash, value: raw, generation, current: true });
    }
    if (!unchanged) {
      onAnswer({ kind, known: { value, at: Date.now(), refreshing: false, current: true, order } });
    }
  } catch (caught) {
    if (superseded()) return;
    const failed = caught instanceof ApiError ? caught : new ApiError('server', 'Could not load this data.');
    onAnswer({ kind, known: { refreshing: false, failed, current: false, order } });
  }
}

/** Refreshes only the Master Prompt learned additions (used when opening the Master Prompt screen). */
export async function hydrateAdditions(
  api: Endpoints,
  deliver: (answer: HydratedAnswer) => void
): Promise<void> {
  await loadDirect('additions', () => api.promptAdditions(), deliver, true);
}

function waitAfterInteractions(ms: number): Promise<void> {
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      resolve();
    };
    const timer = setTimeout(finish, ms);
    InteractionManager.runAfterInteractions(() => {
      clearTimeout(timer);
      setTimeout(finish, Math.min(ms, 80));
    });
  });
}

/**
 * Tiered hydration: critical Home/Queue/Jobs/Review data loads first so the screen renders promptly;
 * secondary slices stagger in small batches afterward instead of firing 28 parallel requests at startup.
 */
export async function hydrate(
  api: Endpoints,
  deliver: (answer: HydratedAnswer) => void,
  onBatchComplete?: (batch: HydratedAnswer[]) => void,
  isCancelled?: () => boolean
): Promise<void> {
  const generation = cacheStore.generation;
  // After a 401 or lockout nothing else from this pass reaches the screen, saved copies included.
  let halted = false;
  const cancelled = () => halted || generation !== cacheStore.generation || Boolean(isCancelled?.());

  const runBatch = async (tasks: Array<(emit: (a: HydratedAnswer) => void) => Promise<void>>) => {
    if (cancelled()) return;
    const buffer: HydratedAnswer[] = [];
    const emit = (answer: HydratedAnswer) => {
      if (cancelled()) return;
      if (answer.known.failed?.authRefused) halted = true;
      if (onBatchComplete) buffer.push(answer);
      else deliver(answer);
    };
    await Promise.all(tasks.map((task) => task(emit)));
    if (onBatchComplete && buffer.length > 0 && !halted && generation === cacheStore.generation && !isCancelled?.()) {
      onBatchComplete(buffer);
    }
  };

  const load = (kind: KeptAnswer, variant: string, fetcher: () => Promise<unknown>) => (emit: (a: HydratedAnswer) => void) =>
    loadKnown(kind, variant, fetcher, (known) => emit({ kind, known }));
  const direct = (kind: DirectKind, fetcher: () => Promise<unknown>) => (emit: (a: HydratedAnswer) => void) =>
    loadDirect(kind, fetcher, emit);

  // Tier 1: Critical Home / Queue / Today / Hub Status / Review / First Jobs / Decisions / Questions / Replies
  await runBatch([
    load('today', '', () => api.today()),
    load('todayNumbers', '', () => api.callTool('hub_status')),
    load('review', '', () => api.review()),
    load('jobs', jobsVariant({}), () => api.listJobs({ limit: JOBS_PAGE })),
    load('decisions', '', () => api.callTool('waiting_decisions')),
    load('questions', '', () => api.formQuestions()),
    load('replies', 'null', () => api.replies()),
  ]);

  if (cancelled()) return;
  await waitAfterInteractions(160);

  // Tier 2a: Profile, additions, resume & alert settings
  await runBatch([
    direct('profile', () => api.profile()),
    direct('additions', () => api.promptAdditions()),
    direct('resume', () => api.resume()),
    direct('naukriAlerts', () => api.naukriAlerts()),
    direct('notifications', () => api.notificationStatus()),
  ]);

  if (cancelled()) return;
  await waitAfterInteractions(140);

  // Tier 2b: Tools, alarms & analytics reports
  await runBatch([
    load('tools', '', () => api.listTools()),
    direct('alarms', () => api.callTool('alarm_list')),
    load('tracker', '', () => api.callTool('tracker_report')),
    load('funnel', '', () => api.funnel()),
    direct('conversion', () => api.conversion()),
  ]);

  if (cancelled()) return;
  await waitAfterInteractions(140);

  // Tier 2c: Contacts, accounts, secrets & documents
  await runBatch([
    load('contacts', '', () => api.callTool('list_hr_contacts')),
    direct('accounts', () => api.accounts()),
    direct('siteAccounts', () => api.siteAccounts()),
    direct('secrets', () => api.secrets()),
    direct('documents', () => api.documents()),
  ]);

  if (cancelled()) return;
  await waitAfterInteractions(140);

  // Tier 2d: Guided questions, layouts, answer sources, WhatsApp & answered vault
  await runBatch([
    direct('guided', () => api.guidedQuestions()),
    direct('layouts', () => api.formLayouts()),
    direct('answerSources', () => api.answerSources()),
    direct('whatsapp', () => api.callTool('whatsapp_status')),
    direct('whatsappContacts', () => api.callTool('whatsapp_contacts')),
    // Answered questions for the Memory Vault stay in memory only.
    direct('answerVault', () => api.formQuestions(true)),
  ]);
}

/** Turns one queued reversible action into its request. */
export async function sendQueued(api: Endpoints, item: QueuedItem): Promise<SendOutcome> {
  const refused = (message: string): SendOutcome => ({ result: 'refused', message });
  try {
    switch (item.name) {
      case 'skipJob': {
        const reply = await api.reviewAction({ action: 'skip', job_ids: [item.jobId] });
        if (!reply?.done?.includes(item.jobId)) {
          return refused(reply?.skipped?.[0]?.reason ?? 'The server did not skip this job.');
        }
        break;
      }
      case 'skipAttention':
        await api.callTool('attention_resolve', { id: item.attentionId, status: 'skipped' });
        break;
      case 'ignoreReply': {
        const reply = (await api.ignoreReply(item.replyId)) as JsonObject | null;
        if (reply?.ok === false) return refused('The server did not ignore this reply.');
        break;
      }
      case 'deleteQuestion': {
        const reply = await api.deleteFormQuestion(item.questionId);
        if (reply?.deleted !== true) return refused('The server did not delete this question.');
        break;
      }
      case 'naukriAlerts':
        await api.setNaukriAlerts(item.enabled);
        break;
      case 'standingRule':
        await api.setAnswerRule(item.key, item.value);
        break;
    }
    return { result: 'sent' };
  } catch (error) {
    if (!(error instanceof ApiError)) return { result: 'retry' };
    const status = error.status ?? 0;
    // 401/429 wait for the owner or the lockout; transport and 5xx problems try again later.
    const refusal = !error.maybeDone && status < 500 && status !== 0 && status !== 401 && status !== 429;
    return refusal ? refused(error.message) : { result: 'retry' };
  }
}

export interface RunsSnapshot {
  runs: JsonObject[];
  queue: { running: JsonObject[]; queued: JsonObject[]; max_parallel: number };
  attention: unknown;
  /** False when idle polling intentionally reused the last attention list without re-fetching it. */
  attentionUpdated?: boolean;
}

export const JOBS_PAGE = 100;

const HUB_STATUS_MS = 30_000;
const ACTIVE_POLL_MS = 5_000;
const IDLE_POLL_MS = 45_000;
const ATTENTION_IDLE_MS = 60_000;
const MAX_POLL_MS = 120_000;

export interface LiveSyncOptions {
  /** null in Demo mode: no network traffic at all. */
  api: Endpoints | null;
  onAnswer: (answer: HydratedAnswer) => void;
  /** Optional batched delivery: flushes a tier in one store update and updates `lastSyncedAt` once. */
  onAnswerBatch?: (answers: HydratedAnswer[]) => void;
  /** Called on every successful `hub_status` poll even when payload is unchanged so freshness TTL keeps advancing. */
  onHubStatusHeartbeat?: (at: number) => void;
  onRuns: (snapshot: RunsSnapshot) => void;
  onMissedPoll: (error: ApiError) => void;
  onRefused: (item: QueuedItem, message: string) => void;
}

export function useLiveSync(options: LiveSyncOptions): {
  flush: () => Promise<void>;
  syncNow: () => Promise<void>;
  resetPollCache: () => void;
} {
  const ref = useRef(options);
  ref.current = options;
  const { api } = options;

  const flush = useCallback(async () => {
    const current = ref.current.api;
    if (!current) return;
    await offlineQueue.flush(
      (item) => sendQueued(current, item),
      (item, message) => ref.current.onRefused(item, message)
    );
  }, []);

  const hubAskedAt = useRef(0);
  const attentionAskedAt = useRef(0);
  const lastPollRef = useRef<{
    api: Endpoints | null;
    queueHash: string;
    runsHash: string;
    attentionHash: string;
    queue?: { running: JsonObject[]; queued: JsonObject[]; max_parallel: number };
    runs?: JsonObject[];
    attention?: unknown;
  }>({ api: null, queueHash: '', runsHash: '', attentionHash: '' });
  const inFlightSyncRef = useRef<{ api: Endpoints; promise: Promise<void> } | null>(null);
  const missedLastPollRef = useRef(false);

  useEffect(() => {
    resetLiveSyncCache();
    hubAskedAt.current = 0;
    attentionAskedAt.current = 0;
    lastPollRef.current = { api, queueHash: '', runsHash: '', attentionHash: '' };
    inFlightSyncRef.current = null;
    missedLastPollRef.current = false;
  }, [api]);

  const pollHub = useCallback(async (current: Endpoints) => {
    if (Date.now() - hubAskedAt.current < HUB_STATUS_MS) return;
    hubAskedAt.current = Date.now();
    try {
      const raw = await current.callTool('hub_status');
      if (ref.current.api !== current) return;
      const now = Date.now();
      const { value, unchanged } = reuseIfUnchanged('todayNumbers|', raw, cacheStore.generation);
      if (unchanged) {
        ref.current.onHubStatusHeartbeat?.(now);
        return;
      }
      sequence += 1;
      ref.current.onAnswer({
        kind: 'todayNumbers',
        known: { value, at: now, refreshing: false, current: true, order: sequence },
      });
    } catch {
      // The indicators expire on their own when hub_status stops answering.
      hubAskedAt.current = 0;
    }
  }, []);

  /** Resolves true when the server answered, 'refused' when it rejects this phone. */
  const poll = useCallback(
    async (forceAttention = false): Promise<boolean | 'active' | 'refused'> => {
      const current = ref.current.api;
      if (!current) return false;
      try {
        const [queueRaw, runsRaw] = await Promise.all([current.queue(), current.runs()]);
        if (ref.current.api !== current) return false;

        const isActive = Boolean(queueRaw?.running?.length || queueRaw?.queued?.length);
        const needAttention =
          forceAttention ||
          isActive ||
          lastPollRef.current.attention === undefined ||
          Date.now() - attentionAskedAt.current >= ATTENTION_IDLE_MS;

        let attentionRaw: unknown = lastPollRef.current.attention;
        let attentionUpdated = false;
        if (needAttention) {
          attentionAskedAt.current = Date.now();
          attentionRaw = await current.callTool('attention_list');
          if (ref.current.api !== current) return false;
          attentionUpdated = true;
        }

        const prev = lastPollRef.current.api === current ? lastPollRef.current : null;
        const queueHash = payloadHash(queueRaw) ?? '';
        const runsList = runsRaw?.runs ?? [];
        const runsHash = payloadHash(runsList) ?? '';
        const attentionHash = attentionUpdated ? (payloadHash(attentionRaw) ?? '') : (prev?.attentionHash ?? '');

        const queueUnchanged = Boolean(prev && prev.queue && queueHash && prev.queueHash === queueHash);
        const runsUnchanged = Boolean(prev && prev.runs && runsHash && prev.runsHash === runsHash);
        const attentionUnchanged = !attentionUpdated || Boolean(prev && attentionHash && prev.attentionHash === attentionHash);

        const nextQueue = queueUnchanged && prev?.queue ? prev.queue : queueRaw;
        const nextRuns = runsUnchanged && prev?.runs ? prev.runs : runsList;
        const nextAttention = attentionUnchanged && prev?.attention !== undefined ? prev.attention : attentionRaw;

        lastPollRef.current = {
          api: current,
          queueHash,
          runsHash,
          attentionHash,
          queue: nextQueue,
          runs: nextRuns,
          attention: nextAttention,
        };

        const recovered = missedLastPollRef.current;
        missedLastPollRef.current = false;
        if (recovered || !(queueUnchanged && runsUnchanged && attentionUnchanged)) {
          ref.current.onRuns({
            queue: nextQueue,
            runs: nextRuns,
            attention: nextAttention,
            attentionUpdated,
          });
        }
        // Not awaited: a slow hub_status must not hold back the queue or the first load.
        void pollHub(current);
        await flush();
        return isActive ? 'active' : true;
      } catch (error) {
        missedLastPollRef.current = true;
        if (error instanceof ApiError && error.authRefused) {
          resetLiveSyncCache();
          lastPollRef.current = { api: current, queueHash: '', runsHash: '', attentionHash: '' };
          attentionAskedAt.current = 0;
          hubAskedAt.current = 0;
        }
        if (ref.current.api === current && error instanceof ApiError) ref.current.onMissedPoll(error);
        return error instanceof ApiError && error.authRefused ? 'refused' : false;
      }
    },
    [flush, pollHub]
  );

  const syncNow = useCallback(async () => {
    const current = ref.current.api;
    if (!current) return;
    // Dedupe overlapping syncNow() calls against the same server connection.
    if (inFlightSyncRef.current?.api === current) return inFlightSyncRef.current.promise;
    const promise = (async () => {
      if ((await poll(true)) === 'refused') return;
      await hydrate(
        current,
        (answer) => {
          if (ref.current.api === current) ref.current.onAnswer(answer);
        },
        ref.current.onAnswerBatch
          ? (batch) => {
              if (ref.current.api === current) ref.current.onAnswerBatch?.(batch);
            }
          : undefined,
        () => ref.current.api !== current
      );
    })().finally(() => {
      if (inFlightSyncRef.current?.promise === promise) inFlightSyncRef.current = null;
    });
    inFlightSyncRef.current = { api: current, promise };
    return promise;
  }, [poll]);

  useEffect(() => {
    if (!api) return;
    hubAskedAt.current = 0;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = IDLE_POLL_MS;
    let lastHydrated = Date.now();
    // Each resume starts a new loop; the id stops an older in-flight one from scheduling a second timer.
    let loop = 0;

    const tick = async (id: number) => {
      const result = await poll(false);
      if (stopped || id !== loop || AppState.currentState === 'background') return;
      delay = result === 'active' ? ACTIVE_POLL_MS : result === true ? IDLE_POLL_MS : Math.min(delay * 2, MAX_POLL_MS);
      timer = setTimeout(() => void tick(id), delay);
    };
    const restart = () => {
      clearTimeout(timer);
      loop += 1;
      void tick(loop);
    };

    void syncNow().catch(() => {});
    timer = setTimeout(restart, IDLE_POLL_MS);

    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        restart();
        if (Date.now() - lastHydrated > 60_000) {
          lastHydrated = Date.now();
          void syncNow().catch(() => {});
        }
      } else {
        clearTimeout(timer);
        loop += 1;
      }
    });

    return () => {
      stopped = true;
      clearTimeout(timer);
      sub.remove();
    };
  }, [api, poll, syncNow]);

  const resetPollCache = useCallback(() => {
    resetLiveSyncCache();
    lastPollRef.current = { api: ref.current.api, queueHash: '', runsHash: '', attentionHash: '' };
    attentionAskedAt.current = 0;
    hubAskedAt.current = 0;
    missedLastPollRef.current = true;
  }, []);

  return { flush, syncNow, resetPollCache };
}
