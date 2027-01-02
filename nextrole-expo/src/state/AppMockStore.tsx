import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { AccessibilityInfo, AppState } from 'react-native';

import { ApiClient, ApiError } from '@/api/client';
import { createEndpoints, type Endpoints } from '@/api/endpoints';
import {
  asObj,
  mapAccounts,
  mapAdditions,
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
import { listOf, mapAttention, mapContact, mapJob, mapQuestion, mapReply, mapRun } from '@/api/mappers';
import { useLiveSync, type HydratedAnswer, type RunsSnapshot } from '@/api/useLiveSync';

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
  LiveRunState,
  NaukriAlertSettings,
  NotificationStatus,
  PausedService,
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
}

const BUCKET_PAGE = 50;

const DEMO_SERVER_URL = 'https://hub.nextrole.example';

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
  loadJobsBucket: (key: string, statuses: string[], more?: boolean) => Promise<void>;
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
  /** Live mode stores alue; Demo ignores it. */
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

const AppMockStoreContext = createContext<AppMockStoreValue | null>(null);

const RECEIPT_SIMULATION_MS = 650;

/** A server indicator older than this is no longer shown as current. */
const STATUS_TTL_MS = 90_000;

function emptyServer() {
  return {
    review: null as unknown,
    funnel: null as unknown,
    tracker: null as unknown,
    additions: [] as string[],
    alarms: null as unknown,
    firstJobs: [] as Job[],
    /** Extra pages, and the status filter they were asked with. */
    pagedJobs: [] as Job[],
    bucket: null as { key: string; statuses: string[] } | null,
    pendingQuestions: [] as FormQuestion[],
    answeredQuestions: [] as FormQuestion[],
  };
}

export function AppMockStoreProvider({ children }: { children: React.ReactNode }) {
  const [adapterMode, setAdapterMode] = useState<DataAdapterMode>('content');
  const [lastSyncedAt, setLastSyncedAt] = useState<string>(() => new Date().toISOString());
  // Unpaired until a saved server is read or Demo is chosen, so sample data never shows silently.
  const [paired, setPaired] = useState(false);
  const [serverUrl, setServerUrl] = useState(DEMO_SERVER_URL);
  const [connectionMode, setConnectionMode] = useState<ConnectionMode>('demo');
  const [booting, setBooting] = useState(true);
  const [hasSavedServer, setHasSavedServer] = useState(false);
  const [api, setApi] = useState<Endpoints | null>(null);
  const [liveRunState, setLiveRunState] = useState<LiveRunState | null>(null);
  const clientRef = useRef<ApiClient | null>(null);
  const runNoticeRef = useRef(new RunNoticeTracker());
  /** Waits skipped on this phone; a poll during the 6s Undo hold must not bring them back. */
  const skippedWaitsRef = useRef(new Set<number>());
  const live = connectionMode === 'live';
  const [simulateRollbackOnToggle, setSimulateRollbackOnToggle] = useState(false);
  const [lastErrorBanner, setLastErrorBanner] = useState<string | null>(null);
  const [attentionSync, setAttentionSync] = useState<'pending' | 'ok' | 'failed'>('pending');
  const [toolsError, setToolsError] = useState<string | null>(null);
  const [jobsPage, setJobsPage] = useState<JobsPage | null>(null);
  const liveRef = useRef(live);
  liveRef.current = live;
  const apiRef = useRef(api);
  apiRef.current = api;
  /** True from a 401 or lockout until the server answers again; saved copies are ignored meanwhile. */
  const authRefusedRef = useRef(false);
  /** Bumped by choosing Demo, so a pairing still in flight cannot switch back to Live. */
  const pairingRef = useRef(0);
  /** Jobs skipped on this phone; a refresh during the 6s Undo hold must not bring them back. */
  const skippedJobsRef = useRef(new Set<number>());

  // Domain state initialized from Phase 3 mock dataset
  const [jobs, setJobs] = useState<Job[]>(MOCK_JOBS);
  const [applications, setApplications] = useState<Application[]>(MOCK_APPLICATIONS);
  const [autoAnswerTasks, setAutoAnswerTasks] = useState<AutoAnswerTask[]>(MOCK_AUTO_ANSWER_TASKS);
  const [tools, setTools] = useState<Tool[]>(MOCK_TOOLS);
  const [profile, setProfile] = useState<UserProfile>(MOCK_PROFILE);
  const [guidedQuestions, setGuidedQuestions] = useState<GuidedQuestion[]>(MOCK_GUIDED_QUESTIONS);
  const [resumeMeta, setResumeMeta] = useState<ResumeMeta>(MOCK_RESUME);
  const [atsResult, setAtsResult] = useState<AtsResult>(MOCK_ATS_RESULT);
  const [documents, setDocuments] = useState<DocumentItem[]>(MOCK_DOCUMENTS);
  const [secrets, setSecrets] = useState<SecretStatus[]>(MOCK_SECRETS);
  const [accountsOverview, setAccountsOverview] = useState<AccountsOverview>(MOCK_ACCOUNTS);
  const [siteAccounts, setSiteAccounts] = useState<SiteAccount[]>(MOCK_SITE_ACCOUNTS);
  const [recruiterReplies, setRecruiterReplies] = useState<RecruiterReply[]>(MOCK_RECRUITER_REPLIES);
  const [hrContacts, setHrContacts] = useState<HrContact[]>(MOCK_HR_CONTACTS);
  const [whatsAppStatus, setWhatsAppStatus] = useState<WhatsAppStatus>(MOCK_WHATSAPP_STATUS);
  const [naukriAlerts, setNaukriAlerts] = useState<NaukriAlertSettings>(MOCK_NAUKRI_ALERTS);
  const [notificationStatus, setNotificationStatus] = useState<NotificationStatus>(MOCK_NOTIFICATION_STATUS);
  const [alarms, setAlarms] = useState<Alarm[]>(MOCK_ALARMS);
  const [schedulerStatus, setSchedulerStatus] = useState<SchedulerStatus>(MOCK_SCHEDULER_STATUS);
  const [runs, setRuns] = useState<RunSummary[]>(MOCK_RUNS);
  const [runDetails, setRunDetails] = useState<Record<string, RunDetail>>(MOCK_RUN_DETAILS);
  const [queueSnapshot, setQueueSnapshot] = useState<QueueSnapshot>(MOCK_QUEUE_SNAPSHOT);
  const [automationStatus, setAutomationStatus] = useState<AutomationStatus>(MOCK_AUTOMATION_STATUS);
  const [pausedServices, setPausedServices] = useState<PausedService[]>(MOCK_PAUSED_SERVICES);
  const [todaySummary, setTodaySummary] = useState<TodaySummary>(MOCK_TODAY_SUMMARY);
  const [attentionItems, setAttentionItems] = useState<AttentionItem[]>(MOCK_ATTENTION_ITEMS);
  const [formQuestions, setFormQuestions] = useState<FormQuestion[]>(MOCK_FORM_QUESTIONS);
  const [waitingDecisions, setWaitingDecisions] = useState<WaitingDecision>(MOCK_WAITING_DECISIONS);
  const [formLayouts, setFormLayouts] = useState<FormLayout[]>(MOCK_FORM_LAYOUTS);
  const [analyticsFunnel, setAnalyticsFunnel] = useState<AnalyticsFunnel>(MOCK_FUNNEL);
  const [conversionReport, setConversionReport] = useState<ConversionReport>(MOCK_CONVERSION);
  const [answerSourcesReport, setAnswerSourcesReport] = useState<AnswerSourcesReport>(MOCK_ANSWER_SOURCES);

  /** Server answers that other slices are built from; they arrive in any order. */
  const serverRef = useRef(emptyServer());
  const dryDefaultRef = useRef(false);

  // Selection, dock & pill state
  const [selectedJobIds, setSelectedJobIds] = useState<number[]>([]);
  const [pendingAttentionDockDismissed, setPendingAttentionDockDismissed] = useState(false);
  const [dismissedRunIds, setDismissedRunIds] = useState<string[]>([]);

  // Receipt Sheet state
  const [activeReceipt, setActiveReceipt] = useState<IrreversibleActionSpec | null>(null);
  const [receiptStatus, setReceiptStatus] = useState<ReceiptStatus>('idle');
  const [receiptResult, setReceiptResult] = useState<ReceiptResultPayload | null>(null);
  const [receiptIdempotencyKey, setReceiptIdempotencyKey] = useState<string | null>(null);
  const receiptInFlightRef = useRef(false);

  // Undo Toast state (WCAG 2.2.2 TalkBack stays=true)
  const [undoToast, setUndoToast] = useState<UndoToastItem | null>(null);
  const [screenReaderEnabled, setScreenReaderEnabled] = useState(false);
  const undoTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingUndoCommitRef = useRef<(() => void) | null>(null);

  // Command palette
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  useEffect(() => {
    let active = true;
    AccessibilityInfo.isScreenReaderEnabled()
      .then((enabled) => {
        if (active) setScreenReaderEnabled(enabled);
      })
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener('screenReaderChanged', (enabled) => {
      setScreenReaderEnabled(enabled);
    });
    return () => {
      active = false;
      sub.remove();
    };
  }, []);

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
          setUndoToast(null);
        }
      }
    });
    return () => sub.remove();
  }, []);

  useEffect(() => {
    return () => {
      if (undoTimerRef.current) clearTimeout(undoTimerRef.current);
    };
  }, []);

  const clearErrorBanner = useCallback(() => setLastErrorBanner(null), []);

  // ---- Demo / Live connection ----

  /** Demo restores the sample data. Live empties every list so no sample item can pass as real. */
  const resetSlices = useCallback((mode: ConnectionMode) => {
    const demo = mode === 'demo';
    const list = <T,>(sample: T[]): T[] => (demo ? sample : []);
    setJobs(list(MOCK_JOBS));
    setDocuments(list(MOCK_DOCUMENTS));
    setSecrets(list(MOCK_SECRETS));
    setRecruiterReplies(list(MOCK_RECRUITER_REPLIES));
    setHrContacts(list(MOCK_HR_CONTACTS));
    setAlarms(list(MOCK_ALARMS));
    setRuns(list(MOCK_RUNS));
    setAttentionItems(list(MOCK_ATTENTION_ITEMS));
    setFormQuestions(list(MOCK_FORM_QUESTIONS));
    setWaitingDecisions(demo ? MOCK_WAITING_DECISIONS : { unsure_messages: [], outage_jobs: [] });
    setQueueSnapshot(demo ? MOCK_QUEUE_SNAPSHOT : { running: [], queued: [], max_parallel: 0 });
    setGuidedQuestions(list(MOCK_GUIDED_QUESTIONS));
    setProfile(demo ? MOCK_PROFILE : EMPTY_PROFILE);
    setNaukriAlerts(demo ? MOCK_NAUKRI_ALERTS : EMPTY_NAUKRI_ALERTS);
    setWhatsAppStatus(demo ? MOCK_WHATSAPP_STATUS : EMPTY_WHATSAPP);
    setAccountsOverview(demo ? MOCK_ACCOUNTS : EMPTY_ACCOUNTS);
    setNotificationStatus(demo ? MOCK_NOTIFICATION_STATUS : EMPTY_NOTIFICATIONS);
    setAutomationStatus(demo ? MOCK_AUTOMATION_STATUS : EMPTY_AUTOMATION);
    setApplications(list(MOCK_APPLICATIONS));
    setAutoAnswerTasks(list(MOCK_AUTO_ANSWER_TASKS));
    setTools(list(MOCK_TOOLS));
    setResumeMeta(demo ? MOCK_RESUME : EMPTY_RESUME);
    setAtsResult(demo ? MOCK_ATS_RESULT : EMPTY_ATS);
    setSiteAccounts(list(MOCK_SITE_ACCOUNTS));
    setSchedulerStatus(demo ? MOCK_SCHEDULER_STATUS : EMPTY_SCHEDULER);
    setRunDetails(demo ? MOCK_RUN_DETAILS : {});
    setPausedServices(list(MOCK_PAUSED_SERVICES));
    setTodaySummary(demo ? MOCK_TODAY_SUMMARY : EMPTY_TODAY);
    setFormLayouts(list(MOCK_FORM_LAYOUTS));
    setAnalyticsFunnel(demo ? MOCK_FUNNEL : EMPTY_FUNNEL);
    setConversionReport(demo ? MOCK_CONVERSION : EMPTY_CONVERSION);
    setAnswerSourcesReport(demo ? MOCK_ANSWER_SOURCES : EMPTY_ANSWER_SOURCES);
    serverRef.current = emptyServer();
    skippedJobsRef.current.clear();
    setAttentionSync('pending');
    setToolsError(null);
    setJobsPage(null);
    dryDefaultRef.current = false;
    skippedWaitsRef.current.clear();
    setSelectedJobIds([]);
    setDismissedRunIds([]);
    setPendingAttentionDockDismissed(false);
    setLiveRunState(null);
    setLastErrorBanner(null);
  }, []);

  /** Drops a held Undo without sending it (disconnect), or sends it first (mode switch). */
  const settlePendingUndo = useCallback((send: boolean) => {
    if (undoTimerRef.current) {
      clearTimeout(undoTimerRef.current);
      undoTimerRef.current = null;
    }
    const commit = pendingUndoCommitRef.current;
    pendingUndoCommitRef.current = null;
    if (send) commit?.();
    setUndoToast(null);
  }, []);

  const closeClient = useCallback(() => {
    clientRef.current?.dispose();
    clientRef.current = null;
    setApi(null);
  }, []);

  const enterLive = useCallback(
    async (credentials: { baseUrl: string; token: string }) => {
      closeClient();
      await cacheStore.open(credentials.baseUrl);
      const client = new ApiClient({
        ...credentials,
        onAuthRefused: (error) => {
          authRefusedRef.current = true;
          // Saved data must not be shown as current once the server refuses this phone.
          resetSlices('live');
          setLastErrorBanner(
            error.lockedOut
              ? 'The server locked this address after too many failed sign-ins. Try again later.'
              : 'The server refused the access token. Pair again.'
          );
        },
      });
      clientRef.current = client;
      authRefusedRef.current = false;
      setSimulateRollbackOnToggle(false);
      runNoticeRef.current.hide(false);
      resetSlices('live');
      setConnectionMode('live');
      setAdapterMode('content');
      setServerUrl(credentials.baseUrl);
      setPaired(true);
      setHasSavedServer(true);
      setApi(createEndpoints(client));
    },
    [closeClient, resetSlices]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const saved = await loadCredentials();
        if (!active) return;
        if (saved) await enterLive(saved);
        else await cacheStore.wipe(); // finishes a disconnect that was interrupted
      } catch {
        if (active) setLastErrorBanner('Could not read the saved server. Pair again or choose Demo Mode.');
      } finally {
        if (active) setBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [enterLive]);

  const pairWithServer = useCallback(
    async (url: string, token: string) => {
      const baseUrl = normalizeBaseUrl(url);
      const secret = token.trim();
      if (!isValidToken(secret)) throw new Error(`The token needs at least ${MIN_TOKEN_LENGTH} characters.`);
      const attempt = pairingRef.current;
      const probe = new ApiClient({ baseUrl, token: secret });
      const probeApi = createEndpoints(probe);
      try {
        const health = await probeApi.health();
        if (health?.ok !== true) throw new Error('That address answered, but it is not a healthy NextRole server.');
        await probeApi.listTools(); // proves the token
      } finally {
        probe.dispose();
      }
      if (pairingRef.current !== attempt) throw new Error('Pairing was cancelled. Nothing was changed.');
      settlePendingUndo(false);
      closeClient();
      // A new server or token starts from an empty cache.
      await cacheStore.wipe();
      idempotencyStore.clear();
      offlineQueue.clear();
      const saved = await saveCredentials(baseUrl, secret);
      await enterLive(saved);
    },
    [closeClient, enterLive, settlePendingUndo]
  );

  const switchToDemoMode = useCallback(() => {
    pairingRef.current += 1;
    authRefusedRef.current = false;
    settlePendingUndo(true);
    closeClient();
    runNoticeRef.current.hide(false);
    resetSlices('demo');
    setConnectionMode('demo');
    setServerUrl(DEMO_SERVER_URL);
    setAdapterMode('content');
    setLastSyncedAt(new Date().toISOString());
    setPaired(true);
  }, [closeClient, resetSlices, settlePendingUndo]);

  const switchToLiveMode = useCallback(async () => {
    const saved = await loadCredentials().catch(() => null);
    if (!saved) return false;
    settlePendingUndo(false);
    await enterLive(saved);
    return true;
  }, [enterLive, settlePendingUndo]);

  /** SPEC.md Sec 5.5 order. The caller then routes to /(auth)/pair. */
  const disconnect = useCallback(async () => {
    // 1. closing the client and cacheStore.wipe() bump the epoch so late replies and writes are dropped
    settlePendingUndo(false);
    closeClient();
    // 2. cache folder, taps.json and the offline queue
    await cacheStore.wipe();
    idempotencyStore.clear();
    offlineQueue.clear();
    // 3. memory
    resetSlices('demo');
    setConnectionMode('demo');
    setCommandPaletteOpen(false);
    setServerUrl(DEMO_SERVER_URL);
    // 4. run notice
    runNoticeRef.current.hide(true);
    // 5. Keystore
    await clearSecureStore();
    setHasSavedServer(false);
    setPaired(false);
  }, [closeClient, resetSlices, settlePendingUndo]);

  // ---- Live data ----

  /** Job list = first page + extra pages, with review rows on top. */
  const publishJobs = useCallback(() => {
    const server = serverRef.current;
    const seen = new Set(server.firstJobs.map((j) => j.id));
    const all = [...server.firstJobs, ...server.pagedJobs.filter((j) => !seen.has(j.id))];
    const shown = all.map((j): Job =>
      skippedJobsRef.current.has(j.id)
        ? { ...j, status: 'skip', need: undefined, display: { state: 'skipped', label: 'Skipped', action: 'view' } }
        : j
    );
    setJobs(server.review ? mergeReview(shown, server.review) : shown);
  }, []);

  const publishQuestions = useCallback(() => {
    const { pendingQuestions, answeredQuestions } = serverRef.current;
    const byId = new Map([...answeredQuestions, ...pendingQuestions].map((q) => [q.id, q]));
    setFormQuestions([...byId.values()]);
  }, []);

  const loadJobsBucket = useCallback(
    async (key: string, statuses: string[], more = false) => {
      const endpoints = apiRef.current;
      if (!endpoints) return;
      const server = serverRef.current;
      const same = server.bucket?.key === key;
      const bucket = { key, statuses };
      server.bucket = bucket;
      // A refresh reloads as many rows as were showing.
      const wanted = more ? BUCKET_PAGE : Math.max(BUCKET_PAGE, same ? server.pagedJobs.length : 0);
      let offset = more && same ? server.pagedJobs.length : 0;
      const rows: Job[] = [];
      let hasMore = false;
      setJobsPage((prev) => ({ key, hasMore: prev?.key === key && prev.hasMore, loading: true, nextOffset: offset }));
      try {
        do {
          const reply = asObj(
            await endpoints.callTool('list_jobs', { statuses, limit: Math.min(100, wanted - rows.length), offset })
          );
          if (serverRef.current !== server || server.bucket !== bucket) return;
          const page = listOf(reply, 'jobs', 'items').map(mapJob);
          rows.push(...page);
          offset += page.length;
          hasMore = reply.has_more === true && page.length > 0;
        } while (hasMore && rows.length < wanted);
        server.pagedJobs = more && same ? [...server.pagedJobs, ...rows] : rows;
        publishJobs();
        setJobsPage({ key, hasMore, loading: false, nextOffset: offset });
      } catch (error) {
        if (serverRef.current !== server || server.bucket !== bucket) return;
        setJobsPage({ key, hasMore: true, loading: false, nextOffset: offset });
        setLastErrorBanner(errorText(error));
      }
    },
    [publishJobs]
  );

  const onAnswer = useCallback(({ kind, known }: HydratedAnswer) => {
    // A refused phone shows no saved copies until the server answers again.
    if (authRefusedRef.current && !known.current) {
      if (known.failed) setLastErrorBanner(known.failed.message);
      return;
    }
    if (known.current) authRefusedRef.current = false;
    if (kind === 'tools') setToolsError(known.failed?.message ?? null);
    if (known.failed) {
      setLastErrorBanner(known.failed.message);
      if (known.value === undefined) return;
    } else if (known.current) {
      setLastSyncedAt(new Date(known.at ?? Date.now()).toISOString());
    }
    const value = known.value;
    const server = serverRef.current;
    const applyAlarms = () => {
      const alarms = listOf(server.alarms, 'alarms').map((a) => mapAlarm(a, dryDefaultRef.current));
      setAlarms(alarms);
      const next = alarms.flatMap((a) => (a.enabled && a.next_run_at ? [a.next_run_at] : [])).sort()[0];
      setSchedulerStatus((prev) => ({
        ...prev,
        active_alarms: alarms.filter((a) => a.enabled).length,
        next_fire_at: next,
      }));
    };
    switch (kind) {
      case 'jobs': {
        server.firstJobs = listOf(value, 'jobs', 'items').map(mapJob);
        publishJobs();
        if (!known.current) break;
        const bucket = server.bucket;
        if (bucket) void loadJobsBucket(bucket.key, bucket.statuses);
        else {
          const more = asObj(value).has_more === true;
          setJobsPage({ key: '', hasMore: more, loading: false, nextOffset: server.firstJobs.length });
        }
        break;
      }
      case 'review':
        server.review = value;
        setJobs((prev) => mergeReview(prev, value));
        break;
      case 'replies':
        setRecruiterReplies(listOf(value, 'replies').map(mapReply));
        break;
      case 'contacts':
        setHrContacts(listOf(value, 'contacts', 'items').map(mapContact));
        break;
      case 'questions':
        server.pendingQuestions = listOf(value, 'questions').map(mapQuestion);
        publishQuestions();
        break;
      case 'answerVault':
        server.answeredQuestions = listOf(value, 'questions').map(mapQuestion);
        publishQuestions();
        break;
      case 'tools':
        setTools(listOf(value, 'tools').map(mapTool));
        break;
      case 'decisions':
        setWaitingDecisions(mapDecisions(value));
        break;
      case 'today': {
        const today = asObj(value);
        setTodaySummary((prev) => ({
          ...prev,
          applications_today: Number(today.applications_count) || 0,
          emails_today: Number(today.emails_count) || 0,
        }));
        break;
      }
      case 'todayNumbers': {
        // The saved copy is trimmed to counters, so status is read only from a server answer.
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
        setTodaySummary((prev) => ({
          ...prev,
          applications_today: Number(today.applications) || 0,
          emails_today: Number(today.emails_sent) || 0,
          applications_limit: cap(caps.applications),
          emails_limit: cap(caps.emails),
        }));
        setSchedulerStatus((prev) => ({
          ...prev,
          thread_running: scheduler.thread_running === true,
          max_parallel: Number(runs.max_parallel) || 0,
        }));
        setAutomationStatus({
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
        });
        setPausedServices(mapPausedServices(hub));
        if (server.alarms) applyAlarms();
        break;
      }
      case 'tracker':
        server.tracker = value;
        setAnalyticsFunnel(mapFunnel(server.funnel, value));
        break;
      case 'funnel':
        server.funnel = value;
        setAnalyticsFunnel(mapFunnel(value, server.tracker));
        break;
      case 'profile':
        setProfile(mapProfile(value, server.additions));
        break;
      case 'additions':
        server.additions = mapAdditions(value);
        setProfile((prev) => ({ ...prev, master_prompt_additions: server.additions }));
        break;
      case 'guided':
        setGuidedQuestions(listOf(value, 'questions').map(mapGuidedQuestion));
        break;
      case 'layouts':
        setFormLayouts(listOf(value, 'layouts').map(mapFormLayout));
        break;
      case 'conversion':
        setConversionReport(mapConversion(value));
        break;
      case 'answerSources':
        setAnswerSourcesReport(mapAnswerSources(value));
        break;
      case 'resume':
        setResumeMeta(mapResume(value));
        break;
      case 'documents':
        setDocuments(listOf(value, 'documents').map(mapDocument));
        break;
      case 'accounts':
        setAccountsOverview(mapAccounts(value));
        break;
      case 'siteAccounts':
        setSiteAccounts(listOf(value, 'accounts').map(mapSiteAccount));
        break;
      case 'secrets':
        setSecrets(mapSecrets(value));
        break;
      case 'naukriAlerts':
        setNaukriAlerts(mapNaukriAlerts(value));
        break;
      case 'notifications':
        setNotificationStatus(mapNotifications(value));
        break;
      case 'whatsapp':
        setWhatsAppStatus((prev) => ({ ...mapWhatsApp(value), contacts: prev.contacts }));
        break;
      case 'whatsappContacts':
        setWhatsAppStatus((prev) => ({ ...prev, contacts: mapWhatsAppContacts(value) }));
        break;
      case 'alarms':
        server.alarms = value;
        applyAlarms();
        break;
    }
  }, [loadJobsBucket, publishJobs, publishQuestions]);

  const publishRunNotice = useCallback(() => setLiveRunState(runNoticeRef.current.view()), []);

  const onRuns = useCallback(
    ({ queue, runs: recent, attention }: RunsSnapshot) => {
      const details = recent.map(mapRun);
      const full = (raw: Record<string, unknown>, status: 'running' | 'queued') => {
        const basic = mapRun({ ...raw, state: status });
        return details.find((r) => r.run_id === basic.run_id) ?? basic;
      };
      const running = (queue?.running ?? []).map((r) => full(r, 'running'));
      const queued = (queue?.queued ?? []).map((r) => full(r, 'queued'));
      const waits = listOf(attention, 'requests', 'items', 'attention').map(mapAttention);
      setAttentionSync('ok');
      setRuns(details);
      setQueueSnapshot({ running, queued, max_parallel: queue?.max_parallel ?? 0 });
      setAttentionItems(waits.filter((w) => !skippedWaitsRef.current.has(w.id)));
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
              waitingOnOwner: waits.some((w) => w.status === 'open'),
            }
          : null
      );
      publishRunNotice();
      setLastSyncedAt(new Date().toISOString());
    },
    [publishRunNotice]
  );

  const onMissedPoll = useCallback(() => {
    setAttentionSync((prev) => (prev === 'ok' ? prev : 'failed'));
    runNoticeRef.current.missed();
    publishRunNotice(); // the pill switches to "Last seen HH:mm" and expires after 10 minutes
  }, [publishRunNotice]);

  const onQueueRefused = useCallback((_item: unknown, message: string) => setLastErrorBanner(message), []);

  const { flush, syncNow: syncLive } = useLiveSync({
    api,
    onAnswer,
    onRuns,
    onMissedPoll,
    onRefused: onQueueRefused,
  });

  /** One server write outside the receipt sheet: refresh on success, show why on failure. Never queued. */
  const serverDo = useCallback(
    async (work: (endpoints: Endpoints) => Promise<unknown>): Promise<boolean> => {
      try {
        if (!api) throw new ApiError('network', 'Not connected to your server. Nothing was sent.');
        setLastErrorBanner(null);
        ensureDone(await work(api));
        // The write is done; the screen must not wait for the whole refresh.
        void syncLive().catch(() => {});
        return true;
      } catch (error) {
        setLastErrorBanner(errorText(error));
        return false;
      }
    },
    [api, syncLive]
  );

  const loadRunDetail = useCallback(
    (runId: string) => {
      if (!api) return;
      api
        .run(runId)
        .then((reply) => {
          if (clientRef.current) setRunDetails((prev) => ({ ...prev, [runId]: mapRunDetail(reply) }));
        })
        .catch((error) => setLastErrorBanner(errorText(error)));
    },
    [api]
  );

  const syncNow = useCallback(async () => {
    if (!live) {
      setLastSyncedAt(new Date().toISOString());
      return;
    }
    clientRef.current?.askAgain();
    setLastErrorBanner(null);
    await syncLive();
  }, [live, syncLive]);

  useEffect(() => {
    if (api) void registerFcmToken(api);
  }, [api]);

  // Mode, limits of automation and scheduler health stop counting as current after 90 seconds without hub_status.
  useEffect(() => {
    if (!live || automationStatus.state === 'Status unavailable' || !automationStatus.last_seen_at) return;
    const left = Date.parse(automationStatus.last_seen_at) + STATUS_TTL_MS - Date.now();
    const timer = setTimeout(() => {
      setAutomationStatus((prev) => ({ ...EMPTY_AUTOMATION, last_seen_at: prev.last_seen_at }));
      setSchedulerStatus((prev) => ({ ...prev, thread_running: false }));
    }, Math.max(0, left));
    return () => clearTimeout(timer);
  }, [live, automationStatus]);

  const reloadTools = useCallback(async () => {
    if (!api) {
      setAdapterMode('content');
      return;
    }
    clientRef.current?.askAgain();
    setToolsError(null);
    try {
      const reply = await api.listTools();
      if (apiRef.current !== api) return;
      setTools(listOf(reply, 'tools').map(mapTool));
      setAdapterMode('content');
    } catch (error) {
      setToolsError(errorText(error));
    }
  }, [api]);

  /** Queues one reversible change. In Demo mode this does nothing. */
  const sendLive = useCallback(
    (action: QueuedAction, rollback?: () => void) => {
      if (!clientRef.current) return;
      offlineQueue
        .enqueue(action, rollback)
        .then(flush)
        .catch(() => {
          rollback?.();
          setLastErrorBanner('Could not save that change on this phone.');
        });
    },
    [flush]
  );

  const toggleSelectJob = useCallback((jobId: number) => {
    setSelectedJobIds((prev) =>
      prev.includes(jobId) ? prev.filter((id) => id !== jobId) : [...prev, jobId]
    );
  }, []);

  const selectMultipleJobs = useCallback((jobIds: number[]) => {
    setSelectedJobIds(Array.from(new Set(jobIds)));
  }, []);

  const clearSelectedJobs = useCallback(() => setSelectedJobIds([]), []);

  const dismissPendingAttentionDock = useCallback(() => {
    setPendingAttentionDockDismissed(true);
  }, []);

  const dismissRunPill = useCallback((runId: string) => {
    runNoticeRef.current.swipe(runId);
    setDismissedRunIds((prev) => (prev.includes(runId) ? prev : [...prev, runId]));
  }, []);

  const restoreRunPill = useCallback((runId: string) => {
    runNoticeRef.current.restore(runId);
    setDismissedRunIds((prev) => prev.filter((id) => id !== runId));
  }, []);

  const isPillHiddenForRun = useCallback(
    (runId: string) => dismissedRunIds.includes(runId),
    [dismissedRunIds]
  );

  // Undo Toast helpers
  const flushUndoTimer = useCallback(() => {
    if (undoTimerRef.current) {
      clearTimeout(undoTimerRef.current);
      undoTimerRef.current = null;
    }
  }, []);

  const showUndoToast = useCallback(
    (options: ShowUndoToastOptions) => {
      flushUndoTimer();
      // Commit previous pending withUndo before replacing toast
      if (pendingUndoCommitRef.current) {
        const prevCommit = pendingUndoCommitRef.current;
        pendingUndoCommitRef.current = null;
        prevCommit();
      }

      const durationMs = options.durationMs ?? durations.undoToastMs;
      const stays = screenReaderEnabled;
      const id = `undo-${Date.now()}`;
      pendingUndoCommitRef.current = options.onCommit ?? null;

      setUndoToast({
        id,
        message: options.message,
        actionLabel: options.actionLabel ?? 'Undo',
        durationMs,
        stays,
        createdAt: Date.now(),
        onUndo: options.onUndo,
        onCommit: options.onCommit,
      });

      if (!stays) {
        undoTimerRef.current = setTimeout(() => {
          undoTimerRef.current = null;
          if (pendingUndoCommitRef.current) {
            const commit = pendingUndoCommitRef.current;
            pendingUndoCommitRef.current = null;
            commit();
          }
          setUndoToast((cur) => (cur?.id === id ? null : cur));
        }, durationMs);
      }
    },
    [flushUndoTimer, screenReaderEnabled]
  );

  const triggerUndo = useCallback(() => {
    flushUndoTimer();
    pendingUndoCommitRef.current = null;
    setUndoToast((current) => {
      if (current) current.onUndo();
      return null;
    });
  }, [flushUndoTimer]);

  const dismissUndoToast = useCallback(() => {
    flushUndoTimer();
    if (pendingUndoCommitRef.current) {
      const commit = pendingUndoCommitRef.current;
      pendingUndoCommitRef.current = null;
      commit();
    }
    setUndoToast(null);
  }, [flushUndoTimer]);

  // Global HairlineReceiptSheet
  const modeKeyRef = useRef('');
  modeKeyRef.current = receiptModeKey(connectionMode, automationStatus);
  const confirmedModeRef = useRef('');

  const openReceipt = useCallback((spec: IrreversibleActionSpec) => {
    confirmedModeRef.current = modeKeyRef.current;
    setActiveReceipt(spec);
    setReceiptStatus('idle');
    setReceiptResult(null);
    setReceiptIdempotencyKey(generateIdempotencyKey());
  }, []);

  const confirmLive = useCallback(
    async (spec: IrreversibleActionSpec) => {
      const dryRun = isDryRun(automationStatus);
      const { result, data } = api
        ? await routeReceipt(api, spec, receiptIdempotencyKey ?? undefined, {
            dryRun,
            profileVersion: profile.version,
            alarmIds: alarms.map((a) => a.id),
            outageJobIds: waitingDecisions.outage_jobs.map((j) => j.job_id),
            latestTaskId: (jobId) => jobs.find((j) => j.id === jobId)?.latest_task_id,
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
      setReceiptStatus(result.status);
      setReceiptResult(result);
      spec.onSettled?.(result, data);
      if (result.status === 'failed') return;
      if (spec.id.startsWith('apply_to_jobs:')) {
        // Jobs the server did not start stay selected.
        const skipped = new Set(launchSummary(data).skipped.map((s) => s.jobId));
        setSelectedJobIds((prev) => prev.filter((id) => skipped.has(id)));
      }
      void syncLive().catch(() => {});
    },
    [alarms, api, automationStatus, jobs, profile.version, receiptIdempotencyKey, syncLive, waitingDecisions]
  );

  const confirmReceipt = useCallback(async () => {
    if (!activeReceipt || receiptInFlightRef.current) return;
    if (confirmedModeRef.current !== modeKeyRef.current) {
      const result: ReceiptResultPayload = {
        status: 'failed',
        title: 'Mode changed. Nothing was sent',
        message: 'Practice or live mode changed after this was opened. Close it and review the action again.',
        ctaLabel: 'Close',
      };
      setReceiptStatus(result.status);
      setReceiptResult(result);
      activeReceipt.onSettled?.(result);
      return;
    }
    receiptInFlightRef.current = true;
    setReceiptStatus('sending');
    setReceiptResult(null);

    try {
      // Live mode: disconnect is local; everything else reports what the server answered.
      if (live && activeReceipt.id !== 'disconnect') {
        await confirmLive(activeReceipt);
        return;
      }

      await new Promise<void>((resolve) => setTimeout(resolve, RECEIPT_SIMULATION_MS));
      const custom = activeReceipt.onConfirm ? await activeReceipt.onConfirm() : undefined;

      if (custom) {
        setReceiptStatus(custom.status);
        setReceiptResult(custom);
        return;
      }

      const simOutcome = activeReceipt.simulateOutcome ?? 'verified';
      if (simOutcome === 'queued') {
        setReceiptStatus('queued');
        setReceiptResult({
          status: 'queued',
          title: 'Queued — waiting for proof',
          message: 'Launched on the hub. Submission counts only after server confirmation.',
          runId: activeReceipt.launchRunId ?? runs[0]?.run_id,
          ctaLabel: 'Track progress',
        });
      } else if (simOutcome === 'uncertain') {
        setReceiptStatus('uncertain');
        setReceiptResult({
          status: 'uncertain',
          title: 'Status unknown',
          message: 'May or may not have been sent. Check Sent mail or run history before retrying.',
          ctaLabel: 'Close',
        });
      } else if (simOutcome === 'failed') {
        setReceiptStatus('failed');
        setReceiptResult({
          status: 'failed',
          title: 'Action not completed',
          message: 'Server returned HTTP 422: required safety precondition not satisfied.',
          ctaLabel: 'Close',
        });
      } else {
        setReceiptStatus('verified');
        setReceiptResult({
          status: 'verified',
          title: activeReceipt.verifiedTitle,
          message: 'Confirmed by server response.',
          ctaLabel: 'Done',
        });
      }
    } catch {
      setReceiptStatus('failed');
      setReceiptResult({
        status: 'failed',
        title: 'Action not completed',
        message: 'Something went wrong on this phone.',
        ctaLabel: 'Close',
      });
    } finally {
      receiptInFlightRef.current = false;
    }
  }, [activeReceipt, confirmLive, live, runs]);

  const closeReceipt = useCallback(() => {
    if (receiptStatus === 'sending') return; // Lock dismiss while sending
    setActiveReceipt(null);
    setReceiptStatus('idle');
    setReceiptResult(null);
    setReceiptIdempotencyKey(null);
  }, [receiptStatus]);

  // Command Palette
  const openCommandPalette = useCallback(() => setCommandPaletteOpen(true), []);
  const closeCommandPalette = useCallback(() => setCommandPaletteOpen(false), []);
  const toggleCommandPalette = useCallback(() => setCommandPaletteOpen((v) => !v), []);

  // Optimistic atOnce toggles with rollback simulation (SPEC.md Sec 7.2)
  const toggleRule = useCallback(
    (key: AnswerRuleKey, value: AnswerRuleValue) => {
      const prevValue = profile.answer_rules[key];
      setProfile((prev) => ({
        ...prev,
        answer_rules: { ...prev.answer_rules, [key]: value },
      }));

      if (simulateRollbackOnToggle && !live) {
        setTimeout(() => {
          if (liveRef.current) return;
          setProfile((prev) => ({
            ...prev,
            answer_rules: { ...prev.answer_rules, [key]: prevValue },
          }));
          setLastErrorBanner('Could not save standing rule. Reverted to previous value.');
        }, 400);
        return;
      }

      const rollback = () =>
        setProfile((prev) => ({
          ...prev,
          answer_rules: { ...prev.answer_rules, [key]: prevValue },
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
    [live, profile.answer_rules, sendLive, showUndoToast, simulateRollbackOnToggle]
  );

  const toggleNaukriAlerts = useCallback(
    (enabled: boolean) => {
      const prevEnabled = naukriAlerts.enabled;
      setNaukriAlerts((prev) => ({ ...prev, enabled }));

      if (simulateRollbackOnToggle && !live) {
        setTimeout(() => {
          if (liveRef.current) return;
          setNaukriAlerts((prev) => ({ ...prev, enabled: prevEnabled }));
          setLastErrorBanner('Could not update Naukri alert sync. Reverted switch.');
        }, 400);
        return;
      }

      const rollback = () => setNaukriAlerts((prev) => ({ ...prev, enabled: prevEnabled }));
      sendLive({ name: 'naukriAlerts', enabled }, rollback);

      showUndoToast({
        message: enabled ? 'Naukri alert sync turned on.' : 'Naukri alert sync turned off.',
        onUndo: () => {
          rollback();
          sendLive({ name: 'naukriAlerts', enabled: prevEnabled });
        },
      });
    },
    [live, naukriAlerts.enabled, sendLive, showUndoToast, simulateRollbackOnToggle]
  );

  // Reversible withUndo actions (6s hold before committing)
  const skipJob = useCallback(
    (jobId: number) => {
      const target = jobs.find((j) => j.id === jobId);
      if (!target || target.status === 'running' || target.status === 'queued') return;
      const prevJob = target;
      skippedJobsRef.current.add(jobId);
      setJobs((prev) =>
        prev.map((j) =>
          j.id === jobId
            ? {
                ...j,
                status: 'skip',
                need: undefined,
                display: { state: 'skipped', label: 'Skipped', action: 'view' },
              }
            : j
        )
      );
      setSelectedJobIds((prev) => prev.filter((id) => id !== jobId));
      const rollback = () => {
        skippedJobsRef.current.delete(jobId);
        setJobs((prev) => prev.map((j) => (j.id === jobId ? prevJob : j)));
      };
      showUndoToast({
        message: `Skipped ${prevJob.company}.`,
        onUndo: rollback,
        onCommit: () => sendLive({ name: 'skipJob', jobId }, rollback),
      });
    },
    [jobs, sendLive, showUndoToast]
  );

  const skipAttention = useCallback(
    (attentionId: number) => {
      const target = attentionItems.find((a) => a.id === attentionId);
      if (!target) return;
      setAttentionItems((prev) => prev.filter((a) => a.id !== attentionId));
      skippedWaitsRef.current.add(attentionId);
      const rollback = () => {
        skippedWaitsRef.current.delete(attentionId);
        setAttentionItems((prev) => (prev.some((a) => a.id === attentionId) ? prev : [target, ...prev]));
      };
      showUndoToast({
        message: `Skipped ${target.kind === 'otp' ? 'code prompt' : target.site}.`,
        onUndo: rollback,
        onCommit: () => sendLive({ name: 'skipAttention', attentionId }, rollback),
      });
    },
    [attentionItems, sendLive, showUndoToast]
  );

  const ignoreReply = useCallback(
    (replyId: number) => {
      const target = recruiterReplies.find((r) => r.id === replyId);
      if (!target || target.status === 'sending' || target.status === 'send_uncertain') return;
      const prevStatus = target.status;
      setRecruiterReplies((prev) =>
        prev.map((r) => (r.id === replyId ? { ...r, status: 'ignored' } : r))
      );
      const rollback = () =>
        setRecruiterReplies((prev) => prev.map((r) => (r.id === replyId ? { ...r, status: prevStatus } : r)));
      showUndoToast({
        message: `Ignored reply from ${target.from_name}.`,
        onUndo: rollback,
        onCommit: () => sendLive({ name: 'ignoreReply', replyId }, rollback),
      });
    },
    [recruiterReplies, sendLive, showUndoToast]
  );

  const deleteQuestion = useCallback(
    (questionId: number) => {
      const target = formQuestions.find((q) => q.id === questionId);
      if (!target) return;
      setFormQuestions((prev) => prev.filter((q) => q.id !== questionId));
      const rollback = () =>
        setFormQuestions((prev) => (prev.some((q) => q.id === questionId) ? prev : [target, ...prev]));
      showUndoToast({
        message: 'Form question deleted.',
        onUndo: rollback,
        onCommit: () => sendLive({ name: 'deleteQuestion', questionId }, rollback),
      });
    },
    [formQuestions, sendLive, showUndoToast]
  );

  // Server-first / mock domain mutations
  const answerFormQuestion = useCallback((id: number, answer: string) => {
    const trimmed = answer.trim();
    if (!trimmed) return;
    setFormQuestions((prev) =>
      prev.map((q) =>
        q.id === id
          ? {
              ...q,
              answer: trimmed,
              status: 'answered',
              source: 'owner',
              updated_at: new Date().toISOString(),
            }
          : q
      )
    );
  }, []);

  const addCustomQuestion = useCallback((question: string, answer: string) => {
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
    setFormQuestions((prev) => [newItem, ...prev]);
  }, []);

  const saveReplyDraft = useCallback((id: number, draft: string) => {
    setRecruiterReplies((prev) =>
      prev.map((r) => (r.id === id && r.status === 'pending_review' ? { ...r, draft } : r))
    );
  }, []);

  const sendReplyConfirmed = useCallback((id: number) => {
    setRecruiterReplies((prev) =>
      prev.map((r) => (r.id === id ? { ...r, status: 'sent' } : r))
    );
  }, []);

  const saveGuidedAnswers = useCallback((answers: Record<string, string>) => {
    setGuidedQuestions((prev) =>
      prev.map((q) =>
        Object.prototype.hasOwnProperty.call(answers, q.key)
          ? { ...q, current_value: answers[q.key] }
          : q
      )
    );
    setProfile((prev) => ({ ...prev, version: `v-${Date.now()}` }));
  }, []);

  const saveProfileYaml = useCallback((yaml: string, masterPrompt?: string) => {
    setProfile((prev) => ({
      ...prev,
      yaml,
      master_prompt: masterPrompt ?? prev.master_prompt,
      version: `v-${Date.now()}`,
    }));
  }, []);

  const markReviewJob = useCallback((jobId: number, action: ReviewActionType) => {
    setJobs((prev) =>
      prev.map((j) => {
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
        if (action === 'not_this_mail') {
          return { ...j, maybe_receipt: undefined };
        }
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
      })
    );
  }, []);

  const resolveAttentionValue = useCallback((id: number, _value: string) => {
    setAttentionItems((prev) => prev.filter((a) => a.id !== id));
  }, []);

  const toggleAutomationDryRun = useCallback((dryRun: boolean) => {
    setAutomationStatus((prev) => ({ ...prev, dry_run: dryRun }));
    setProfile((prev) => ({ ...prev, safety: { ...prev.safety, dry_run_default: dryRun } }));
  }, []);

  const setAutopilotStopped = useCallback((stopped: boolean) => {
    setAutomationStatus((prev) => ({
      ...prev,
      autopilot_stopped: stopped,
      state: stopped ? 'Paused' : 'Running',
    }));
  }, []);

  const updateWhatsAppSettings = useCallback((patch: Partial<WhatsAppSettings>) => {
    setWhatsAppStatus((prev) => ({
      ...prev,
      settings: { ...prev.settings, ...patch },
    }));
  }, []);

  const toggleAlarm = useCallback((id: string, enabled: boolean) => {
    setAlarms((prev) => prev.map((a) => (a.id === id ? { ...a, enabled } : a)));
  }, []);

  const addAlarm = useCallback((alarm: Alarm) => {
    setAlarms((prev) => [alarm, ...prev]);
  }, []);

  const deleteAlarm = useCallback((id: string) => {
    setAlarms((prev) => prev.filter((a) => a.id !== id));
  }, []);

  const markSecretConfigured = useCallback((name: SecretName) => {
    setSecrets((prev) =>
      prev.map((s) =>
        s.name === name
          ? {
              ...s,
              configured: true,
              cooldown_until: undefined,
              cooldown_reason: undefined,
              updated_at: new Date().toISOString(),
            }
          : s
      )
    );
  }, []);

  const deleteDocument = useCallback((docType: string) => {
    setDocuments((prev) =>
      prev.map((d) =>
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
      )
    );
  }, []);

  const suppressContact = useCallback((emailOrDomain: string) => {
    const lower = emailOrDomain.trim().toLowerCase();
    setHrContacts((prev) =>
      prev.map((c) =>
        c.email.toLowerCase() === lower || c.email.toLowerCase().endsWith(`@${lower}`)
          ? { ...c, status: 'suppressed' }
          : c
      )
    );
  }, []);

  const unlinkPlatform = useCallback((platform: 'linkedin' | 'naukri' | 'indeed') => {
    setAccountsOverview((prev) => ({
      ...prev,
      platforms: { ...prev.platforms, [platform]: false },
    }));
  }, []);

  const unlinkWhatsApp = useCallback(() => {
    setWhatsAppStatus((prev) => ({ ...prev, linked: false, account_label: undefined }));
  }, []);

  const cancelRun = useCallback((runId: string) => {
    setRuns((prev) =>
      prev.map((r) => (r.run_id === runId ? { ...r, status: 'cancelled', can_stop: false } : r))
    );
    setQueueSnapshot((prev) => ({
      ...prev,
      running: prev.running.filter((r) => r.run_id !== runId),
      queued: prev.queued.filter((r) => r.run_id !== runId),
    }));
  }, []);

  const decideUnsureMessage = useCallback((id: string, _sent: boolean) => {
    setWaitingDecisions((prev) => ({
      ...prev,
      unsure_messages: prev.unsure_messages.filter((m) => m.id !== id),
    }));
  }, []);

  const retryOutageJobs = useCallback((includeMaybeSent: boolean) => {
    setWaitingDecisions((prev) => ({
      ...prev,
      outage_jobs: prev.outage_jobs.filter((j) => (includeMaybeSent ? false : j.maybe_sent)),
    }));
  }, []);

  const rotateNtfyTopic = useCallback(() => {
    setNotificationStatus((prev) => ({
      ...prev,
      ntfy: {
        ...prev.ntfy,
        topic_hint: `nr-asha-•••${Math.floor(1000 + Math.random() * 9000)}`,
      },
    }));
  }, []);

  // Derived counters & liveRun pill
  const openAttentionCount = useMemo(
    () => attentionItems.filter((a) => a.status === 'open').length,
    [attentionItems]
  );

  const pendingReviewCount = useMemo(
    () => jobs.filter((j) => Boolean(j.need)).length,
    [jobs]
  );

  const unreadRepliesCount = useMemo(
    () => recruiterReplies.filter((r) => r.status === 'pending_review').length,
    [recruiterReplies]
  );

  const needsYouCount = useMemo(
    () =>
      openAttentionCount +
      waitingDecisions.unsure_messages.length +
      waitingDecisions.outage_jobs.length,
    [openAttentionCount, waitingDecisions]
  );

  const activeRun = queueSnapshot.running[0] ?? null;

  const liveRun: LiveRunState | null = useMemo(() => {
    if (live) return liveRunState;
    if (!activeRun || adapterMode === 'empty' || adapterMode === 'error') return null;
    const isStale = adapterMode === 'stale';
    return {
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
  }, [activeRun, adapterMode, live, liveRunState, openAttentionCount]);

  // Priority order from DESIGN.md Sec 4.4: multi-select-jobs -> pending-attention -> active-run -> idle
  const activeDockMode: DockMode = useMemo(() => {
    if (selectedJobIds.length > 0) return 'multi-select-jobs';
    if (openAttentionCount > 0 && !pendingAttentionDockDismissed) return 'pending-attention';
    if (liveRun) return 'active-run';
    return 'idle';
  }, [selectedJobIds.length, openAttentionCount, pendingAttentionDockDismissed, liveRun]);

  const getJobById = useCallback((id: number) => jobs.find((j) => j.id === id), [jobs]);
  const getRunDetail = useCallback(
    (runId: string) => {
      if (runDetails[runId]) return runDetails[runId];
      const summary = runs.find((r) => r.run_id === runId);
      if (!summary) return undefined;
      return {
        ...summary,
        logs: live ? [] : [`[${formatClockTime(summary.started_at)}] INFO  ${summary.run_id} (${summary.tool})`],
        application_outcomes: [],
      };
    },
    [live, runDetails, runs]
  );
  const getReplyById = useCallback(
    (id: number) => recruiterReplies.find((r) => r.id === id),
    [recruiterReplies]
  );
  const getToolByName = useCallback(
    (name: string) => tools.find((t) => t.name === name),
    [tools]
  );

  // Figures the server does not report are counted from the jobs and replies it did send.
  const shownToday = useMemo(() => {
    if (!live) return todaySummary;
    const today = new Date().toDateString();
    const isToday = (iso: string) => new Date(iso).toDateString() === today;
    const found = jobs.filter((j) => isToday(j.discovered_at));
    return {
      ...todaySummary,
      replies_today: recruiterReplies.filter((r) => isToday(r.received_at)).length,
      strong_matches_today: found.filter((j) => j.score >= 70).length,
      avg_match_score: found.length ? found.reduce((sum, j) => sum + j.score, 0) / found.length : 0,
    };
  }, [jobs, live, recruiterReplies, todaySummary]);

  const value = useMemo<AppMockStoreValue>(() => {
    /** Demo changes the sample data at once; Live asks the server. */
    const either =
      <A extends unknown[]>(demo: (...args: A) => void, server: (api: Endpoints, ...args: A) => Promise<unknown>) =>
      (...args: A): boolean | Promise<boolean> => {
        if (live) return serverDo((endpoints) => server(endpoints, ...args));
        demo(...args);
        return true;
      };

    return {
      liveApi: live ? api : null,
      loadRunDetail,
      connectionMode,
      booting,
      hasSavedServer,
      pairWithServer,
      switchToDemoMode,
      switchToLiveMode,
      syncNow,
      adapterMode,
      setAdapterMode,
      lastSyncedAt,
      paired,
      serverUrl,
      disconnect,
      attentionSync: live ? attentionSync : 'ok',
      toolsError,
      reloadTools,
      jobsPage,
      loadJobsBucket,
      simulateRollbackOnToggle,
      setSimulateRollbackOnToggle,
      lastErrorBanner,
      clearErrorBanner,
      jobs,
      applications,
      autoAnswerTasks,
      tools,
      profile,
      guidedQuestions,
      resumeMeta,
      atsResult,
      documents,
      secrets,
      accountsOverview,
      siteAccounts,
      recruiterReplies,
      hrContacts,
      whatsAppStatus,
      naukriAlerts,
      notificationStatus,
      alarms,
      schedulerStatus,
      runs,
      runDetails,
      queueSnapshot,
      automationStatus,
      pausedServices,
      todaySummary: shownToday,
      attentionItems,
      formQuestions,
      waitingDecisions,
      formLayouts,
      analyticsFunnel,
      conversionReport,
      answerSourcesReport,
      selectedJobIds,
      toggleSelectJob,
      selectMultipleJobs,
      clearSelectedJobs,
      pendingAttentionDockDismissed,
      dismissPendingAttentionDock,
      activeDockMode,
      liveRun,
      dismissedRunIds,
      dismissRunPill,
      restoreRunPill,
      isPillHiddenForRun,
      activeReceipt,
      receiptStatus,
      receiptResult,
      receiptIdempotencyKey,
      openReceipt,
      confirmReceipt,
      closeReceipt,
      undoToast,
      screenReaderEnabled,
      showUndoToast,
      triggerUndo,
      dismissUndoToast,
      commandPaletteOpen,
      openCommandPalette,
      closeCommandPalette,
      toggleCommandPalette,
      toggleRule,
      toggleNaukriAlerts,
      skipJob,
      skipAttention,
      ignoreReply,
      deleteQuestion,
      answerFormQuestion: either(answerFormQuestion, async (endpoints, id: number, answer: string) => {
        const reply = await endpoints.answerFormQuestion(id, answer.trim());
        if (reply?.declined) throw new ApiError('refused', 'Suggestion declined. The question is still open.');
        if (reply?.saved !== true) throw new ApiError('refused', 'The server did not save this answer.');
      }),
      addCustomQuestion: either(addCustomQuestion, (endpoints, question: string, answer: string) =>
        endpoints.addCustomAnswer(question.trim(), answer.trim())
      ),
      saveReplyDraft: either(saveReplyDraft, async (endpoints, id: number, draft: string) => {
        ensureDone(await endpoints.saveReplyDraft(id, draft));
        saveReplyDraft(id, draft);
      }),
      // Sending is irreversible: in Live it happens only through the receipt sheet.
      sendReplyConfirmed: (id: number) => {
        if (!live) sendReplyConfirmed(id);
      },
      // The server needs the review code of the preview, so the guided screen saves through liveApi itself.
      saveGuidedAnswers: either(saveGuidedAnswers, async () => {
        throw new ApiError('refused', 'Preview your answers on the server before saving them.');
      }),
      saveProfileYaml: either(saveProfileYaml, (endpoints, yaml: string, masterPrompt?: string) =>
        masterPrompt === undefined
          ? endpoints.putProfile(yaml, profile.version || undefined)
          : endpoints.patchProfile({ applicant: { master_prompt: masterPrompt } }, profile.version || undefined)
      ),
      markReviewJob: either(markReviewJob, async (endpoints, jobId: number, action: ReviewActionType) => {
        const task = jobs.find((j) => j.id === jobId)?.latest_task_id;
        const reply = await endpoints.reviewAction({
          action,
          job_ids: [jobId],
          ...(task ? { task_ids: { [String(jobId)]: task } } : {}),
        });
        if (!reply?.done?.includes(jobId)) {
          throw new ApiError('refused', reply?.skipped?.[0]?.reason ?? 'The server did not change this job.');
        }
        serverRef.current.review = null;
      }),
      resolveAttentionValue: either(resolveAttentionValue, async (endpoints, id: number, value: string) => {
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
        setAttentionItems((prev) => prev.filter((a) => a.id !== id));
      }),
      toggleAutomationDryRun: either(toggleAutomationDryRun, async (endpoints, dryRun: boolean) => {
        ensureDone(await endpoints.patchProfile({ safety: { dry_run_default: dryRun } }, profile.version || undefined));
        // The refresh is not awaited, so the confirmed setting is shown (and used by receipts) at once.
        setAutomationStatus((prev) => ({ ...prev, dry_run: dryRun }));
      }),
      setAutopilotStopped: either(setAutopilotStopped, (endpoints, stopped: boolean) =>
        endpoints.callTool('autopilot_stop', { on: stopped })
      ),
      updateWhatsAppSettings: either(updateWhatsAppSettings, (endpoints, patch: Partial<WhatsAppSettings>) =>
        endpoints.callTool('whatsapp_settings', {
          ...patch,
          ...(patch.delay_sec === undefined ? {} : { delay_sec: [patch.delay_sec, patch.delay_sec] }),
        })
      ),
      toggleAlarm: either(toggleAlarm, (endpoints, id: string, enabled: boolean) =>
        endpoints.callTool('alarm_set', { id, enabled })
      ),
      addAlarm: either(addAlarm, (endpoints, alarm: Alarm) =>
        saveAlarm(endpoints, alarm, alarms.map((a) => a.id))
      ),
      deleteAlarm: either(deleteAlarm, (endpoints, id: string) => endpoints.callTool('alarm_delete', { id })),
      markSecretConfigured: either(
        (name: SecretName, _value?: string) => markSecretConfigured(name),
        async (endpoints, name: SecretName, value?: string) => {
          if (!value) throw new ApiError('refused', 'Enter the new value first. Nothing was changed.');
          return endpoints.putSecret(name, value);
        }
      ),
      deleteDocument: either(deleteDocument, (endpoints, docType: string) => endpoints.deleteDocument(docType)),
      suppressContact: either(suppressContact, (endpoints, target: string) =>
        endpoints.callTool('suppress_contact', { email_or_domain: target })
      ),
      unlinkPlatform: either(unlinkPlatform, (endpoints, platform: 'linkedin' | 'naukri' | 'indeed') =>
        endpoints.callTool('unlink_platform', { platform })
      ),
      unlinkWhatsApp: either(unlinkWhatsApp, (endpoints) => endpoints.callTool('whatsapp_unlink')),
      cancelRun: either(cancelRun, (endpoints, runId: string) => endpoints.callTool('cancel_run', { run_id: runId })),
      decideUnsureMessage: either(decideUnsureMessage, (endpoints, id: string, sent: boolean) =>
        decideMessage(endpoints, id, sent)
      ),
      retryOutageJobs: either(retryOutageJobs, (endpoints, includeMaybeSent: boolean) =>
        retryOutage(
          endpoints,
          includeMaybeSent,
          waitingDecisions.outage_jobs.map((j) => j.job_id)
        )
      ),
      rotateNtfyTopic: either(rotateNtfyTopic, (endpoints) => endpoints.setupNtfy(true)),
      getJobById,
      getRunDetail,
      getReplyById,
      getToolByName,
      needsYouCount,
      pendingReviewCount,
      unreadRepliesCount,
    };
  }, [
      live,
      api,
      serverDo,
      loadRunDetail,
      shownToday,
      connectionMode,
      booting,
      hasSavedServer,
      pairWithServer,
      switchToDemoMode,
      switchToLiveMode,
      syncNow,
      adapterMode,
      lastSyncedAt,
      paired,
      serverUrl,
      disconnect,
      attentionSync,
      toolsError,
      reloadTools,
      jobsPage,
      loadJobsBucket,
      simulateRollbackOnToggle,
      lastErrorBanner,
      clearErrorBanner,
      jobs,
      applications,
      autoAnswerTasks,
      tools,
      profile,
      guidedQuestions,
      resumeMeta,
      atsResult,
      documents,
      secrets,
      accountsOverview,
      siteAccounts,
      recruiterReplies,
      hrContacts,
      whatsAppStatus,
      naukriAlerts,
      notificationStatus,
      alarms,
      schedulerStatus,
      runs,
      runDetails,
      queueSnapshot,
      automationStatus,
      pausedServices,
      shownToday,
      attentionItems,
      formQuestions,
      waitingDecisions,
      formLayouts,
      analyticsFunnel,
      conversionReport,
      answerSourcesReport,
      selectedJobIds,
      toggleSelectJob,
      selectMultipleJobs,
      clearSelectedJobs,
      pendingAttentionDockDismissed,
      dismissPendingAttentionDock,
      activeDockMode,
      liveRun,
      dismissedRunIds,
      dismissRunPill,
      restoreRunPill,
      isPillHiddenForRun,
      activeReceipt,
      receiptStatus,
      receiptResult,
      receiptIdempotencyKey,
      openReceipt,
      confirmReceipt,
      closeReceipt,
      undoToast,
      screenReaderEnabled,
      showUndoToast,
      triggerUndo,
      dismissUndoToast,
      commandPaletteOpen,
      openCommandPalette,
      closeCommandPalette,
      toggleCommandPalette,
      toggleRule,
      toggleNaukriAlerts,
      skipJob,
      skipAttention,
      ignoreReply,
      deleteQuestion,
      answerFormQuestion,
      addCustomQuestion,
      saveReplyDraft,
      sendReplyConfirmed,
      saveGuidedAnswers,
      saveProfileYaml,
      markReviewJob,
      resolveAttentionValue,
      toggleAutomationDryRun,
      setAutopilotStopped,
      updateWhatsAppSettings,
      toggleAlarm,
      addAlarm,
      deleteAlarm,
      markSecretConfigured,
      deleteDocument,
      suppressContact,
      unlinkPlatform,
      unlinkWhatsApp,
      cancelRun,
      decideUnsureMessage,
      retryOutageJobs,
      rotateNtfyTopic,
      getJobById,
      getRunDetail,
      getReplyById,
      getToolByName,
      needsYouCount,
      pendingReviewCount,
      unreadRepliesCount,
  ]);

  return <AppMockStoreContext.Provider value={value}>{children}</AppMockStoreContext.Provider>;
}

export function useAppStore(): AppMockStoreValue {
  const ctx = useContext(AppMockStoreContext);
  if (!ctx) {
    throw new Error('useAppStore must be used within an AppMockStoreProvider');
  }
  return ctx;
}
