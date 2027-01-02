import React, {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
} from 'react';
import { AccessibilityInfo, AppState } from 'react-native';

import { ApiClient, ApiError } from '@/api/client';
import { createEndpoints, type Endpoints } from '@/api/endpoints';
import {
  asObj,
  mapAccounts,
  mapAdditionObjects,
  mapAlarm,
  mapAnswerSources,
  mapConversion,
  mapDecisions,
  mapDocument,
  mapFormLayout,
  mapFunnel,
  mapGuidedQuestion,
  mapNaukriAlerts,
  mapNotifications,
  mapPausedServices,
  mapProfile,
  mapResume,
  mapRunDetail,
  mapSecrets,
  mapSiteAccount,
  mapTool,
  mapWhatsApp,
  mapWhatsAppContacts,
  mergeReview,
} from '@/api/liveMappers';
import {
  listOf,
  mapAttention,
  mapContact,
  mapJob,
  mapListJobsMeta,
  mapQuestion,
  mapReply,
  mapRun,
} from '@/api/mappers';
import {
  hydrateAdditions,
  resetLiveSyncCache,
  useLiveSync,
  type HydratedAnswer,
  type RunsSnapshot,
} from '@/api/useLiveSync';

import {
  MOCK_ACCOUNTS,
  MOCK_ALARMS,
  MOCK_ANSWER_SOURCES,
  MOCK_APPLICATIONS,
  MOCK_ATS_RESULT,
  MOCK_ATTENTION_ITEMS,
  MOCK_AUTOMATION_STATUS,
  MOCK_AUTO_ANSWER_TASKS,
  MOCK_CONVERSION,
  MOCK_DOCUMENTS,
  MOCK_FORM_LAYOUTS,
  MOCK_FORM_QUESTIONS,
  MOCK_FUNNEL,
  MOCK_GUIDED_QUESTIONS,
  MOCK_HR_CONTACTS,
  MOCK_JOBS,
  MOCK_NAUKRI_ALERTS,
  MOCK_NOTIFICATION_STATUS,
  MOCK_PAUSED_SERVICES,
  MOCK_PROFILE,
  MOCK_QUEUE_SNAPSHOT,
  MOCK_RECRUITER_REPLIES,
  MOCK_RESUME,
  MOCK_RUNS,
  MOCK_RUN_DETAILS,
  MOCK_SCHEDULER_STATUS,
  MOCK_SECRETS,
  MOCK_SITE_ACCOUNTS,
  MOCK_TODAY_SUMMARY,
  MOCK_TOOLS,
  MOCK_WAITING_DECISIONS,
  MOCK_WHATSAPP_STATUS,
} from '@/mocks';
import { registerFcmToken } from '@/notifications/pushHandler';
import { RunNoticeTracker } from '@/notifications/runNotice';
import { cacheStore } from '@/storage/cacheStore';
import { idempotencyStore } from '@/storage/idempotencyStore';
import { offlineQueue, type QueuedAction } from '@/storage/offlineQueue';
import {
  clearSecureStore,
  isValidToken,
  loadCredentials,
  MIN_TOKEN_LENGTH,
  normalizeBaseUrl,
  saveCredentials,
} from '@/storage/secureStore';
import { durations } from '@/theme';

import {
  EMPTY_ACCOUNTS,
  EMPTY_ANSWER_SOURCES,
  EMPTY_ATS,
  EMPTY_AUTOMATION,
  EMPTY_CONVERSION,
  EMPTY_FUNNEL,
  EMPTY_NAUKRI_ALERTS,
  EMPTY_NOTIFICATIONS,
  EMPTY_PROFILE,
  EMPTY_RESUME,
  EMPTY_SCHEDULER,
  EMPTY_TODAY,
  EMPTY_WHATSAPP,
} from './emptySlices';
import {
  decideMessage,
  ensureDone,
  errorText,
  launchSummary,
  retryOutage,
  routeReceipt,
  saveAlarm,
} from './liveActions';
import { isDryRun, receiptModeKey } from './receiptMode';
import type {
  AccountsOverview,
  Alarm,
  AnalyticsFunnel,
  AnswerRuleKey,
  AnswerRuleValue,
  AnswerSourcesReport,
  Application,
  AtsResult,
  AttentionItem,
  AutoAnswerTask,
  AutomationStatus,
  ConversionReport,
  DataAdapterMode,
  DockMode,
  DocumentItem,
  FormLayout,
  FormQuestion,
  GuidedQuestion,
  HrContact,
  IrreversibleActionSpec,
  Job,
  JobBucketTotals,
  JobSort,
  LiveRunState,
  NaukriAlertSettings,
  NotificationStatus,
  PausedService,
  PromptAddition,
  QueueSnapshot,
  ReceiptResultPayload,
  ReceiptStatus,
  RecruiterReply,
  ResumeMeta,
  ReviewActionType,
  RunDetail,
  RunSummary,
  SchedulerStatus,
  SecretName,
  SecretStatus,
  SiteAccount,
  TodaySummary,
  Tool,
  UndoToastItem,
  UserProfile,
  WaitingDecision,
  WhatsAppSettings,
  WhatsAppStatus,
} from '@/types';
import { formatClockTime, generateIdempotencyKey } from '@/utils';

export interface ShowUndoToastOptions {
  message: string;
  actionLabel?: string;
  durationMs?: number;
  onUndo: () => void;
  onCommit?: () => void;
}

export type ConnectionMode = 'demo' | 'live';

export interface JobsPage {
  /** '' is the unfiltered first page. */
  key: string;
  hasMore: boolean;
  loading: boolean;
  nextOffset: number;
  total?: number;
  sort?: JobSort;
  runId?: string;
}

export interface LoadJobsBucketOptions {
  sort?: JobSort;
  /** Pass `null` explicitly to clear any active run filter; omitting preserves the current bucket's filter. */
  runId?: string | null;
}

const BUCKET_PAGE = 50;
const DEMO_SERVER_URL = 'https://hub.nextrole.example';
const RECEIPT_SIMULATION_MS = 650;
/** A server indicator older than this is no longer shown as current. */
const STATUS_TTL_MS = 90_000;

export interface AppMockStoreValue {
  // Demo (sample data, no network) or Live (your server)
  connectionMode: ConnectionMode;
  /** True while the saved server is being read at start-up. */
  booting: boolean;
  /** A server and token are saved on this phone. */
  hasSavedServer: boolean;
  pairWithServer: (url: string, token: string) => Promise<void>;
  switchToDemoMode: () => void;
  switchToLiveMode: () => Promise<boolean>;
  syncNow: () => Promise<void>;
  // Adapter / connection state
  adapterMode: DataAdapterMode;
  setAdapterMode: (mode: DataAdapterMode) => void;
  lastSyncedAt: string;
  paired: boolean;
  serverUrl: string;
  disconnect: () => Promise<void>;
  /** Whether the server has answered about waiting requests in this session. Always 'ok' in Demo mode. */
  attentionSync: 'pending' | 'ok' | 'failed';
  /** Set when the last tool list request failed. */
  toolsError: string | null;
  reloadTools: () => Promise<void>;
  /** Paging of the job list on the server. null until the server has answered. */
  jobsPage: JobsPage | null;
  /** Server total counts per job bucket key and raw status name. */
  jobTotals: JobBucketTotals;
  loadJobsBucket: (
    key: string,
    statuses: string[],
    more?: boolean,
    options?: LoadJobsBucketOptions
  ) => Promise<void>;
  refreshAdditions: () => Promise<void>;
  simulateRollbackOnToggle: boolean;
  setSimulateRollbackOnToggle: (value: boolean) => void;
  lastErrorBanner: string | null;
  clearErrorBanner: () => void;

  // Domain slices
  jobs: Job[];
  applications: Application[];
  autoAnswerTasks: AutoAnswerTask[];
  tools: Tool[];
  profile: UserProfile;
  guidedQuestions: GuidedQuestion[];
  resumeMeta: ResumeMeta;
  atsResult: AtsResult;
  documents: DocumentItem[];
  secrets: SecretStatus[];
  accountsOverview: AccountsOverview;
  siteAccounts: SiteAccount[];
  recruiterReplies: RecruiterReply[];
  hrContacts: HrContact[];
  whatsAppStatus: WhatsAppStatus;
  naukriAlerts: NaukriAlertSettings;
  notificationStatus: NotificationStatus;
  alarms: Alarm[];
  schedulerStatus: SchedulerStatus;
  runs: RunSummary[];
  runDetails: Record<string, RunDetail>;
  queueSnapshot: QueueSnapshot;
  automationStatus: AutomationStatus;
  pausedServices: PausedService[];
  todaySummary: TodaySummary;
  attentionItems: AttentionItem[];
  formQuestions: FormQuestion[];
  waitingDecisions: WaitingDecision;
  formLayouts: FormLayout[];
  analyticsFunnel: AnalyticsFunnel;
  conversionReport: ConversionReport;
  answerSourcesReport: AnswerSourcesReport;

  // Multi-select & Contextual Dock
  selectedJobIds: number[];
  toggleSelectJob: (jobId: number) => void;
  selectMultipleJobs: (jobIds: number[]) => void;
  clearSelectedJobs: () => void;
  pendingAttentionDockDismissed: boolean;
  dismissPendingAttentionDock: () => void;
  activeDockMode: DockMode;

  // Live Activity Pill
  liveRun: LiveRunState | null;
  dismissedRunIds: string[];
  dismissRunPill: (runId: string) => void;
  restoreRunPill: (runId: string) => void;
  isPillHiddenForRun: (runId: string) => boolean;

  // Global HairlineReceiptSheet
  activeReceipt: IrreversibleActionSpec | null;
  receiptStatus: ReceiptStatus;
  receiptResult: ReceiptResultPayload | null;
  receiptIdempotencyKey: string | null;
  openReceipt: (spec: IrreversibleActionSpec) => void;
  confirmReceipt: () => Promise<void>;
  closeReceipt: () => void;

  // Global Undo Toast (6000ms timer, stays=true under TalkBack)
  undoToast: UndoToastItem | null;
  screenReaderEnabled: boolean;
  showUndoToast: (options: ShowUndoToastOptions) => void;
  triggerUndo: () => void;
  dismissUndoToast: () => void;

  // Command Palette (Cmd+K / Ctrl+K)
  commandPaletteOpen: boolean;
  openCommandPalette: () => void;
  closeCommandPalette: () => void;
  toggleCommandPalette: () => void;

  // Optimistic atOnce toggles (with rollback simulation)
  toggleRule: (key: AnswerRuleKey, value: AnswerRuleValue) => void;
  toggleNaukriAlerts: (enabled: boolean) => void;

  // Reversible withUndo actions (6s hold before committing)
  skipJob: (jobId: number) => void;
  skipAttention: (attentionId: number) => void;
  ignoreReply: (replyId: number) => void;
  deleteQuestion: (questionId: number) => void;

  // Server-first / mock domain mutations
  answerFormQuestion: (id: number, answer: string) => boolean | Promise<boolean>;
  addCustomQuestion: (question: string, answer: string) => boolean | Promise<boolean>;
  saveReplyDraft: (id: number, draft: string) => boolean | Promise<boolean>;
  sendReplyConfirmed: (id: number) => void;
  /** These answer false when nothing was saved; in Live mode they answer after the server does. */
  saveGuidedAnswers: (answers: Record<string, string>) => boolean | Promise<boolean>;
  saveProfileYaml: (yaml: string, masterPrompt?: string) => boolean | Promise<boolean>;
  markReviewJob: (jobId: number, action: ReviewActionType) => boolean | Promise<boolean>;
  resolveAttentionValue: (id: number, value: string) => boolean | Promise<boolean>;
  toggleAutomationDryRun: (dryRun: boolean) => void;
  setAutopilotStopped: (stopped: boolean) => void;
  updateWhatsAppSettings: (patch: Partial<WhatsAppSettings>) => boolean | Promise<boolean>;
  toggleAlarm: (id: string, enabled: boolean) => void;
  addAlarm: (alarm: Alarm) => void;
  deleteAlarm: (id: string) => void;
  /** Live mode stores value; Demo ignores it. */
  markSecretConfigured: (name: SecretName, value?: string) => boolean | Promise<boolean>;
  deleteDocument: (docType: string) => void;
  suppressContact: (emailOrDomain: string) => void;
  unlinkPlatform: (platform: 'linkedin' | 'naukri' | 'indeed') => void;
  unlinkWhatsApp: () => void;
  cancelRun: (runId: string) => void;
  decideUnsureMessage: (id: string, sent: boolean) => void;
  retryOutageJobs: (includeMaybeSent: boolean) => void;
  rotateNtfyTopic: () => void;

  /** Typed endpoints for request-scoped screens (previews, uploads, remote view). null in Demo mode. */
  liveApi: Endpoints | null;
  loadRunDetail: (runId: string) => void;

  // Derived helpers & selectors
  getJobById: (id: number) => Job | undefined;
  getRunDetail: (runId: string) => RunDetail | undefined;
  getReplyById: (id: number) => RecruiterReply | undefined;
  getToolByName: (name: string) => Tool | undefined;
  needsYouCount: number;
  pendingReviewCount: number;
  unreadRepliesCount: number;
}

/** Shallow equality for selector slices (arrays, plain objects, primitives). */
export function shallowEqual<T>(a: T, b: T): boolean {
  if (Object.is(a, b)) return true;
  if (typeof a !== 'object' || a === null || typeof b !== 'object' || b === null) return false;
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    for (let i = 0; i < a.length; i += 1) {
      if (!Object.is(a[i], b[i])) return false;
    }
    return true;
  }
  const keysA = Object.keys(a as Record<string, unknown>);
  const keysB = Object.keys(b as Record<string, unknown>);
  if (keysA.length !== keysB.length) return false;
  const recA = a as Record<string, unknown>;
  const recB = b as Record<string, unknown>;
  for (const key of keysA) {
    if (!Object.prototype.hasOwnProperty.call(recB, key) || !Object.is(recA[key], recB[key])) return false;
  }
  return true;
}

interface StoreBox {
  getSnapshot: () => AppMockStoreValue;
  subscribe: (listener: () => void) => () => void;
  setSnapshot: (next: AppMockStoreValue) => void;
}

function createStoreBox(initial: AppMockStoreValue): StoreBox {
  let snapshot = initial;
  const listeners = new Set<() => void>();
  return {
    getSnapshot: () => snapshot,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    setSnapshot: (next) => {
      if (Object.is(snapshot, next)) return;
      snapshot = next;
      listeners.forEach((listener) => listener());
    },
  };
}

const AppStoreContext = createContext<StoreBox | null>(null);

interface StoreData {
  connectionMode: ConnectionMode;
  booting: boolean;
  hasSavedServer: boolean;
  adapterMode: DataAdapterMode;
  lastSyncedAt: string;
  paired: boolean;
  serverUrl: string;
  attentionSync: 'pending' | 'ok' | 'failed';
  toolsError: string | null;
  jobsPage: JobsPage | null;
  jobTotals: JobBucketTotals;
  simulateRollbackOnToggle: boolean;
  lastErrorBanner: string | null;
  liveApi: Endpoints | null;
  liveRunState: LiveRunState | null;

  jobs: Job[];
  applications: Application[];
  autoAnswerTasks: AutoAnswerTask[];
  tools: Tool[];
  profile: UserProfile;
  guidedQuestions: GuidedQuestion[];
  resumeMeta: ResumeMeta;
  atsResult: AtsResult;
  documents: DocumentItem[];
  secrets: SecretStatus[];
  accountsOverview: AccountsOverview;
  siteAccounts: SiteAccount[];
  recruiterReplies: RecruiterReply[];
  hrContacts: HrContact[];
  whatsAppStatus: WhatsAppStatus;
  naukriAlerts: NaukriAlertSettings;
  notificationStatus: NotificationStatus;
  alarms: Alarm[];
  schedulerStatus: SchedulerStatus;
  runs: RunSummary[];
  runDetails: Record<string, RunDetail>;
  queueSnapshot: QueueSnapshot;
  automationStatus: AutomationStatus;
  pausedServices: PausedService[];
  rawTodaySummary: TodaySummary;
  attentionItems: AttentionItem[];
  formQuestions: FormQuestion[];
  waitingDecisions: WaitingDecision;
  formLayouts: FormLayout[];
  analyticsFunnel: AnalyticsFunnel;
  conversionReport: ConversionReport;
  answerSourcesReport: AnswerSourcesReport;

  selectedJobIds: number[];
  pendingAttentionDockDismissed: boolean;
  dismissedRunIds: string[];

  activeReceipt: IrreversibleActionSpec | null;
  receiptStatus: ReceiptStatus;
  receiptResult: ReceiptResultPayload | null;
  receiptIdempotencyKey: string | null;

  undoToast: UndoToastItem | null;
  screenReaderEnabled: boolean;
  commandPaletteOpen: boolean;

  reviewTotal: number | null;
}

function demoJobTotals(jobs: Job[]): JobBucketTotals {
  const counts: JobBucketTotals = { '': jobs.length };
  for (const job of jobs) {
    counts[job.status] = (counts[job.status] ?? 0) + 1;
  }
  return counts;
}

function computeReviewTotal(reviewPayload: unknown): number | null {
  if (!reviewPayload) return null;
  const root = asObj(reviewPayload);
  const rawCounts = asObj(root.counts);
  const entries = Object.entries(rawCounts).filter(([, v]) => Number.isFinite(Number(v)));
  if (entries.length > 0) {
    return entries.reduce((sum, [, v]) => sum + Math.max(0, Number(v)), 0);
  }
  if (Array.isArray(root.items)) return root.items.length;
  return null;
}

function emptyServer() {
  return {
    review: null as unknown,
    funnel: null as unknown,
    tracker: null as unknown,
    additions: [] as string[],
    promptAdditions: [] as PromptAddition[],
    alarms: null as unknown,
    firstJobs: [] as Job[],
    /** Extra pages, and the status filter / sort / run filter they were asked with. */
    pagedJobs: [] as Job[],
    bucket: null as { key: string; statuses: string[]; sort: JobSort; runId?: string } | null,
    pendingQuestions: [] as FormQuestion[],
    answeredQuestions: [] as FormQuestion[],
  };
}

function initialData(): StoreData {
  return {
    connectionMode: 'demo',
    booting: true,
    hasSavedServer: false,
    adapterMode: 'content',
    lastSyncedAt: new Date().toISOString(),
    paired: false,
    serverUrl: DEMO_SERVER_URL,
    attentionSync: 'pending',
    toolsError: null,
    jobsPage: null,
    jobTotals: demoJobTotals(MOCK_JOBS),
    simulateRollbackOnToggle: false,
    lastErrorBanner: null,
    liveApi: null,
    liveRunState: null,

    jobs: MOCK_JOBS,
    applications: MOCK_APPLICATIONS,
    autoAnswerTasks: MOCK_AUTO_ANSWER_TASKS,
    tools: MOCK_TOOLS,
    profile: MOCK_PROFILE,
    guidedQuestions: MOCK_GUIDED_QUESTIONS,
    resumeMeta: MOCK_RESUME,
    atsResult: MOCK_ATS_RESULT,
    documents: MOCK_DOCUMENTS,
    secrets: MOCK_SECRETS,
    accountsOverview: MOCK_ACCOUNTS,
    siteAccounts: MOCK_SITE_ACCOUNTS,
    recruiterReplies: MOCK_RECRUITER_REPLIES,
    hrContacts: MOCK_HR_CONTACTS,
    whatsAppStatus: MOCK_WHATSAPP_STATUS,
    naukriAlerts: MOCK_NAUKRI_ALERTS,
    notificationStatus: MOCK_NOTIFICATION_STATUS,
    alarms: MOCK_ALARMS,
    schedulerStatus: MOCK_SCHEDULER_STATUS,
    runs: MOCK_RUNS,
    runDetails: MOCK_RUN_DETAILS,
    queueSnapshot: MOCK_QUEUE_SNAPSHOT,
    automationStatus: MOCK_AUTOMATION_STATUS,
    pausedServices: MOCK_PAUSED_SERVICES,
    rawTodaySummary: MOCK_TODAY_SUMMARY,
    attentionItems: MOCK_ATTENTION_ITEMS,
    formQuestions: MOCK_FORM_QUESTIONS,
    waitingDecisions: MOCK_WAITING_DECISIONS,
    formLayouts: MOCK_FORM_LAYOUTS,
    analyticsFunnel: MOCK_FUNNEL,
    conversionReport: MOCK_CONVERSION,
    answerSourcesReport: MOCK_ANSWER_SOURCES,

    selectedJobIds: [],
    pendingAttentionDockDismissed: false,
    dismissedRunIds: [],

    activeReceipt: null,
    receiptStatus: 'idle',
    receiptResult: null,
    receiptIdempotencyKey: null,

    undoToast: null,
    screenReaderEnabled: false,
    commandPaletteOpen: false,

    reviewTotal: null,
  };
}

function resetDataForMode(prev: StoreData, mode: ConnectionMode): StoreData {
  const demo = mode === 'demo';
  const list = <T,>(sample: T[]): T[] => (demo ? sample : []);
  return {
    ...prev,
    jobs: list(MOCK_JOBS),
    documents: list(MOCK_DOCUMENTS),
    secrets: list(MOCK_SECRETS),
    recruiterReplies: list(MOCK_RECRUITER_REPLIES),
    hrContacts: list(MOCK_HR_CONTACTS),
    alarms: list(MOCK_ALARMS),
    runs: list(MOCK_RUNS),
    attentionItems: list(MOCK_ATTENTION_ITEMS),
    formQuestions: list(MOCK_FORM_QUESTIONS),
    waitingDecisions: demo ? MOCK_WAITING_DECISIONS : { unsure_messages: [], outage_jobs: [] },
    queueSnapshot: demo ? MOCK_QUEUE_SNAPSHOT : { running: [], queued: [], max_parallel: 0 },
    guidedQuestions: list(MOCK_GUIDED_QUESTIONS),
    profile: demo ? MOCK_PROFILE : EMPTY_PROFILE,
    naukriAlerts: demo ? MOCK_NAUKRI_ALERTS : EMPTY_NAUKRI_ALERTS,
    whatsAppStatus: demo ? MOCK_WHATSAPP_STATUS : EMPTY_WHATSAPP,
    accountsOverview: demo ? MOCK_ACCOUNTS : EMPTY_ACCOUNTS,
    notificationStatus: demo ? MOCK_NOTIFICATION_STATUS : EMPTY_NOTIFICATIONS,
    automationStatus: demo ? MOCK_AUTOMATION_STATUS : EMPTY_AUTOMATION,
    applications: list(MOCK_APPLICATIONS),
    autoAnswerTasks: list(MOCK_AUTO_ANSWER_TASKS),
    tools: list(MOCK_TOOLS),
    resumeMeta: demo ? MOCK_RESUME : EMPTY_RESUME,
    atsResult: demo ? MOCK_ATS_RESULT : EMPTY_ATS,
    siteAccounts: list(MOCK_SITE_ACCOUNTS),
    schedulerStatus: demo ? MOCK_SCHEDULER_STATUS : EMPTY_SCHEDULER,
    runDetails: demo ? MOCK_RUN_DETAILS : {},
    pausedServices: list(MOCK_PAUSED_SERVICES),
    rawTodaySummary: demo ? MOCK_TODAY_SUMMARY : EMPTY_TODAY,
    formLayouts: list(MOCK_FORM_LAYOUTS),
    analyticsFunnel: demo ? MOCK_FUNNEL : EMPTY_FUNNEL,
    conversionReport: demo ? MOCK_CONVERSION : EMPTY_CONVERSION,
    answerSourcesReport: demo ? MOCK_ANSWER_SOURCES : EMPTY_ANSWER_SOURCES,
    attentionSync: 'pending',
    toolsError: null,
    jobsPage: null,
    jobTotals: demo ? demoJobTotals(MOCK_JOBS) : {},
    selectedJobIds: [],
    dismissedRunIds: [],
    pendingAttentionDockDismissed: false,
    liveRunState: null,
    lastErrorBanner: null,
    reviewTotal: null,
  };
}

function sameNumberMap(a: JobBucketTotals, b: JobBucketTotals): boolean {
  const ka = Object.keys(a);
  const kb = Object.keys(b);
  if (ka.length !== kb.length) return false;
  for (const k of ka) {
    if (a[k] !== b[k]) return false;
  }
  return true;
}

function mergeJobsWithSkipped(server: ReturnType<typeof emptyServer>, skipped: Set<number>): Job[] {
  // When a run filter is active, keep ONLY that run's pagedJobs — never mix in global first-page jobs!
  const all = server.bucket?.runId
    ? server.pagedJobs
    : (() => {
        const seen = new Set(server.firstJobs.map((j) => j.id));
        return [...server.firstJobs, ...server.pagedJobs.filter((j) => !seen.has(j.id))];
      })();
  const shown = all.map((j): Job =>
    skipped.has(j.id)
      ? { ...j, status: 'skip', need: undefined, display: { state: 'skipped', label: 'Skipped', action: 'view' } }
      : j
  );
  if (server.bucket?.runId) {
    if (!server.review) return shown;
    const allowed = new Set(shown.map((j) => j.id));
    return mergeReview(shown, server.review).filter((j) => allowed.has(j.id));
  }
  return server.review ? mergeReview(shown, server.review) : shown;
}

function mergeQuestions(server: ReturnType<typeof emptyServer>): FormQuestion[] {
  const byId = new Map([...server.answeredQuestions, ...server.pendingQuestions].map((q) => [q.id, q]));
  return [...byId.values()];
}

function computeShownToday(data: StoreData, prevData: StoreData | null, prevShown: TodaySummary | null): TodaySummary {
  if (data.connectionMode !== 'live') return data.rawTodaySummary;
  if (
    prevData &&
    prevShown &&
    prevData.connectionMode === 'live' &&
    prevData.rawTodaySummary === data.rawTodaySummary &&
    prevData.jobs === data.jobs &&
    prevData.recruiterReplies === data.recruiterReplies
  ) {
    return prevShown;
  }
  const today = new Date().toDateString();
  const isToday = (iso: string) => (iso ? new Date(iso).toDateString() === today : false);
  const found = data.jobs.filter((j) => isToday(j.discovered_at));
  const next: TodaySummary = {
    ...data.rawTodaySummary,
    replies_today: data.recruiterReplies.filter((r) => isToday(r.received_at)).length,
    strong_matches_today: found.filter((j) => j.score >= 70).length,
    avg_match_score: found.length ? found.reduce((sum, j) => sum + j.score, 0) / found.length : 0,
  };
  return prevShown && shallowEqual(prevShown, next) ? prevShown : next;
}

type StoreActions = Pick<
  AppMockStoreValue,
  | 'pairWithServer'
  | 'switchToDemoMode'
  | 'switchToLiveMode'
  | 'syncNow'
  | 'setAdapterMode'
  | 'disconnect'
  | 'reloadTools'
  | 'loadJobsBucket'
  | 'refreshAdditions'
  | 'setSimulateRollbackOnToggle'
  | 'clearErrorBanner'
  | 'toggleSelectJob'
  | 'selectMultipleJobs'
  | 'clearSelectedJobs'
  | 'dismissPendingAttentionDock'
  | 'dismissRunPill'
  | 'restoreRunPill'
  | 'isPillHiddenForRun'
  | 'openReceipt'
  | 'confirmReceipt'
  | 'closeReceipt'
  | 'showUndoToast'
  | 'triggerUndo'
  | 'dismissUndoToast'
  | 'openCommandPalette'
  | 'closeCommandPalette'
  | 'toggleCommandPalette'
  | 'toggleRule'
  | 'toggleNaukriAlerts'
  | 'skipJob'
  | 'skipAttention'
  | 'ignoreReply'
  | 'deleteQuestion'
  | 'answerFormQuestion'
  | 'addCustomQuestion'
  | 'saveReplyDraft'
  | 'sendReplyConfirmed'
  | 'saveGuidedAnswers'
  | 'saveProfileYaml'
  | 'markReviewJob'
  | 'resolveAttentionValue'
  | 'toggleAutomationDryRun'
  | 'setAutopilotStopped'
  | 'updateWhatsAppSettings'
  | 'toggleAlarm'
  | 'addAlarm'
  | 'deleteAlarm'
  | 'markSecretConfigured'
  | 'deleteDocument'
  | 'suppressContact'
  | 'unlinkPlatform'
  | 'unlinkWhatsApp'
  | 'cancelRun'
  | 'decideUnsureMessage'
  | 'retryOutageJobs'
  | 'rotateNtfyTopic'
  | 'loadRunDetail'
  | 'getJobById'
  | 'getRunDetail'
  | 'getReplyById'
  | 'getToolByName'
>;

function buildSnapshot(
  data: StoreData,
  actions: StoreActions,
  prevData: StoreData | null,
  prevSnapshot: AppMockStoreValue | null
): AppMockStoreValue {
  const live = data.connectionMode === 'live';
  const openAttentionCount = data.attentionItems.reduce((c, a) => c + (a.status === 'open' ? 1 : 0), 0);

  const pendingReviewCount =
    live && data.reviewTotal !== null
      ? data.reviewTotal
      : data.jobs.reduce((c, j) => c + (j.need ? 1 : 0), 0);

  const unreadRepliesCount = data.recruiterReplies.reduce((c, r) => c + (r.status === 'pending_review' ? 1 : 0), 0);

  const needsYouCount =
    openAttentionCount +
    data.waitingDecisions.unsure_messages.length +
    data.waitingDecisions.outage_jobs.length;

  const activeRun = data.queueSnapshot.running[0] ?? null;
  let liveRun: LiveRunState | null = null;
  if (live) {
    liveRun = data.liveRunState;
  } else if (activeRun && data.adapterMode !== 'empty' && data.adapterMode !== 'error') {
    const isStale = data.adapterMode === 'stale';
    liveRun = {
      runId: activeRun.run_id,
      title: activeRun.title,
      done: activeRun.done,
      total: activeRun.total,
      isLive: !isStale && activeRun.status === 'running',
      lastSeenAt: formatClockTime(isStale ? new Date(Date.now() - 4 * 60_000) : activeRun.updated_at),
      canStop: activeRun.can_stop,
      dryRun: activeRun.dry_run,
      waitingOnOwner: openAttentionCount > 0,
    };
    if (prevSnapshot?.liveRun && shallowEqual(prevSnapshot.liveRun, liveRun)) {
      liveRun = prevSnapshot.liveRun;
    }
  }

  let activeDockMode: DockMode = 'idle';
  if (data.selectedJobIds.length > 0) activeDockMode = 'multi-select-jobs';
  else if (openAttentionCount > 0 && !data.pendingAttentionDockDismissed) activeDockMode = 'pending-attention';
  else if (liveRun) activeDockMode = 'active-run';

  const todaySummary = computeShownToday(data, prevData, prevSnapshot?.todaySummary ?? null);

  return {
    ...actions,
    liveApi: live ? data.liveApi : null,
    connectionMode: data.connectionMode,
    booting: data.booting,
    hasSavedServer: data.hasSavedServer,
    adapterMode: data.adapterMode,
    lastSyncedAt: data.lastSyncedAt,
    paired: data.paired,
    serverUrl: data.serverUrl,
    attentionSync: live ? data.attentionSync : 'ok',
    toolsError: data.toolsError,
    jobsPage: data.jobsPage,
    jobTotals: data.jobTotals,
    simulateRollbackOnToggle: data.simulateRollbackOnToggle,
    lastErrorBanner: data.lastErrorBanner,
    jobs: data.jobs,
    applications: data.applications,
    autoAnswerTasks: data.autoAnswerTasks,
    tools: data.tools,
    profile: data.profile,
    guidedQuestions: data.guidedQuestions,
    resumeMeta: data.resumeMeta,
    atsResult: data.atsResult,
    documents: data.documents,
    secrets: data.secrets,
    accountsOverview: data.accountsOverview,
    siteAccounts: data.siteAccounts,
    recruiterReplies: data.recruiterReplies,
    hrContacts: data.hrContacts,
    whatsAppStatus: data.whatsAppStatus,
    naukriAlerts: data.naukriAlerts,
    notificationStatus: data.notificationStatus,
    alarms: data.alarms,
    schedulerStatus: data.schedulerStatus,
    runs: data.runs,
    runDetails: data.runDetails,
    queueSnapshot: data.queueSnapshot,
    automationStatus: data.automationStatus,
    pausedServices: data.pausedServices,
    todaySummary,
    attentionItems: data.attentionItems,
    formQuestions: data.formQuestions,
    waitingDecisions: data.waitingDecisions,
    formLayouts: data.formLayouts,
    analyticsFunnel: data.analyticsFunnel,
    conversionReport: data.conversionReport,
    answerSourcesReport: data.answerSourcesReport,
    selectedJobIds: data.selectedJobIds,
    pendingAttentionDockDismissed: data.pendingAttentionDockDismissed,
    activeDockMode,
    liveRun,
    dismissedRunIds: data.dismissedRunIds,
    activeReceipt: data.activeReceipt,
    receiptStatus: data.receiptStatus,
    receiptResult: data.receiptResult,
    receiptIdempotencyKey: data.receiptIdempotencyKey,
    undoToast: data.undoToast,
    screenReaderEnabled: data.screenReaderEnabled,
    commandPaletteOpen: data.commandPaletteOpen,
    needsYouCount,
    pendingReviewCount,
    unreadRepliesCount,
  };
}

export function AppMockStoreProvider({ children }: { children: React.ReactNode }) {
  const dataRef = useRef<StoreData | null>(null);
  if (!dataRef.current) dataRef.current = initialData();

  const clientRef = useRef<ApiClient | null>(null);
  const runNoticeRef = useRef(new RunNoticeTracker());
  const skippedWaitsRef = useRef(new Set<number>());
  const skippedJobsRef = useRef(new Set<number>());
  const authRefusedRef = useRef(false);
  const pairingRef = useRef(0);
  const serverRef = useRef(emptyServer());
  const dryDefaultRef = useRef(false);
  const receiptInFlightRef = useRef(false);
  const undoTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingUndoCommitRef = useRef<(() => void) | null>(null);
  const confirmedModeRef = useRef('');
  const syncLiveRef = useRef<() => Promise<void>>(async () => {});
  const flushRef = useRef<() => Promise<void>>(async () => {});
  const resetPollCacheRef = useRef<() => void>(() => {});
  const statusTtlTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const storeRef = useRef<StoreBox | null>(null);

  const commitData = useRef((updater: (prev: StoreData) => StoreData) => {
    const prev = dataRef.current!;
    const next = updater(prev);
    if (Object.is(prev, next)) return;
    dataRef.current = next;
    const prevSnap = storeRef.current?.getSnapshot() ?? null;
    const nextSnap = buildSnapshot(next, actionsRef.current!, prev, prevSnap);
    storeRef.current?.setSnapshot(nextSnap);

    // Keep the 90s freshness timer in sync when hub_status timestamp moves.
    if (
      prev.connectionMode !== next.connectionMode ||
      prev.automationStatus.last_seen_at !== next.automationStatus.last_seen_at ||
      prev.automationStatus.state !== next.automationStatus.state
    ) {
      if (statusTtlTimerRef.current) {
        clearTimeout(statusTtlTimerRef.current);
        statusTtlTimerRef.current = null;
      }
      if (
        next.connectionMode === 'live' &&
        next.automationStatus.state !== 'Status unavailable' &&
        next.automationStatus.last_seen_at
      ) {
        const left = Date.parse(next.automationStatus.last_seen_at) + STATUS_TTL_MS - Date.now();
        statusTtlTimerRef.current = setTimeout(() => {
          statusTtlTimerRef.current = null;
          commitData((cur) => {
            if (cur.connectionMode !== 'live') return cur;
            return {
              ...cur,
              automationStatus: { ...EMPTY_AUTOMATION, last_seen_at: cur.automationStatus.last_seen_at },
              schedulerStatus: { ...cur.schedulerStatus, thread_running: false },
            };
          });
        }, Math.max(0, left));
      }
    }
  }).current;

  const actionsRef = useRef<StoreActions | null>(null);
  const [liveApiState, setLiveApiState] = React.useState<Endpoints | null>(null);

  if (!actionsRef.current) {
    const flushUndoTimer = () => {
      if (undoTimerRef.current) {
        clearTimeout(undoTimerRef.current);
        undoTimerRef.current = null;
      }
    };

    const settlePendingUndo = (send: boolean) => {
      flushUndoTimer();
      const commit = pendingUndoCommitRef.current;
      pendingUndoCommitRef.current = null;
      if (send) commit?.();
      commitData((prev) => (prev.undoToast ? { ...prev, undoToast: null } : prev));
    };

    const closeClient = () => {
      clientRef.current?.dispose();
      clientRef.current = null;
      resetLiveSyncCache();
      setLiveApiState(null);
      commitData((prev) => (prev.liveApi ? { ...prev, liveApi: null } : prev));
    };

    const resetSlices = (mode: ConnectionMode) => {
      serverRef.current = emptyServer();
      skippedJobsRef.current.clear();
      skippedWaitsRef.current.clear();
      dryDefaultRef.current = false;
      commitData((prev) => resetDataForMode(prev, mode));
    };

    const enterLive = async (credentials: { baseUrl: string; token: string }) => {
      closeClient();
      await cacheStore.open(credentials.baseUrl);
      const client = new ApiClient({
        ...credentials,
        onAuthRefused: (error) => {
          authRefusedRef.current = true;
          resetLiveSyncCache();
          resetPollCacheRef.current();
          serverRef.current = emptyServer();
          skippedJobsRef.current.clear();
          skippedWaitsRef.current.clear();
          dryDefaultRef.current = false;
          commitData((prev) => ({
            ...resetDataForMode(prev, 'live'),
            lastErrorBanner: error.lockedOut
              ? 'The server locked this address after too many failed sign-ins. Try again later.'
              : 'The server refused the access token. Pair again.',
          }));
        },
      });
      clientRef.current = client;
      authRefusedRef.current = false;
      runNoticeRef.current.hide(false);
      const endpoints = createEndpoints(client);
      serverRef.current = emptyServer();
      skippedJobsRef.current.clear();
      skippedWaitsRef.current.clear();
      dryDefaultRef.current = false;
      commitData((prev) => ({
        ...resetDataForMode(prev, 'live'),
        simulateRollbackOnToggle: false,
        connectionMode: 'live',
        adapterMode: 'content',
        serverUrl: credentials.baseUrl,
        paired: true,
        hasSavedServer: true,
        liveApi: endpoints,
      }));
      setLiveApiState(endpoints);
    };

    const sendLive = (action: QueuedAction, rollback?: () => void) => {
      if (!clientRef.current) return;
      offlineQueue
        .enqueue(action, rollback)
        .then(() => flushRef.current())
        .catch(() => {
          rollback?.();
          commitData((prev) => ({ ...prev, lastErrorBanner: 'Could not save that change on this phone.' }));
        });
    };

    const serverDo = async (work: (endpoints: Endpoints) => Promise<unknown>): Promise<boolean> => {
      try {
        const api = dataRef.current!.liveApi;
        if (!api) throw new ApiError('network', 'Not connected to your server. Nothing was sent.');
        commitData((prev) => (prev.lastErrorBanner ? { ...prev, lastErrorBanner: null } : prev));
        ensureDone(await work(api));
        void syncLiveRef.current().catch(() => {});
        return true;
      } catch (error) {
        commitData((prev) => ({ ...prev, lastErrorBanner: errorText(error) }));
        return false;
      }
    };

    const either =
      <A extends unknown[]>(demo: (...args: A) => void, server: (api: Endpoints, ...args: A) => Promise<unknown>) =>
      (...args: A): boolean | Promise<boolean> => {
        if (dataRef.current!.connectionMode === 'live') {
          return serverDo((endpoints) => server(endpoints, ...args));
        }
        demo(...args);
        return true;
      };

    const showUndoToast = (options: ShowUndoToastOptions) => {
      flushUndoTimer();
      if (pendingUndoCommitRef.current) {
        const prevCommit = pendingUndoCommitRef.current;
        pendingUndoCommitRef.current = null;
        prevCommit();
      }
      const durationMs = options.durationMs ?? durations.undoToastMs;
      const stays = dataRef.current!.screenReaderEnabled;
      const id = `undo-${Date.now()}`;
      pendingUndoCommitRef.current = options.onCommit ?? null;

      commitData((prev) => ({
        ...prev,
        undoToast: {
          id,
          message: options.message,
          actionLabel: options.actionLabel ?? 'Undo',
          durationMs,
          stays,
          createdAt: Date.now(),
          onUndo: options.onUndo,
          onCommit: options.onCommit,
        },
      }));

      if (!stays) {
        undoTimerRef.current = setTimeout(() => {
          undoTimerRef.current = null;
          if (pendingUndoCommitRef.current) {
            const commit = pendingUndoCommitRef.current;
            pendingUndoCommitRef.current = null;
            commit();
          }
          commitData((prev) => (prev.undoToast?.id === id ? { ...prev, undoToast: null } : prev));
        }, durationMs);
      }
    };

    const loadJobsBucket = async (
      key: string,
      statuses: string[],
      more = false,
      options?: LoadJobsBucketOptions
    ) => {
      const endpoints = dataRef.current!.liveApi;
      if (!endpoints) return;
      const server = serverRef.current;
      const sort: JobSort = options?.sort ?? (server.bucket?.key === key ? server.bucket.sort : 'newest');
      const rawPrevRunId = server.bucket?.key === key ? server.bucket.runId : undefined;
      const hasRunIdOpt = Boolean(options && Object.prototype.hasOwnProperty.call(options, 'runId'));
      const runId = hasRunIdOpt ? (options!.runId ? options!.runId : undefined) : rawPrevRunId;
      const same =
        server.bucket?.key === key &&
        server.bucket.sort === sort &&
        server.bucket.runId === runId;
      const bucket = { key, statuses, sort, runId };
      server.bucket = bucket;

      // Refresh only the affected page instead of looping through every loaded page.
      const offset = more && same ? server.pagedJobs.length : 0;
      commitData((prev) => ({
        ...prev,
        jobsPage: {
          key,
          hasMore: same ? Boolean(prev.jobsPage?.hasMore) : false,
          loading: true,
          nextOffset: offset,
          total: same ? prev.jobsPage?.total : undefined,
          sort,
          runId,
        },
      }));

      try {
        const reply = await endpoints.listJobs({
          ...(statuses.length > 0 ? { statuses } : {}),
          ...(runId ? { run_id: runId } : {}),
          sort,
          limit: BUCKET_PAGE,
          offset,
        });
        if (serverRef.current !== server || server.bucket !== bucket) return;
        const page = listOf(reply, 'jobs', 'items').map(mapJob);
        const meta = mapListJobsMeta(reply);
        const nextOffset = offset + page.length;
        server.pagedJobs = more && same ? [...server.pagedJobs, ...page] : page;
        const nextJobs = mergeJobsWithSkipped(server, skippedJobsRef.current);
        commitData((prev) => {
          const nextTotals: JobBucketTotals = runId
            ? { ...prev.jobTotals, [key]: meta.total }
            : { ...prev.jobTotals, ...meta.counts, [key]: meta.total };
          return {
            ...prev,
            jobs: nextJobs,
            jobTotals: sameNumberMap(prev.jobTotals, nextTotals) ? prev.jobTotals : nextTotals,
            jobsPage: {
              key,
              hasMore: meta.hasMore && page.length > 0,
              loading: false,
              nextOffset,
              total: meta.total,
              sort,
              runId,
            },
          };
        });
      } catch (error) {
        if (serverRef.current !== server || server.bucket !== bucket) return;
        commitData((prev) => ({
          ...prev,
          jobsPage: { key, hasMore: true, loading: false, nextOffset: offset, sort, runId },
          lastErrorBanner: errorText(error),
        }));
      }
    };

    const refreshAdditions = async () => {
      const endpoints = dataRef.current!.liveApi;
      if (!endpoints) return;
      await hydrateAdditions(endpoints, (answer) => {
        if (dataRef.current!.liveApi !== endpoints) return;
        applyAnswersBatchRef.current?.([answer]);
      });
    };

    const confirmLive = async (spec: IrreversibleActionSpec) => {
      const cur = dataRef.current!;
      const dryRun = isDryRun(cur.automationStatus);
      const { result, data } = cur.liveApi
        ? await routeReceipt(cur.liveApi, spec, cur.receiptIdempotencyKey ?? undefined, {
            dryRun,
            profileVersion: cur.profile.version,
            alarmIds: cur.alarms.map((a) => a.id),
            outageJobIds: cur.waitingDecisions.outage_jobs.map((j) => j.job_id),
            latestTaskId: (jobId) => cur.jobs.find((j) => j.id === jobId)?.latest_task_id,
          })
        : {
            result: {
              status: 'failed' as const,
              title: 'Not connected',
              message: 'Not connected to your server. Nothing was sent.',
              ctaLabel: 'Close',
            },
            data: undefined,
          };
      commitData((prev) => {
        const next: StoreData = { ...prev, receiptStatus: result.status, receiptResult: result };
        if (result.status !== 'failed' && spec.id.startsWith('apply_to_jobs:')) {
          const skipped = new Set(launchSummary(data).skipped.map((s) => s.jobId));
          next.selectedJobIds = prev.selectedJobIds.filter((id) => skipped.has(id));
        }
        return next;
      });
      spec.onSettled?.(result, data);
      if (result.status !== 'failed') void syncLiveRef.current().catch(() => {});
    };

    actionsRef.current = {
      pairWithServer: async (url, token) => {
        const baseUrl = normalizeBaseUrl(url);
        const secret = token.trim();
        if (!isValidToken(secret)) throw new Error(`The token needs at least ${MIN_TOKEN_LENGTH} characters.`);
        const attempt = pairingRef.current;
        const probe = new ApiClient({ baseUrl, token: secret });
        const probeApi = createEndpoints(probe);
        try {
          const health = await probeApi.health();
          if (health?.ok !== true) throw new Error('That address answered, but it is not a healthy NextRole server.');
          await probeApi.listTools();
        } finally {
          probe.dispose();
        }
        if (pairingRef.current !== attempt) throw new Error('Pairing was cancelled. Nothing was changed.');
        settlePendingUndo(false);
        closeClient();
        await cacheStore.wipe();
        idempotencyStore.clear();
        offlineQueue.clear();
        const saved = await saveCredentials(baseUrl, secret);
        await enterLive(saved);
      },

      switchToDemoMode: () => {
        pairingRef.current += 1;
        authRefusedRef.current = false;
        settlePendingUndo(true);
        closeClient();
        runNoticeRef.current.hide(false);
        serverRef.current = emptyServer();
        skippedJobsRef.current.clear();
        skippedWaitsRef.current.clear();
        dryDefaultRef.current = false;
        commitData((prev) => ({
          ...resetDataForMode(prev, 'demo'),
          connectionMode: 'demo',
          serverUrl: DEMO_SERVER_URL,
          adapterMode: 'content',
          lastSyncedAt: new Date().toISOString(),
          paired: true,
        }));
      },

      switchToLiveMode: async () => {
        const saved = await loadCredentials().catch(() => null);
        if (!saved) return false;
        settlePendingUndo(false);
        await enterLive(saved);
        return true;
      },

      syncNow: async () => {
        if (dataRef.current!.connectionMode !== 'live') {
          commitData((prev) => ({ ...prev, lastSyncedAt: new Date().toISOString() }));
          return;
        }
        clientRef.current?.askAgain();
        commitData((prev) => (prev.lastErrorBanner ? { ...prev, lastErrorBanner: null } : prev));
        await syncLiveRef.current();
      },

      setAdapterMode: (adapterMode) => commitData((prev) => ({ ...prev, adapterMode })),

      disconnect: async () => {
        settlePendingUndo(false);
        closeClient();
        await cacheStore.wipe();
        idempotencyStore.clear();
        offlineQueue.clear();
        resetSlices('demo');
        commitData((prev) => ({
          ...prev,
          connectionMode: 'demo',
          commandPaletteOpen: false,
          serverUrl: DEMO_SERVER_URL,
        }));
        runNoticeRef.current.hide(true);
        await clearSecureStore();
        commitData((prev) => ({ ...prev, hasSavedServer: false, paired: false }));
      },

      reloadTools: async () => {
        const api = dataRef.current!.liveApi;
        if (!api) {
          commitData((prev) => ({ ...prev, adapterMode: 'content' }));
          return;
        }
        clientRef.current?.askAgain();
        commitData((prev) => (prev.toolsError ? { ...prev, toolsError: null } : prev));
        try {
          const reply = await api.listTools();
          if (dataRef.current!.liveApi !== api) return;
          commitData((prev) => ({
            ...prev,
            tools: listOf(reply, 'tools').map(mapTool),
            adapterMode: 'content',
          }));
        } catch (error) {
          commitData((prev) => ({ ...prev, toolsError: errorText(error) }));
        }
      },

      loadJobsBucket,
      refreshAdditions,

      setSimulateRollbackOnToggle: (simulateRollbackOnToggle) =>
        commitData((prev) => ({ ...prev, simulateRollbackOnToggle })),

      clearErrorBanner: () => commitData((prev) => (prev.lastErrorBanner ? { ...prev, lastErrorBanner: null } : prev)),

      toggleSelectJob: (jobId) =>
        commitData((prev) => ({
          ...prev,
          selectedJobIds: prev.selectedJobIds.includes(jobId)
            ? prev.selectedJobIds.filter((id) => id !== jobId)
            : [...prev.selectedJobIds, jobId],
        })),

      selectMultipleJobs: (jobIds) => commitData((prev) => ({ ...prev, selectedJobIds: Array.from(new Set(jobIds)) })),
      clearSelectedJobs: () =>
        commitData((prev) => (prev.selectedJobIds.length ? { ...prev, selectedJobIds: [] } : prev)),

      dismissPendingAttentionDock: () =>
        commitData((prev) => (prev.pendingAttentionDockDismissed ? prev : { ...prev, pendingAttentionDockDismissed: true })),

      dismissRunPill: (runId) => {
        runNoticeRef.current.swipe(runId);
        commitData((prev) =>
          prev.dismissedRunIds.includes(runId) ? prev : { ...prev, dismissedRunIds: [...prev.dismissedRunIds, runId] }
        );
      },

      restoreRunPill: (runId) => {
        runNoticeRef.current.restore(runId);
        commitData((prev) => ({
          ...prev,
          dismissedRunIds: prev.dismissedRunIds.filter((id) => id !== runId),
        }));
      },

      isPillHiddenForRun: (runId) => dataRef.current!.dismissedRunIds.includes(runId),

      openReceipt: (spec) => {
        const cur = dataRef.current!;
        confirmedModeRef.current = receiptModeKey(cur.connectionMode, cur.automationStatus);
        commitData((prev) => ({
          ...prev,
          activeReceipt: spec,
          receiptStatus: 'idle',
          receiptResult: null,
          receiptIdempotencyKey: generateIdempotencyKey(),
        }));
      },

      confirmReceipt: async () => {
        const cur = dataRef.current!;
        const activeReceipt = cur.activeReceipt;
        if (!activeReceipt || receiptInFlightRef.current) return;
        const currentModeKey = receiptModeKey(cur.connectionMode, cur.automationStatus);
        if (confirmedModeRef.current !== currentModeKey) {
          const result: ReceiptResultPayload = {
            status: 'failed',
            title: 'Mode changed. Nothing was sent',
            message: 'Practice or live mode changed after this was opened. Close it and review the action again.',
            ctaLabel: 'Close',
          };
          commitData((prev) => ({ ...prev, receiptStatus: result.status, receiptResult: result }));
          activeReceipt.onSettled?.(result);
          return;
        }
        receiptInFlightRef.current = true;
        commitData((prev) => ({ ...prev, receiptStatus: 'sending', receiptResult: null }));

        try {
          if (cur.connectionMode === 'live' && activeReceipt.id !== 'disconnect') {
            await confirmLive(activeReceipt);
            return;
          }
          await new Promise<void>((resolve) => setTimeout(resolve, RECEIPT_SIMULATION_MS));
          const custom = activeReceipt.onConfirm ? await activeReceipt.onConfirm() : undefined;
          if (custom) {
            commitData((prev) => ({ ...prev, receiptStatus: custom.status, receiptResult: custom }));
            return;
          }
          const simOutcome = activeReceipt.simulateOutcome ?? 'verified';
          if (simOutcome === 'queued') {
            commitData((prev) => ({
              ...prev,
              receiptStatus: 'queued',
              receiptResult: {
                status: 'queued',
                title: 'Queued — waiting for proof',
                message: 'Launched on the hub. Submission counts only after server confirmation.',
                runId: activeReceipt.launchRunId ?? prev.runs[0]?.run_id,
                ctaLabel: 'Track progress',
              },
            }));
          } else if (simOutcome === 'uncertain') {
            commitData((prev) => ({
              ...prev,
              receiptStatus: 'uncertain',
              receiptResult: {
                status: 'uncertain',
                title: 'Status unknown',
                message: 'May or may not have been sent. Check Sent mail or run history before retrying.',
                ctaLabel: 'Close',
              },
            }));
          } else if (simOutcome === 'failed') {
            commitData((prev) => ({
              ...prev,
              receiptStatus: 'failed',
              receiptResult: {
                status: 'failed',
                title: 'Action not completed',
                message: 'Server returned HTTP 422: required safety precondition not satisfied.',
                ctaLabel: 'Close',
              },
            }));
          } else {
            commitData((prev) => ({
              ...prev,
              receiptStatus: 'verified',
              receiptResult: {
                status: 'verified',
                title: activeReceipt.verifiedTitle,
                message: 'Confirmed by server response.',
                ctaLabel: 'Done',
              },
            }));
          }
        } catch {
          commitData((prev) => ({
            ...prev,
            receiptStatus: 'failed',
            receiptResult: {
              status: 'failed',
              title: 'Action not completed',
              message: 'Something went wrong on this phone.',
              ctaLabel: 'Close',
            },
          }));
        } finally {
          receiptInFlightRef.current = false;
        }
      },

      closeReceipt: () => {
        if (dataRef.current!.receiptStatus === 'sending') return;
        commitData((prev) => ({
          ...prev,
          activeReceipt: null,
          receiptStatus: 'idle',
          receiptResult: null,
          receiptIdempotencyKey: null,
        }));
      },

      showUndoToast,

      triggerUndo: () => {
        flushUndoTimer();
        pendingUndoCommitRef.current = null;
        const current = dataRef.current!.undoToast;
        commitData((prev) => (prev.undoToast ? { ...prev, undoToast: null } : prev));
        current?.onUndo();
      },

      dismissUndoToast: () => {
        flushUndoTimer();
        if (pendingUndoCommitRef.current) {
          const commit = pendingUndoCommitRef.current;
          pendingUndoCommitRef.current = null;
          commit();
        }
        commitData((prev) => (prev.undoToast ? { ...prev, undoToast: null } : prev));
      },

      openCommandPalette: () =>
        commitData((prev) => (prev.commandPaletteOpen ? prev : { ...prev, commandPaletteOpen: true })),
      closeCommandPalette: () =>
        commitData((prev) => (prev.commandPaletteOpen ? { ...prev, commandPaletteOpen: false } : prev)),
      toggleCommandPalette: () =>
        commitData((prev) => ({ ...prev, commandPaletteOpen: !prev.commandPaletteOpen })),

      toggleRule: (key, value) => {
        const cur = dataRef.current!;
        const prevValue = cur.profile.answer_rules[key];
        const live = cur.connectionMode === 'live';
        commitData((prev) => ({
          ...prev,
          profile: { ...prev.profile, answer_rules: { ...prev.profile.answer_rules, [key]: value } },
        }));

        if (cur.simulateRollbackOnToggle && !live) {
          setTimeout(() => {
            if (dataRef.current!.connectionMode === 'live') return;
            commitData((prev) => ({
              ...prev,
              profile: { ...prev.profile, answer_rules: { ...prev.profile.answer_rules, [key]: prevValue } },
              lastErrorBanner: 'Could not save standing rule. Reverted to previous value.',
            }));
          }, 400);
          return;
        }

        const rollback = () =>
          commitData((prev) => ({
            ...prev,
            profile: { ...prev.profile, answer_rules: { ...prev.profile.answer_rules, [key]: prevValue } },
          }));
        sendLive({ name: 'standingRule', key, value }, rollback);

        showUndoToast({
          message: 'Standing rule updated.',
          onUndo: () => {
            rollback();
            sendLive({ name: 'standingRule', key, value: prevValue ?? null });
          },
        });
      },

      toggleNaukriAlerts: (enabled) => {
        const cur = dataRef.current!;
        const prevEnabled = cur.naukriAlerts.enabled;
        const live = cur.connectionMode === 'live';
        commitData((prev) => ({ ...prev, naukriAlerts: { ...prev.naukriAlerts, enabled } }));

        if (cur.simulateRollbackOnToggle && !live) {
          setTimeout(() => {
            if (dataRef.current!.connectionMode === 'live') return;
            commitData((prev) => ({
              ...prev,
              naukriAlerts: { ...prev.naukriAlerts, enabled: prevEnabled },
              lastErrorBanner: 'Could not update Naukri alert sync. Reverted switch.',
            }));
          }, 400);
          return;
        }

        const rollback = () =>
          commitData((prev) => ({ ...prev, naukriAlerts: { ...prev.naukriAlerts, enabled: prevEnabled } }));
        sendLive({ name: 'naukriAlerts', enabled }, rollback);

        showUndoToast({
          message: enabled ? 'Naukri alert sync turned on.' : 'Naukri alert sync turned off.',
          onUndo: () => {
            rollback();
            sendLive({ name: 'naukriAlerts', enabled: prevEnabled });
          },
        });
      },

      skipJob: (jobId) => {
        const target = dataRef.current!.jobs.find((j) => j.id === jobId);
        if (!target || target.status === 'running' || target.status === 'queued') return;
        skippedJobsRef.current.add(jobId);
        commitData((prev) => ({
          ...prev,
          jobs: prev.jobs.map((j) =>
            j.id === jobId
              ? { ...j, status: 'skip', need: undefined, display: { state: 'skipped', label: 'Skipped', action: 'view' } }
              : j
          ),
          selectedJobIds: prev.selectedJobIds.filter((id) => id !== jobId),
        }));
        const rollback = () => {
          skippedJobsRef.current.delete(jobId);
          commitData((prev) => ({
            ...prev,
            jobs: prev.jobs.map((j) => (j.id === jobId ? target : j)),
          }));
        };
        showUndoToast({
          message: `Skipped ${target.company}.`,
          onUndo: rollback,
          onCommit: () => sendLive({ name: 'skipJob', jobId }, rollback),
        });
      },

      skipAttention: (attentionId) => {
        const target = dataRef.current!.attentionItems.find((a) => a.id === attentionId);
        if (!target) return;
        skippedWaitsRef.current.add(attentionId);
        commitData((prev) => ({
          ...prev,
          attentionItems: prev.attentionItems.filter((a) => a.id !== attentionId),
        }));
        const rollback = () => {
          skippedWaitsRef.current.delete(attentionId);
          commitData((prev) => ({
            ...prev,
            attentionItems: prev.attentionItems.some((a) => a.id === attentionId)
              ? prev.attentionItems
              : [target, ...prev.attentionItems],
          }));
        };
        showUndoToast({
          message: `Skipped ${target.kind === 'otp' ? 'code prompt' : target.site}.`,
          onUndo: rollback,
          onCommit: () => sendLive({ name: 'skipAttention', attentionId }, rollback),
        });
      },

      ignoreReply: (replyId) => {
        const target = dataRef.current!.recruiterReplies.find((r) => r.id === replyId);
        if (!target || target.status === 'sending' || target.status === 'send_uncertain') return;
        const prevStatus = target.status;
        commitData((prev) => ({
          ...prev,
          recruiterReplies: prev.recruiterReplies.map((r) => (r.id === replyId ? { ...r, status: 'ignored' } : r)),
        }));
        const rollback = () =>
          commitData((prev) => ({
            ...prev,
            recruiterReplies: prev.recruiterReplies.map((r) => (r.id === replyId ? { ...r, status: prevStatus } : r)),
          }));
        showUndoToast({
          message: `Ignored reply from ${target.from_name}.`,
          onUndo: rollback,
          onCommit: () => sendLive({ name: 'ignoreReply', replyId }, rollback),
        });
      },

      deleteQuestion: (questionId) => {
        const target = dataRef.current!.formQuestions.find((q) => q.id === questionId);
        if (!target) return;
        commitData((prev) => ({
          ...prev,
          formQuestions: prev.formQuestions.filter((q) => q.id !== questionId),
        }));
        const rollback = () =>
          commitData((prev) => ({
            ...prev,
            formQuestions: prev.formQuestions.some((q) => q.id === questionId)
              ? prev.formQuestions
              : [target, ...prev.formQuestions],
          }));
        showUndoToast({
          message: 'Form question deleted.',
          onUndo: rollback,
          onCommit: () => sendLive({ name: 'deleteQuestion', questionId }, rollback),
        });
      },

      answerFormQuestion: either(
        (id: number, answer: string) => {
          const trimmed = answer.trim();
          if (!trimmed) return;
          commitData((prev) => ({
            ...prev,
            formQuestions: prev.formQuestions.map((q) =>
              q.id === id
                ? { ...q, answer: trimmed, status: 'answered', source: 'owner', updated_at: new Date().toISOString() }
                : q
            ),
          }));
        },
        async (endpoints, id: number, answer: string) => {
          const reply = await endpoints.answerFormQuestion(id, answer.trim());
          if (reply?.declined) throw new ApiError('refused', 'Suggestion declined. The question is still open.');
          if (reply?.saved !== true) throw new ApiError('refused', 'The server did not save this answer.');
        }
      ),

      addCustomQuestion: either(
        (question: string, answer: string) => {
          const newItem: FormQuestion = {
            id: Date.now() % 1_000_000,
            live: false,
            question: question.trim(),
            answer: answer.trim(),
            source: 'owner',
            max_chars: 1000,
            updated_at: new Date().toISOString(),
            status: 'answered',
          };
          commitData((prev) => ({ ...prev, formQuestions: [newItem, ...prev.formQuestions] }));
        },
        (endpoints, question: string, answer: string) =>
          endpoints.addCustomAnswer(question.trim(), answer.trim())
      ),

      saveReplyDraft: either(
        (id: number, draft: string) =>
          commitData((prev) => ({
            ...prev,
            recruiterReplies: prev.recruiterReplies.map((r) =>
              r.id === id && r.status === 'pending_review' ? { ...r, draft } : r
            ),
          })),
        async (endpoints, id: number, draft: string) => {
          ensureDone(await endpoints.saveReplyDraft(id, draft));
          commitData((prev) => ({
            ...prev,
            recruiterReplies: prev.recruiterReplies.map((r) =>
              r.id === id && r.status === 'pending_review' ? { ...r, draft } : r
            ),
          }));
        }
      ),

      sendReplyConfirmed: (id) => {
        if (dataRef.current!.connectionMode === 'live') return;
        commitData((prev) => ({
          ...prev,
          recruiterReplies: prev.recruiterReplies.map((r) => (r.id === id ? { ...r, status: 'sent' } : r)),
        }));
      },

      saveGuidedAnswers: either(
        (answers: Record<string, string>) =>
          commitData((prev) => ({
            ...prev,
            guidedQuestions: prev.guidedQuestions.map((q) =>
              Object.prototype.hasOwnProperty.call(answers, q.key) ? { ...q, current_value: answers[q.key] } : q
            ),
            profile: { ...prev.profile, version: `v-${Date.now()}` },
          })),
        async () => {
          throw new ApiError('refused', 'Preview your answers on the server before saving them.');
        }
      ),

      saveProfileYaml: either(
        (yaml: string, masterPrompt?: string) =>
          commitData((prev) => ({
            ...prev,
            profile: {
              ...prev.profile,
              yaml,
              master_prompt: masterPrompt ?? prev.profile.master_prompt,
              version: `v-${Date.now()}`,
            },
          })),
        (endpoints, yaml: string, masterPrompt?: string) =>
          masterPrompt === undefined
            ? endpoints.putProfile(yaml, dataRef.current!.profile.version || undefined)
            : endpoints.patchProfile(
                { applicant: { master_prompt: masterPrompt } },
                dataRef.current!.profile.version || undefined
              )
      ),

      markReviewJob: either(
        (jobId: number, action: ReviewActionType) =>
          commitData((prev) => ({
            ...prev,
            jobs: prev.jobs.map((j) => {
              if (j.id !== jobId) return j;
              if (action === 'mark_applied') {
                return {
                  ...j,
                  status: 'applied',
                  need: undefined,
                  submission_confirmed: true,
                  display: { state: 'applied', label: 'Applied', action: 'view' },
                  undo: { action: 'applied', at: new Date().toISOString(), label: 'Undo mark applied' },
                };
              }
              if (action === 'not_applied') {
                return {
                  ...j,
                  status: 'scored',
                  need: undefined,
                  submission_confirmed: false,
                  display: { state: 'ready', label: 'Ready to apply', action: 'apply' },
                  undo: { action: 'not_sent', at: new Date().toISOString(), label: 'Undo mark not sent' },
                };
              }
              if (action === 'not_this_mail') return { ...j, maybe_receipt: undefined };
              if (action === 'undo') {
                return {
                  ...j,
                  status: 'scored',
                  need: 'check_sent',
                  undo: undefined,
                  display: { state: 'check_sent', label: 'Check if sent', action: 'confirm_sent' },
                };
              }
              return j;
            }),
          })),
        async (endpoints, jobId: number, action: ReviewActionType) => {
          const task = dataRef.current!.jobs.find((j) => j.id === jobId)?.latest_task_id;
          const reply = await endpoints.reviewAction({
            action,
            job_ids: [jobId],
            ...(task ? { task_ids: { [String(jobId)]: task } } : {}),
          });
          if (!reply?.done?.includes(jobId)) {
            throw new ApiError('refused', reply?.skipped?.[0]?.reason ?? 'The server did not change this job.');
          }
          serverRef.current.review = null;
        }
      ),

      resolveAttentionValue: either(
        (id: number, _value: string) =>
          commitData((prev) => ({ ...prev, attentionItems: prev.attentionItems.filter((a) => a.id !== id) })),
        async (endpoints, id: number, value: string) => {
          const reply = asObj(
            await endpoints.callTool('attention_resolve', {
              id,
              ...(value === 'done' ? { status: 'done' } : { value }),
            })
          );
          if (reply.invalid || reply.closed === false) {
            throw new ApiError(
              'refused',
              typeof reply.message === 'string' ? reply.message : 'The server did not close this request.'
            );
          }
          commitData((prev) => ({ ...prev, attentionItems: prev.attentionItems.filter((a) => a.id !== id) }));
        }
      ),

      toggleAutomationDryRun: either(
        (dryRun: boolean) =>
          commitData((prev) => ({
            ...prev,
            automationStatus: { ...prev.automationStatus, dry_run: dryRun },
            profile: { ...prev.profile, safety: { ...prev.profile.safety, dry_run_default: dryRun } },
          })),
        async (endpoints, dryRun: boolean) => {
          ensureDone(
            await endpoints.patchProfile(
              { safety: { dry_run_default: dryRun } },
              dataRef.current!.profile.version || undefined
            )
          );
          commitData((prev) => ({ ...prev, automationStatus: { ...prev.automationStatus, dry_run: dryRun } }));
        }
      ),

      setAutopilotStopped: either(
        (stopped: boolean) =>
          commitData((prev) => ({
            ...prev,
            automationStatus: {
              ...prev.automationStatus,
              autopilot_stopped: stopped,
              state: stopped ? 'Paused' : 'Running',
            },
          })),
        (endpoints, stopped: boolean) => endpoints.callTool('autopilot_stop', { on: stopped })
      ),

      updateWhatsAppSettings: either(
        (patch: Partial<WhatsAppSettings>) =>
          commitData((prev) => ({
            ...prev,
            whatsAppStatus: { ...prev.whatsAppStatus, settings: { ...prev.whatsAppStatus.settings, ...patch } },
          })),
        (endpoints, patch: Partial<WhatsAppSettings>) =>
          endpoints.callTool('whatsapp_settings', {
            ...patch,
            ...(patch.delay_sec === undefined ? {} : { delay_sec: [patch.delay_sec, patch.delay_sec] }),
          })
      ),

      toggleAlarm: either(
        (id: string, enabled: boolean) =>
          commitData((prev) => ({
            ...prev,
            alarms: prev.alarms.map((a) => (a.id === id ? { ...a, enabled } : a)),
          })),
        (endpoints, id: string, enabled: boolean) => endpoints.callTool('alarm_set', { id, enabled })
      ),

      addAlarm: either(
        (alarm: Alarm) => commitData((prev) => ({ ...prev, alarms: [alarm, ...prev.alarms] })),
        (endpoints, alarm: Alarm) => saveAlarm(endpoints, alarm, dataRef.current!.alarms.map((a) => a.id))
      ),

      deleteAlarm: either(
        (id: string) => commitData((prev) => ({ ...prev, alarms: prev.alarms.filter((a) => a.id !== id) })),
        (endpoints, id: string) => endpoints.callTool('alarm_delete', { id })
      ),

      markSecretConfigured: either(
        (name: SecretName, _value?: string) =>
          commitData((prev) => ({
            ...prev,
            secrets: prev.secrets.map((s) =>
              s.name === name
                ? {
                    ...s,
                    configured: true,
                    cooldown_until: undefined,
                    cooldown_reason: undefined,
                    updated_at: new Date().toISOString(),
                  }
                : s
            ),
          })),
        async (endpoints, name: SecretName, value?: string) => {
          if (!value) throw new ApiError('refused', 'Enter the new value first. Nothing was changed.');
          return endpoints.putSecret(name, value);
        }
      ),

      deleteDocument: either(
        (docType: string) =>
          commitData((prev) => ({
            ...prev,
            documents: prev.documents.map((d) =>
              d.doc_type === docType
                ? {
                    ...d,
                    uploaded: false,
                    filename: undefined,
                    bytes: undefined,
                    mime: undefined,
                    uploaded_at: undefined,
                  }
                : d
            ),
          })),
        (endpoints, docType: string) => endpoints.deleteDocument(docType)
      ),

      suppressContact: either(
        (emailOrDomain: string) => {
          const lower = emailOrDomain.trim().toLowerCase();
          commitData((prev) => ({
            ...prev,
            hrContacts: prev.hrContacts.map((c) =>
              c.email.toLowerCase() === lower || c.email.toLowerCase().endsWith(`@${lower}`)
                ? { ...c, status: 'suppressed' }
                : c
            ),
          }));
        },
        (endpoints, target: string) => endpoints.callTool('suppress_contact', { email_or_domain: target })
      ),

      unlinkPlatform: either(
        (platform: 'linkedin' | 'naukri' | 'indeed') =>
          commitData((prev) => ({
            ...prev,
            accountsOverview: {
              ...prev.accountsOverview,
              platforms: { ...prev.accountsOverview.platforms, [platform]: false },
            },
          })),
        (endpoints, platform: 'linkedin' | 'naukri' | 'indeed') => endpoints.callTool('unlink_platform', { platform })
      ),

      unlinkWhatsApp: either(
        () =>
          commitData((prev) => ({
            ...prev,
            whatsAppStatus: { ...prev.whatsAppStatus, linked: false, account_label: undefined },
          })),
        (endpoints) => endpoints.callTool('whatsapp_unlink')
      ),

      cancelRun: either(
        (runId: string) =>
          commitData((prev) => ({
            ...prev,
            runs: prev.runs.map((r) => (r.run_id === runId ? { ...r, status: 'cancelled', can_stop: false } : r)),
            queueSnapshot: {
              ...prev.queueSnapshot,
              running: prev.queueSnapshot.running.filter((r) => r.run_id !== runId),
              queued: prev.queueSnapshot.queued.filter((r) => r.run_id !== runId),
            },
          })),
        (endpoints, runId: string) => endpoints.callTool('cancel_run', { run_id: runId })
      ),

      decideUnsureMessage: either(
        (id: string, _sent: boolean) =>
          commitData((prev) => ({
            ...prev,
            waitingDecisions: {
              ...prev.waitingDecisions,
              unsure_messages: prev.waitingDecisions.unsure_messages.filter((m) => m.id !== id),
            },
          })),
        (endpoints, id: string, sent: boolean) => decideMessage(endpoints, id, sent)
      ),

      retryOutageJobs: either(
        (includeMaybeSent: boolean) =>
          commitData((prev) => ({
            ...prev,
            waitingDecisions: {
              ...prev.waitingDecisions,
              outage_jobs: prev.waitingDecisions.outage_jobs.filter((j) => (includeMaybeSent ? false : j.maybe_sent)),
            },
          })),
        (endpoints, includeMaybeSent: boolean) =>
          retryOutage(
            endpoints,
            includeMaybeSent,
            dataRef.current!.waitingDecisions.outage_jobs.map((j) => j.job_id)
          )
      ),

      rotateNtfyTopic: either(
        () =>
          commitData((prev) => ({
            ...prev,
            notificationStatus: {
              ...prev.notificationStatus,
              ntfy: {
                ...prev.notificationStatus.ntfy,
                topic_hint: `nr-asha-•••${Math.floor(1000 + Math.random() * 9000)}`,
              },
            },
          })),
        (endpoints) => endpoints.setupNtfy(true)
      ),

      loadRunDetail: (runId) => {
        const api = dataRef.current!.liveApi;
        if (!api) return;
        api
          .run(runId)
          .then((reply) => {
            if (clientRef.current) {
              commitData((prev) => ({
                ...prev,
                runDetails: { ...prev.runDetails, [runId]: mapRunDetail(reply) },
              }));
            }
          })
          .catch((error) => commitData((prev) => ({ ...prev, lastErrorBanner: errorText(error) })));
      },

      getJobById: (id) => dataRef.current!.jobs.find((j) => j.id === id),

      getRunDetail: (runId) => {
        const cur = dataRef.current!;
        if (cur.runDetails[runId]) return cur.runDetails[runId];
        const summary = cur.runs.find((r) => r.run_id === runId);
        if (!summary) return undefined;
        return {
          ...summary,
          logs:
            cur.connectionMode === 'live'
              ? []
              : [`[${formatClockTime(summary.started_at)}] INFO  ${summary.run_id} (${summary.tool})`],
          application_outcomes: [],
        };
      },

      getReplyById: (id) => dataRef.current!.recruiterReplies.find((r) => r.id === id),
      getToolByName: (name) => dataRef.current!.tools.find((t) => t.name === name),
    };
  }

  if (!storeRef.current) {
    storeRef.current = createStoreBox(buildSnapshot(dataRef.current, actionsRef.current, null, null));
  }

  const applyAnswersBatchRef = useRef<((answers: HydratedAnswer[]) => void) | null>(null);
  applyAnswersBatchRef.current = (answers: HydratedAnswer[]) => {
    if (answers.length === 0) return;
    const server = serverRef.current;
    let bucketToRefresh: { key: string; statuses: string[]; sort: JobSort; runId?: string } | null = null;

    commitData((prev) => {
      let next: StoreData = prev;
      let latestSyncedMs = 0;

      const ensureNext = () => {
        if (next === prev) next = { ...prev };
        return next;
      };

      const applyAlarms = () => {
        const alarms = listOf(server.alarms, 'alarms').map((a) => mapAlarm(a, dryDefaultRef.current));
        const nextFire = alarms.flatMap((a) => (a.enabled && a.next_run_at ? [a.next_run_at] : [])).sort()[0];
        const draft = ensureNext();
        draft.alarms = alarms;
        draft.schedulerStatus = {
          ...draft.schedulerStatus,
          active_alarms: alarms.filter((a) => a.enabled).length,
          next_fire_at: nextFire,
        };
      };

      for (const { kind, known } of answers) {
        if (authRefusedRef.current && !known.current) {
          if (known.failed) ensureNext().lastErrorBanner = known.failed.message;
          continue;
        }
        if (known.current && authRefusedRef.current) {
          authRefusedRef.current = false;
          resetLiveSyncCache();
          resetPollCacheRef.current();
        }
        if (kind === 'tools') ensureNext().toolsError = known.failed?.message ?? null;
        if (known.failed) {
          ensureNext().lastErrorBanner = known.failed.message;
          if (known.value === undefined) continue;
        } else if (known.current) {
          latestSyncedMs = Math.max(latestSyncedMs, known.at ?? Date.now());
        }

        const value = known.value;
        switch (kind) {
          case 'jobs': {
            server.firstJobs = listOf(value, 'jobs', 'items').map(mapJob);
            const meta = mapListJobsMeta(value);
            const draft = ensureNext();
            draft.jobs = mergeJobsWithSkipped(server, skippedJobsRef.current);
            const nextTotals: JobBucketTotals = { ...draft.jobTotals, ...meta.counts, '': meta.total };
            if (!sameNumberMap(draft.jobTotals, nextTotals)) draft.jobTotals = nextTotals;
            if (!known.current) break;
            if (server.bucket) {
              bucketToRefresh = server.bucket;
            } else {
              draft.jobsPage = {
                key: '',
                hasMore: meta.hasMore,
                loading: false,
                nextOffset: server.firstJobs.length,
                total: meta.total,
                sort: 'newest',
              };
            }
            break;
          }
          case 'review': {
            server.review = value;
            const draft = ensureNext();
            draft.jobs = server.bucket?.runId
              ? mergeJobsWithSkipped(server, skippedJobsRef.current)
              : mergeReview(draft.jobs, value);
            draft.reviewTotal = computeReviewTotal(value);
            break;
          }
          case 'replies':
            ensureNext().recruiterReplies = listOf(value, 'replies').map(mapReply);
            break;
          case 'contacts':
            ensureNext().hrContacts = listOf(value, 'contacts', 'items').map(mapContact);
            break;
          case 'questions':
            server.pendingQuestions = listOf(value, 'questions').map(mapQuestion);
            ensureNext().formQuestions = mergeQuestions(server);
            break;
          case 'answerVault':
            server.answeredQuestions = listOf(value, 'questions').map(mapQuestion);
            ensureNext().formQuestions = mergeQuestions(server);
            break;
          case 'tools':
            ensureNext().tools = listOf(value, 'tools').map(mapTool);
            break;
          case 'decisions':
            ensureNext().waitingDecisions = mapDecisions(value);
            break;
          case 'today': {
            const today = asObj(value);
            const draft = ensureNext();
            draft.rawTodaySummary = {
              ...draft.rawTodaySummary,
              applications_today: Number(today.applications_count) || 0,
              emails_today: Number(today.emails_count) || 0,
            };
            break;
          }
          case 'todayNumbers': {
            if (!known.current) break;
            const hub = asObj(value);
            const today = asObj(hub.today);
            const caps = asObj(today.caps);
            const autopilot = asObj(hub.autopilot);
            const scheduler = asObj(hub.scheduler);
            const runs = asObj(hub.runs);
            const cap = (v: unknown) => (v === null || v === undefined ? null : Number(v));
            const running = Array.isArray(runs.running) ? runs.running.map(String) : [];
            dryDefaultRef.current = hub.dry_run_default === true;
            const draft = ensureNext();
            draft.rawTodaySummary = {
              ...draft.rawTodaySummary,
              applications_today: Number(today.applications) || 0,
              emails_today: Number(today.emails_sent) || 0,
              applications_limit: cap(caps.applications),
              emails_limit: cap(caps.emails),
            };
            draft.schedulerStatus = {
              ...draft.schedulerStatus,
              thread_running: scheduler.thread_running === true,
              max_parallel: Number(runs.max_parallel) || 0,
            };
            draft.automationStatus = {
              state: autopilot.stopped
                ? 'Paused'
                : running.some((id) => id.startsWith('autopilot'))
                  ? 'Running'
                  : scheduler.thread_running === false
                    ? 'Scheduler offline'
                    : listOf(scheduler, 'alarms').some((a) => a.enabled !== false)
                      ? 'Scheduled'
                      : 'Idle',
              dry_run: hub.dry_run_default !== false,
              real_actions_allowed: hub.real_actions_allowed === true,
              autopilot_stopped: autopilot.stopped === true,
              scheduler_thread_running: scheduler.thread_running === true,
              last_seen_at: new Date().toISOString(),
            };
            draft.pausedServices = mapPausedServices(hub);
            if (server.alarms) applyAlarms();
            break;
          }
          case 'tracker':
            server.tracker = value;
            ensureNext().analyticsFunnel = mapFunnel(server.funnel, value);
            break;
          case 'funnel':
            server.funnel = value;
            ensureNext().analyticsFunnel = mapFunnel(value, server.tracker);
            break;
          case 'profile':
            ensureNext().profile = mapProfile(value, server.additions, server.promptAdditions);
            break;
          case 'additions': {
            const mappedObjects = mapAdditionObjects(value);
            server.promptAdditions = mappedObjects;
            server.additions = mappedObjects.map((a) => (a.question ? `${a.question}: ${a.answer}` : a.answer));
            const draft = ensureNext();
            draft.profile = {
              ...draft.profile,
              master_prompt_additions: server.additions,
              prompt_additions: mappedObjects,
            };
            break;
          }
          case 'guided':
            ensureNext().guidedQuestions = listOf(value, 'questions').map(mapGuidedQuestion);
            break;
          case 'layouts':
            ensureNext().formLayouts = listOf(value, 'layouts').map(mapFormLayout);
            break;
          case 'conversion':
            ensureNext().conversionReport = mapConversion(value);
            break;
          case 'answerSources':
            ensureNext().answerSourcesReport = mapAnswerSources(value);
            break;
          case 'resume':
            ensureNext().resumeMeta = mapResume(value);
            break;
          case 'documents':
            ensureNext().documents = listOf(value, 'documents').map(mapDocument);
            break;
          case 'accounts':
            ensureNext().accountsOverview = mapAccounts(value);
            break;
          case 'siteAccounts':
            ensureNext().siteAccounts = listOf(value, 'accounts').map(mapSiteAccount);
            break;
          case 'secrets':
            ensureNext().secrets = mapSecrets(value);
            break;
          case 'naukriAlerts':
            ensureNext().naukriAlerts = mapNaukriAlerts(value);
            break;
          case 'notifications':
            ensureNext().notificationStatus = mapNotifications(value);
            break;
          case 'whatsapp': {
            const draft = ensureNext();
            draft.whatsAppStatus = { ...mapWhatsApp(value), contacts: draft.whatsAppStatus.contacts };
            break;
          }
          case 'whatsappContacts': {
            const draft = ensureNext();
            draft.whatsAppStatus = { ...draft.whatsAppStatus, contacts: mapWhatsAppContacts(value) };
            break;
          }
          case 'alarms':
            server.alarms = value;
            applyAlarms();
            break;
        }
      }

      // Single lastSyncedAt update per sync batch instead of 28 separate renders!
      if (latestSyncedMs > 0) {
        ensureNext().lastSyncedAt = new Date(latestSyncedMs).toISOString();
      }
      return next;
    });

    if (bucketToRefresh) {
      const b = bucketToRefresh as { key: string; statuses: string[]; sort: JobSort; runId?: string };
      void actionsRef.current?.loadJobsBucket(b.key, b.statuses, false, { sort: b.sort, runId: b.runId });
    }
  };

  const onAnswer = useRef((answer: HydratedAnswer) => applyAnswersBatchRef.current?.([answer])).current;
  const onAnswerBatch = useRef((answers: HydratedAnswer[]) => applyAnswersBatchRef.current?.(answers)).current;

  const onRuns = useRef(({ queue, runs: recent, attention, attentionUpdated }: RunsSnapshot) => {
    const details = recent.map(mapRun);
    const full = (raw: Record<string, unknown>, status: 'running' | 'queued') => {
      const basic = mapRun({ ...raw, state: status });
      return details.find((r) => r.run_id === basic.run_id) ?? basic;
    };
    const running = (queue?.running ?? []).map((r) => full(r, 'running'));
    const queued = (queue?.queued ?? []).map((r) => full(r, 'queued'));
    const waits = attentionUpdated === false ? null : listOf(attention, 'requests', 'items', 'attention').map(mapAttention);
    const openWaits = waits
      ? waits.some((w) => w.status === 'open')
      : dataRef.current!.attentionItems.some((w) => w.status === 'open');
    const first = running[0];
    runNoticeRef.current.heard(
      first
        ? {
            runId: first.run_id,
            title: first.title,
            done: first.done,
            total: first.total,
            canStop: first.can_stop,
            dryRun: first.dry_run,
            waitingOnOwner: openWaits,
          }
        : null
    );
    const nextLiveRun = runNoticeRef.current.view();
    commitData((prev) => ({
      ...prev,
      attentionSync: 'ok',
      runs: details,
      queueSnapshot: { running, queued, max_parallel: queue?.max_parallel ?? 0 },
      attentionItems: waits ? waits.filter((w) => !skippedWaitsRef.current.has(w.id)) : prev.attentionItems,
      liveRunState: nextLiveRun,
      lastSyncedAt: new Date().toISOString(),
    }));
  }).current;

  const onMissedPoll = useRef(() => {
    runNoticeRef.current.missed();
    const nextLiveRun = runNoticeRef.current.view();
    commitData((prev) => ({
      ...prev,
      attentionSync: prev.attentionSync === 'ok' ? prev.attentionSync : 'failed',
      liveRunState: nextLiveRun,
    }));
  }).current;

  const onQueueRefused = useRef((_item: unknown, message: string) => {
    commitData((prev) => ({ ...prev, lastErrorBanner: message }));
  }).current;

  const onHubStatusHeartbeat = useRef((at: number) => {
    commitData((prev) => {
      if (prev.connectionMode !== 'live' || prev.automationStatus.state === 'Status unavailable') return prev;
      return {
        ...prev,
        automationStatus: { ...prev.automationStatus, last_seen_at: new Date(at).toISOString() },
      };
    });
  }).current;

  const { flush, syncNow: syncLive, resetPollCache } = useLiveSync({
    api: liveApiState,
    onAnswer,
    onAnswerBatch,
    onHubStatusHeartbeat,
    onRuns,
    onMissedPoll,
    onRefused: onQueueRefused,
  });
  flushRef.current = flush;
  syncLiveRef.current = syncLive;
  resetPollCacheRef.current = resetPollCache;

  useEffect(() => {
    if (liveApiState) void registerFcmToken(liveApiState);
  }, [liveApiState]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const saved = await loadCredentials();
        if (!active) return;
        if (saved) {
          await actionsRef.current!.switchToLiveMode();
        } else {
          await cacheStore.wipe();
        }
      } catch {
        if (active) {
          commitData((prev) => ({
            ...prev,
            lastErrorBanner: 'Could not read the saved server. Pair again or choose Demo Mode.',
          }));
        }
      } finally {
        if (active) commitData((prev) => ({ ...prev, booting: false }));
      }
    })();
    return () => {
      active = false;
    };
  }, [commitData]);

  useEffect(() => {
    let active = true;
    AccessibilityInfo.isScreenReaderEnabled()
      .then((enabled) => {
        if (active) commitData((prev) => (prev.screenReaderEnabled === enabled ? prev : { ...prev, screenReaderEnabled: enabled }));
      })
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener('screenReaderChanged', (enabled) => {
      commitData((prev) => (prev.screenReaderEnabled === enabled ? prev : { ...prev, screenReaderEnabled: enabled }));
    });
    return () => {
      active = false;
      sub.remove();
    };
  }, [commitData]);

  // Flush pending withUndo commit immediately if app backgrounds (SPEC.md Sec 7.2)
  useEffect(() => {
    const sub = AppState.addEventListener('change', (nextState) => {
      if (nextState === 'background' || nextState === 'inactive') {
        if (undoTimerRef.current) {
          clearTimeout(undoTimerRef.current);
          undoTimerRef.current = null;
        }
        if (pendingUndoCommitRef.current) {
          const commit = pendingUndoCommitRef.current;
          pendingUndoCommitRef.current = null;
          commit();
          commitData((prev) => (prev.undoToast ? { ...prev, undoToast: null } : prev));
        }
      }
    });
    return () => sub.remove();
  }, [commitData]);

  useEffect(() => {
    return () => {
      if (undoTimerRef.current) clearTimeout(undoTimerRef.current);
      if (statusTtlTimerRef.current) clearTimeout(statusTtlTimerRef.current);
    };
  }, []);

  // Constant Context value: never triggers Context broadcast storms across 71+ subscribers.
  const storeBox = useMemo(() => storeRef.current!, []);
  return <AppStoreContext.Provider value={storeBox}>{children}</AppStoreContext.Provider>;
}

/** Subscribes to a selected slice of the store via useSyncExternalStore. */
export function useStoreSelector<T>(
  selector: (state: AppMockStoreValue) => T,
  isEqual: (a: T, b: T) => boolean = Object.is
): T {
  const store = useContext(AppStoreContext);
  if (!store) {
    throw new Error('useStoreSelector must be used within an AppMockStoreProvider');
  }
  const cacheRef = useRef<{
    hasValue: boolean;
    state: AppMockStoreValue;
    selector: (state: AppMockStoreValue) => T;
    value: T;
  }>({
    hasValue: false,
    state: store.getSnapshot(),
    selector,
    value: undefined as unknown as T,
  });
  const selectorRef = useRef(selector);
  selectorRef.current = selector;
  const isEqualRef = useRef(isEqual);
  isEqualRef.current = isEqual;

  const getSelectedRef = useRef<(() => T) | null>(null);
  if (!getSelectedRef.current) {
    getSelectedRef.current = () => {
      const state = store.getSnapshot();
      const cache = cacheRef.current;
      const activeSelector = selectorRef.current;
      if (cache.hasValue && Object.is(cache.state, state) && Object.is(cache.selector, activeSelector)) {
        return cache.value;
      }
      const next = activeSelector(state);
      if (cache.hasValue && isEqualRef.current(cache.value, next)) {
        cache.state = state;
        cache.selector = activeSelector;
        return cache.value;
      }
      cache.hasValue = true;
      cache.state = state;
      cache.selector = activeSelector;
      cache.value = next;
      return next;
    };
  }

  return useSyncExternalStore(store.subscribe, getSelectedRef.current, getSelectedRef.current);
}

/** Backwards-compatible full-store hook backed by useSyncExternalStore. */
export function useAppStore(): AppMockStoreValue {
  const store = useContext(AppStoreContext);
  if (!store) {
    throw new Error('useAppStore must be used within an AppMockStoreProvider');
  }
  return useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
}
