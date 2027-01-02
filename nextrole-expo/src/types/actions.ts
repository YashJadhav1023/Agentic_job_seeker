// Action safety, Receipt Sheet, Undo Toast, Live Pill & Dock types — DESIGN.md Sec 4.4–4.6 & 6.1

export type ReviewActionType =
  | 'retry'
  | 'skip'
  | 'mark_applied'
  | 'not_applied'
  | 'not_this_mail'
  | 'undo';

export type ReceiptStatus =
  | 'idle'
  | 'sending'
  | 'verified'
  | 'queued'
  | 'uncertain'
  | 'failed';

export type ReceiptTone = 'accent' | 'danger' | 'attention';

export interface ReceiptDetailRow {
  label: string;
  value: string;
  mono?: boolean;
  tnum?: boolean;
  tone?: 'default' | 'verified' | 'attention' | 'danger';
  selectable?: boolean;
}

export interface ReceiptResultPayload {
  status: Exclude<ReceiptStatus, 'idle' | 'sending'>;
  title: string;
  message: string;
  runId?: string;
  /** Set when one confirmation started more than one run. */
  runIds?: string[];
  ctaLabel?: string;
}

export interface IrreversibleActionSpec {
  id: string;
  title: string; // Verb + object, e.g. "Send reply to Northwind Systems"
  subtitle: string; // Plain consequence sentence
  slideLabel: string; // e.g. "Slide to send reply"
  fallbackButtonLabel: string; // Accessible single-tap WCAG 2.5.7 fallback
  verifiedTitle: string; // Past tense matching verb, e.g. "Reply sent"
  tone?: ReceiptTone;
  details: ReceiptDetailRow[];
  warningNote?: string;
  simulateOutcome?: 'verified' | 'queued' | 'uncertain' | 'failed';
  launchRunId?: string;
  /** Demo mode only. Live mode routes the confirmation to the server by `id` and `payload`. */
  onConfirm?: () => void | Promise<ReceiptResultPayload | void>;
  /** Live-mode inputs the id cannot carry. Memory only: never shown, logged or saved. */
  payload?: Record<string, unknown>;
  /** Called after a Live confirmation, with the server reply when there was one. */
  onSettled?: (result: ReceiptResultPayload, data?: unknown) => void;
}

export interface UndoToastItem {
  id: string;
  message: string;
  actionLabel: string; // Always "Undo" or short verb
  durationMs: number; // Default 6000
  stays: boolean; // True when TalkBack/screen reader is active (WCAG 2.2.2)
  createdAt: number;
  onUndo: () => void;
  onCommit?: () => void;
}

export interface LiveRunState {
  runId: string;
  title: string;
  done: number;
  total: number;
  isLive: boolean;
  lastSeenAt: string; // HH:mm
  canStop: boolean;
  dryRun: boolean;
  waitingOnOwner?: boolean;
}

export type DockMode =
  | 'multi-select-jobs'
  | 'pending-attention'
  | 'active-run'
  | 'idle';
