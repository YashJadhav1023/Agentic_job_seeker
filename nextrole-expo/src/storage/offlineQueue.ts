// Persistent queue for the six reversible actions only (SPEC.md Sec 7.2, 7.3). Everything else must wait for the
// server while the owner is looking, so it can never be queued here.
import type { AnswerRuleKey } from '@/types';

import { cacheStore } from './cacheStore';

export type QueuedAction =
  | { name: 'skipJob'; jobId: number }
  | { name: 'skipAttention'; attentionId: number }
  | { name: 'ignoreReply'; replyId: number }
  | { name: 'deleteQuestion'; questionId: number }
  | { name: 'naukriAlerts'; enabled: boolean }
  | { name: 'standingRule'; key: AnswerRuleKey; value: boolean | null };

export type QueuedItem = QueuedAction & { id: string; queuedAt: number };

export const REVERSIBLE_ACTIONS: ReadonlyArray<QueuedAction['name']> = [
  'skipJob',
  'skipAttention',
  'ignoreReply',
  'deleteQuestion',
  'naukriAlerts',
  'standingRule',
];

export const IRREVERSIBLE_ACTIONS: ReadonlyArray<string> = [
  'apply_to_jobs',
  'send_reply',
  'send_email',
  'whatsapp_send',
  'delete_document',
  'delete_alarm',
  'unlink_platform',
  'whatsapp_unlink',
  'suppress_contact',
  'rotate_ntfy',
  'overwrite_secret',
  'gmail_save',
  'mark_submitted',
  'create_account',
  'cancel_run',
  'autopilot_stop',
  'decide_message',
  'retry_outage_jobs',
  'sync_resume',
  'disconnect',
];

export function assertReversible(name: string): asserts name is QueuedAction['name'] {
  if (IRREVERSIBLE_ACTIONS.includes(name)) {
    throw new Error(`"${name}" is irreversible and must never be queued.`);
  }
  if (!(REVERSIBLE_ACTIONS as ReadonlyArray<string>).includes(name)) {
    throw new Error(`"${name}" is not a reversible action and cannot be queued.`);
  }
}

/** What the sender reports for one item. `retry` keeps it queued, `refused` rolls the screen back. */
export type SendOutcome = { result: 'sent' } | { result: 'retry' } | { result: 'refused'; message: string };

const MAX_AGE_MS = 24 * 60 * 60_000;

let items: QueuedItem[] | null = null;
let loadedIn = -1;
let flushing: Promise<void> | null = null;
let counter = 0;
const rollbacks = new Map<string, () => void>();

async function load(): Promise<QueuedItem[]> {
  if (items && loadedIn === cacheStore.generation) return items;
  const generation = cacheStore.generation;
  let parsed: unknown = [];
  try {
    parsed = JSON.parse((await cacheStore.readPrivate('queue.json')) ?? '[]');
  } catch {
    parsed = [];
  }
  // Another caller may have loaded while we were reading; keep its list.
  if (items && loadedIn === generation) return items;
  items = (Array.isArray(parsed) ? (parsed as QueuedItem[]) : []).filter((item) =>
    (REVERSIBLE_ACTIONS as ReadonlyArray<string>).includes(item?.name)
  );
  loadedIn = generation;
  return items;
}

async function save(): Promise<void> {
  await cacheStore.writePrivate('queue.json', JSON.stringify(items ?? [])).catch(() => {});
}

export const offlineQueue = {
  async enqueue(action: QueuedAction, rollback?: () => void): Promise<void> {
    assertReversible(action.name);
    const list = await load();
    counter += 1;
    const item: QueuedItem = { ...action, id: `${Date.now()}-${counter}`, queuedAt: Date.now() };
    if (rollback) rollbacks.set(item.id, rollback);
    list.push(item);
    await save();
  },

  async size(): Promise<number> {
    return (await load()).length;
  },

  /** Sends in order. Stops at the first item that has to be retried so order is preserved. */
  flush(
    send: (item: QueuedItem) => Promise<SendOutcome>,
    onRefused: (item: QueuedItem, message: string) => void
  ): Promise<void> {
    if (flushing) return flushing;
    const generation = cacheStore.generation;
    flushing = (async () => {
      const list = await load();
      while (list.length && generation === cacheStore.generation) {
        const item = list[0];
        const outcome: SendOutcome =
          Date.now() - item.queuedAt > MAX_AGE_MS
            ? { result: 'refused', message: 'A change waited more than a day and was not sent.' }
            : await send(item);
        if (generation !== cacheStore.generation || outcome.result === 'retry') return;
        list.shift();
        await save();
        if (outcome.result === 'refused') {
          rollbacks.get(item.id)?.();
          onRefused(item, outcome.message);
        }
        rollbacks.delete(item.id);
      }
    })().finally(() => {
      flushing = null;
    });
    return flushing;
  },

  /** Disconnect: the file goes with cacheStore.wipe(); this drops the in-memory copy. */
  clear(): void {
    items = null;
    loadedIn = -1;
    rollbacks.clear();
  },
};
