// Foreground aging for the LiveActivityPill (SPEC.md Sec 8.4). The server pushes no progress, so what is shown is
// only as fresh as the last poll. Nothing here can stop a run.
import type { LiveRunState } from '@/types';
import { formatClockTime } from '@/utils/format';

export const RUN_NOTICE_KEEP_MS = 10 * 60_000;

export type RunFacts = Omit<LiveRunState, 'isLive' | 'lastSeenAt'>;

export class RunNoticeTracker {
  private facts: RunFacts | null = null;
  private heardAt = 0;
  private live = false;
  private readonly swiped = new Set<string>();

  /** A successful poll. null means nothing is running. */
  heard(facts: RunFacts | null, now = Date.now()): void {
    this.facts = facts;
    this.heardAt = now;
    this.live = true;
  }

  /** A poll that did not reach the server. */
  missed(): void {
    this.live = false;
  }

  swipe(runId: string): void {
    this.swiped.add(runId);
  }

  restore(runId: string): void {
    this.swiped.delete(runId);
  }

  isSwiped(runId: string): boolean {
    return this.swiped.has(runId);
  }

  /** forget=true also clears swipe memory (disconnect or server switch). */
  hide(forget: boolean): void {
    this.facts = null;
    this.live = false;
    if (forget) this.swiped.clear();
  }

  view(now = Date.now()): LiveRunState | null {
    if (!this.facts || now - this.heardAt > RUN_NOTICE_KEEP_MS) return null;
    return {
      ...this.facts,
      isLive: this.live,
      lastSeenAt: formatClockTime(new Date(this.heardAt)),
    };
  }
}
