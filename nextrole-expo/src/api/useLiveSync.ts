// Stale-while-revalidate loader, foreground run poller and reversible-queue flusher (SPEC.md Sec 5.4, 7.2).
import { useCallback, useEffect, useRef } from 'react';
import { AppState } from 'react-native';

import { cacheStore, jobsVariant, type KeptAnswer } from '@/storage/cacheStore';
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

  const saved = await cacheStore.read(kind, variant).catch(() => null);
  if (superseded()) return;
  const stale = saved ? { value: saved.data as T, at: saved.at } : {};
  if (saved) emit({ ...stale, refreshing: true, current: false, order });

  try {
    const value = await fetcher();
    if (superseded()) return;
    emit({ value, at: Date.now(), refreshing: false, current: true, order });
    await cacheStore.write(kind, variant, value, generation).catch(() => false);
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
  onAnswer: (answer: HydratedAnswer) => void
): Promise<void> {
  sequence += 1;
  const order = sequence;
  const generation = cacheStore.generation;
  const slot = `direct|${kind}`;
  latest.set(slot, order);
  const superseded = () => latest.get(slot) !== order || generation !== cacheStore.generation;
  try {
    const value = await fetcher();
    if (superseded() || value === null) return;
    onAnswer({ kind, known: { value, at: Date.now(), refreshing: false, current: true, order } });
  } catch (caught) {
    if (superseded()) return;
    const failed = caught instanceof ApiError ? caught : new ApiError('server', 'Could not load this data.');
    onAnswer({ kind, known: { refreshing: false, failed, current: false, order } });
  }
}

/** Loads the list answers worth keeping. `job` detail is loaded on demand with loadKnown. */
export async function hydrate(api: Endpoints, deliver: (answer: HydratedAnswer) => void): Promise<void> {
  // After a 401 or lockout nothing else from this pass reaches the screen, saved copies included.
  let halted = false;
  const onAnswer = (answer: HydratedAnswer) => {
    if (halted) return;
    halted = Boolean(answer.known.failed?.authRefused);
    deliver(answer);
  };
  const load = (kind: KeptAnswer, variant: string, fetcher: () => Promise<unknown>) =>
    loadKnown(kind, variant, fetcher, (known) => onAnswer({ kind, known }));

  const direct = (kind: DirectKind, fetcher: () => Promise<unknown>) => loadDirect(kind, fetcher, onAnswer);

  await Promise.all([
    direct('profile', () => api.profile()),
    direct('additions', () => api.promptAdditions()),
    direct('guided', () => api.guidedQuestions()),
    direct('layouts', () => api.formLayouts()),
    direct('conversion', () => api.conversion()),
    direct('answerSources', () => api.answerSources()),
    direct('resume', () => api.resume()),
    direct('documents', () => api.documents()),
    direct('accounts', () => api.accounts()),
    direct('siteAccounts', () => api.siteAccounts()),
    direct('secrets', () => api.secrets()),
    direct('naukriAlerts', () => api.naukriAlerts()),
    direct('notifications', () => api.notificationStatus()),
    direct('whatsapp', () => api.callTool('whatsapp_status')),
    direct('whatsappContacts', () => api.callTool('whatsapp_contacts')),
    direct('alarms', () => api.callTool('alarm_list')),
    load('tools', '', () => api.listTools()),
    load('jobs', jobsVariant({}), () => api.callTool('list_jobs', { limit: JOBS_PAGE })),
    load('review', '', () => api.review()),
    load('questions', '', () => api.formQuestions()),
    // Answered questions for the Memory Vault stay in memory only.
    direct('answerVault', () => api.formQuestions(true)),
    load('decisions', '', () => api.callTool('waiting_decisions')),
    load('today', '', () => api.today()),
    load('todayNumbers', '', () => api.callTool('hub_status')),
    load('tracker', '', () => api.callTool('tracker_report')),
    load('funnel', '', () => api.funnel()),
    load('contacts', '', () => api.callTool('list_hr_contacts')),
    load('replies', 'null', () => api.replies()),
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
}

export const JOBS_PAGE = 100;

const HUB_STATUS_MS = 30_000;
const ACTIVE_POLL_MS = 5_000;
const IDLE_POLL_MS = 20_000;
const MAX_POLL_MS = 120_000;

export interface LiveSyncOptions {
  /** null in Demo mode: no network traffic at all. */
  api: Endpoints | null;
  onAnswer: (answer: HydratedAnswer) => void;
  onRuns: (snapshot: RunsSnapshot) => void;
  onMissedPoll: (error: ApiError) => void;
  onRefused: (item: QueuedItem, message: string) => void;
}

export function useLiveSync(options: LiveSyncOptions): { flush: () => Promise<void>; syncNow: () => Promise<void> } {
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

  const pollHub = useCallback(async (current: Endpoints) => {
    if (Date.now() - hubAskedAt.current < HUB_STATUS_MS) return;
    hubAskedAt.current = Date.now();
    try {
      const value = await current.callTool('hub_status');
      if (ref.current.api !== current) return;
      sequence += 1;
      ref.current.onAnswer({
        kind: 'todayNumbers',
        known: { value, at: Date.now(), refreshing: false, current: true, order: sequence },
      });
    } catch {
      // The indicators expire on their own when hub_status stops answering.
      hubAskedAt.current = 0;
    }
  }, []);

  /** Resolves true when the server answered, 'refused' when it rejects this phone. */
  const poll = useCallback(async (): Promise<boolean | 'active' | 'refused'> => {
    const current = ref.current.api;
    if (!current) return false;
    try {
      const [queue, runs, attention] = await Promise.all([
        current.queue(),
        current.runs(),
        current.callTool('attention_list'),
      ]);
      if (ref.current.api !== current) return false;
      ref.current.onRuns({ queue, runs: runs?.runs ?? [], attention });
      // Not awaited: a slow hub_status must not hold back the queue or the first load.
      void pollHub(current);
      await flush();
      return queue?.running?.length || queue?.queued?.length ? 'active' : true;
    } catch (error) {
      if (ref.current.api === current && error instanceof ApiError) ref.current.onMissedPoll(error);
      return error instanceof ApiError && error.authRefused ? 'refused' : false;
    }
  }, [flush, pollHub]);

  const syncNow = useCallback(async () => {
    const current = ref.current.api;
    if (!current) return;
    if ((await poll()) === 'refused') return;
    await hydrate(current, (answer) => {
      if (ref.current.api === current) ref.current.onAnswer(answer);
    });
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
      const result = await poll();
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
    timer = setTimeout(restart, ACTIVE_POLL_MS);

    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        restart();
        if (Date.now() - lastHydrated > 60_000) {
          lastHydrated = Date.now();
          void hydrate(api, (answer) => {
            if (!stopped) ref.current.onAnswer(answer);
          }).catch(() => {});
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

  return { flush, syncNow };
}
