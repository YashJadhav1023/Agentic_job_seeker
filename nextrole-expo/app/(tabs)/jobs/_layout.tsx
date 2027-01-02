import { Stack, router } from 'expo-router';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Phone,
  ShieldCheck,
  X,
} from 'lucide-react-native';
import React, { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { canApply } from '@/api/mappers';
import {
  ActionButton,
  asHref,
  RecessedBottomSheet,
  runDetailHref,
  SlideToConfirm,
  StatusChip,
  ThemedText,
} from '@/components';
import { useAppStore, useStoreSelector } from '@/state';
import { launchSummary } from '@/state/liveActions';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme, useThemeColors } from '@/theme';
import type { Job, ReceiptStatus } from '@/types';
import { generateIdempotencyKey, hapticSelection, platformLabel } from '@/utils';

export const unstable_settings = { initialRouteName: 'index' };

export const MAX_SELECTED_APPLICATIONS = 100;

export { canApply };

// ---------- Shared pure job helpers ----------

const INTERNAL_REASONS = new Set([
  'sent',
  'queued',
  'ok',
  'done',
  'applied',
  'emailed',
  'replied',
  'new',
  'scored',
  'skip',
  'error',
  'failed',
  'running',
  'none',
  'null',
]);

const DECLINED_CONSENT_TAG = '(saved answer declined this required consent)';
const SALARY_RANGE_RX =
  /(?:[$€£₹]\s*\d|\b\d[\d,]*\s*(?:k|lpa|lakhs?)?\s*(?:to|-|–|or more|and above)\b|\bper\s+(?:year|month|annum|hour)\b|\bsalary\b|\bcompensation\b|\bctc\b)/i;

function plainDeclinedSalaryReason(reason: string): string {
  const colon = reason.indexOf(':');
  if (!reason.includes(DECLINED_CONSENT_TAG) || colon < 0) return reason;
  let rest = reason.slice(colon + 1);
  let suffix = '';
  const tailMarker = ' (answer in the app under form_questions';
  const tailIdx = rest.indexOf(tailMarker);
  if (tailIdx >= 0) {
    suffix = rest.slice(tailIdx);
    rest = rest.slice(0, tailIdx);
  }
  const parts = rest
    .split(';')
    .map((p) => p.trim())
    .filter(Boolean);
  const kept: string[] = [];
  let salaryDeclined = 0;
  for (const part of parts) {
    if (part.includes(DECLINED_CONSENT_TAG) && SALARY_RANGE_RX.test(part)) {
      salaryDeclined += 1;
    } else {
      kept.push(part);
    }
  }
  if (salaryDeclined === 0) return reason;
  const plain = 'You answered No to every salary range this form offers';
  if (kept.length > 0) return `${plain}. Also needed: ${kept.join('; ')}${suffix}`;
  return `${plain}.${suffix}`;
}

export function readableReason(reason?: string): string {
  const trimmed = (reason ?? '').trim();
  if (!trimmed || INTERNAL_REASONS.has(trimmed.toLowerCase())) return '';
  return plainDeclinedSalaryReason(trimmed);
}

export function jobUsefulReason(job: Job, detail?: string): string {
  const first = readableReason(job.stopped?.what || job.reason);
  if (first) return first;
  return readableReason(detail);
}

export function isSafeHttpUrl(url?: string): url is string {
  if (!url) return false;
  const trimmed = url.trim();
  if (!trimmed || /\s/.test(trimmed)) return false;
  try {
    const parsed = new URL(trimmed);
    return (parsed.protocol === 'https:' || parsed.protocol === 'http:') && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}

export function pageHost(url?: string): string {
  if (!isSafeHttpUrl(url)) return '';
  try {
    return new URL(url).hostname.replace(/^www\./i, '');
  } catch {
    return '';
  }
}

function parseHttpsUrl(raw?: string): URL | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.includes('\\') || /^https:\/\/[^/?#]*@/i.test(trimmed)) return null;
  try {
    const u = new URL(trimmed);
    if (u.protocol !== 'https:' || u.username || u.password) return null;
    if (u.port && u.port !== '443') return null;
    return u;
  } catch {
    return null;
  }
}

function isHandoffEligibleState(job: Job): boolean {
  if (job.active_run_id) return false;
  const state = job.display.state;
  const status = job.status;
  return (
    state === 'company_site' ||
    state === 'check_sent' ||
    state === 'retryable' ||
    state === 'failed' ||
    status === 'retryable' ||
    status === 'failed'
  );
}

export function naukriPhoneUrl(job: Job): string | null {
  if (job.platform !== 'naukri' && job.application_method !== 'naukri') return null;
  if (!isHandoffEligibleState(job)) return null;
  if (job.submission_confirmed === true) return null;
  if (job.need !== 'company_site') {
    if (job.need) return null;
    if (job.stopped?.sent === 'maybe') return null;
    const allowedCode =
      job.reason_code === 'access_denied' ||
      job.reason_code === 'navigation_stalled' ||
      job.reason_code === 'apply_yourself';
    if (!allowedCode) return null;
  }
  const u = parseHttpsUrl(job.url);
  if (!u) return null;
  if (u.hostname !== 'naukri.com' && u.hostname !== 'www.naukri.com') return null;
  if (!/^\/job-listings-[\w.-]+-\d+\/?$/.test(u.pathname)) return null;
  const original = `https://${u.hostname}${u.pathname}`;
  const supplied = (job.handoff_url ?? '').trim();
  if (supplied && supplied !== original) return null;
  if (job.need === 'company_site' && !supplied && job.apply_url && job.apply_url.trim() !== original) return null;
  return original;
}

export function indeedPhoneUrl(job: Job): string | null {
  if (job.platform !== 'indeed' && job.application_method !== 'indeed') return null;
  if (!isHandoffEligibleState(job)) return null;
  if (job.submission_confirmed === true) return null;
  if (job.need !== 'company_site') {
    if (job.need) return null;
    if (job.stopped?.sent === 'maybe') return null;
    const allowedCode =
      job.reason_code === 'access_denied' ||
      job.reason_code === 'navigation_stalled' ||
      job.reason_code === 'apply_yourself';
    if (!allowedCode) return null;
  }
  const u = parseHttpsUrl(job.url);
  if (!u) return null;
  if (!/^(?:indeed\.com|(?:www|[a-z]{2})\.indeed\.com)$/i.test(u.hostname)) return null;
  if (u.pathname.replace(/\/+$/, '') !== '/viewjob') return null;
  const jks = u.searchParams.getAll('jk');
  if (jks.length !== 1 || !/^[A-Za-z0-9_-]{8,64}$/.test(jks[0])) return null;
  const original = `https://${u.hostname}/viewjob?jk=${encodeURIComponent(jks[0])}`;
  const supplied = (job.handoff_url ?? '').trim();
  if (supplied && supplied !== original) return null;
  if (job.need === 'company_site' && supplied !== original) return null;
  return original;
}

export function phoneHandoffUrl(job: Job): string | null {
  return naukriPhoneUrl(job) ?? indeedPhoneUrl(job);
}

export function phoneHandoffPlatform(job: Job): 'Naukri' | 'Indeed' | '' {
  if (naukriPhoneUrl(job)) return 'Naukri';
  if (indeedPhoneUrl(job)) return 'Indeed';
  return '';
}

export function needsEmployerLink(job: Job): boolean {
  if (job.manual_employer_link) return true;
  if (job.status !== 'scored' || job.apply_url || job.employer_url) return false;
  const host = pageHost(job.url).toLowerCase();
  return host === 'indeed.com' || host.endsWith('.indeed.com');
}

export function canSelectJob(job: Job): boolean {
  return (canApply(job) || Boolean(job.need)) && !job.active_run_id;
}

export function canRetryCompanySite(job: Job, hasEditableQuestions = false): boolean {
  const isSite = job.need === 'company_site' || (job.need === 'answer' && !hasEditableQuestions) || job.display.action === 'open_site';
  if (!isSite) return false;
  if (job.display.action === 'solve_on_site') return false;
  if (job.need === 'check_sent' || job.need === 'human_check') return false;
  if (phoneHandoffUrl(job) || job.duplicate_of?.job_id || job.manual_employer_link) return false;
  return !isRetryBlocked(job);
}

export function isRetryBlocked(job: Job): boolean {
  const reason = (job.stopped?.retry_blocked ?? job.retry_blocked_reason ?? '').trim();
  if (!reason) return false;
  if (job.retry_after) {
    const ts = new Date(job.retry_after).getTime();
    if (Number.isFinite(ts) && ts <= Date.now()) return false;
  }
  return true;
}

export function jobMethodLabel(job: Job): string {
  switch ((job.application_method ?? '').toLowerCase()) {
    case 'linkedin':
      return 'LinkedIn Easy Apply';
    case 'naukri':
      return 'Naukri application';
    case 'career':
      return 'Company application form';
    default:
      return 'Method checked before applying';
  }
}

export function jobCompanyInitials(company: string): string {
  const cleaned = company.trim();
  if (!cleaned) return 'NR';
  const words = cleaned.split(/[\s\-_]+/).filter(Boolean);
  if (words.length >= 2) return `${words[0][0]}${words[1][0]}`.toUpperCase();
  return cleaned.slice(0, 2).toUpperCase();
}

export function jobRelativeDay(job: Job, nowMs: number = Date.now()): string {
  const raw = (job.discovered_at || job.posted_at || '').trim();
  if (!raw) return '';
  const hasTime = /[T ]\d\d:\d\d/.test(raw);
  const hasZone = /(Z|[+-]\d\d:?\d\d)$/i.test(raw);
  const candidate = hasTime && !hasZone ? `${raw}Z` : raw;
  const parsed = new Date(candidate);
  if (Number.isNaN(parsed.getTime())) return '';
  const diffMs = nowMs - parsed.getTime();
  if (diffMs < 0 || diffMs < 86_400_000) return 'today';
  const nowDate = new Date(nowMs);
  const dayStartNow = Date.UTC(nowDate.getFullYear(), nowDate.getMonth(), nowDate.getDate());
  const dayStartAt = Date.UTC(parsed.getFullYear(), parsed.getMonth(), parsed.getDate());
  const days = Math.round((dayStartNow - dayStartAt) / 86_400_000);
  if (days <= 1) return 'yesterday';
  if (days < 7) return `${days}d ago`;
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const label = `${months[parsed.getMonth()]} ${parsed.getDate()}`;
  return parsed.getFullYear() === nowDate.getFullYear() ? label : `${label}, ${parsed.getFullYear()}`;
}

export function jobSiteWord(job: Job): string {
  if ((job.application_method ?? '').toLowerCase().startsWith('career')) return 'Company site';
  return platformLabel(job.platform);
}

/** "Applied" and "Emailed" wording needs server proof. */
export function jobStatusLabel(job: Job): string {
  if (phoneHandoffUrl(job)) return 'Apply on phone';
  if (job.status === 'previewed') return 'Practice, not sent';
  if (needsEmployerLink(job)) return 'Needs employer link';
  const claimsDone = job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed';
  return claimsDone && job.submission_confirmed !== true ? 'Not confirmed' : job.display.label;
}

export function applicationRouteSummary(jobs: Job[], routeIssues?: Record<number, string>): string {
  let phone = 0;
  let blocked = 0;
  let routed = 0;
  for (const job of jobs) {
    if (phoneHandoffUrl(job)) {
      phone += 1;
    } else if (routeIssues?.[job.id]) {
      blocked += 1;
    } else if (
      job.application_method === 'career' ||
      job.application_method === 'linkedin' ||
      job.application_method === 'naukri'
    ) {
      routed += 1;
    }
  }
  const unchecked = jobs.length - phone - blocked - routed;
  return [
    routed > 0 ? `${routed} with an application link` : '',
    blocked > 0 ? `${blocked} blocked` : '',
    phone > 0 ? `${phone} to finish on phone` : '',
    unchecked > 0 ? `${unchecked} awaiting a link check` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

export interface SkippedLaunchItem {
  jobId: number;
  title: string;
  company: string;
  reason: string;
}

export function groupedSkipReasons(skipped: ReadonlyArray<{ reason: string }>): string[] {
  const counts = new Map<string, number>();
  for (const item of skipped) {
    const key = item.reason.trim() || 'Needs you';
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([reason, count]) => `${count} · ${reason}`);
}

// ---------- Per-batch Apply Review & Post-launch Skipped Review Sheet ----------

export interface ApplyLaunchOptions {
  action?: 'apply' | 'retry';
  routeIssues?: Record<number, string>;
  onDone?: () => void;
}

interface PendingReview {
  jobs: Job[];
  action: 'apply' | 'retry';
  routeIssues?: Record<number, string>;
  onDone?: () => void;
}

interface LaunchFeedback {
  started: number;
  preview: boolean;
  runIds: string[];
  skipped: SkippedLaunchItem[];
  error?: string;
}

type OpenApplyFn = (target: Job | Job[], options?: ApplyLaunchOptions) => void;

const ApplySheetContext = createContext<OpenApplyFn | null>(null);

export function useApplyReceipt(): OpenApplyFn {
  const open = useContext(ApplySheetContext);
  if (!open) {
    throw new Error('useApplyReceipt must be used inside JobsLayout.');
  }
  return open;
}

function ApplySheetProvider({ children }: { children: React.ReactNode }) {
  const { colors } = useTheme();
  const { liveApi, automationStatus, todaySummary } = useStoreSelector(
    (s) => ({
      liveApi: s.liveApi,
      automationStatus: s.automationStatus,
      todaySummary: s.todaySummary,
    }),
    (a, b) =>
      a.liveApi === b.liveApi &&
      a.automationStatus === b.automationStatus &&
      a.todaySummary === b.todaySummary
  );
  const { syncNow, selectMultipleJobs, clearSelectedJobs } = useAppStore();

  const [review, setReview] = useState<PendingReview | null>(null);
  // Per-batch Practice vs Apply now choice (defaults to server mode when sheet opens, NOT locked to it).
  const [practice, setPractice] = useState(true);
  const [slideState, setSlideState] = useState<ReceiptStatus>('idle');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<LaunchFeedback | null>(null);
  const inFlightRef = useRef(false);

  const openApply = useCallback<OpenApplyFn>(
    (target, options) => {
      const list = Array.isArray(target) ? target : [target];
      if (list.length === 0) return;
      if (list.length > MAX_SELECTED_APPLICATIONS) {
        setFeedback({
          started: 0,
          preview: true,
          runIds: [],
          skipped: [],
          error: `Select ${MAX_SELECTED_APPLICATIONS} or fewer jobs at a time.`,
        });
        return;
      }
      setPractice(automationStatus.dry_run || !automationStatus.real_actions_allowed);
      setSlideState('idle');
      setSubmitting(false);
      setReview({
        jobs: list,
        action: options?.action ?? 'apply',
        routeIssues: options?.routeIssues,
        onDone: options?.onDone,
      });
    },
    [automationStatus.dry_run, automationStatus.real_actions_allowed]
  );

  const closeReview = useCallback(() => {
    if (submitting) return;
    setReview(null);
    setSlideState('idle');
  }, [submitting]);

  const closeFeedback = useCallback(() => {
    setFeedback(null);
  }, []);

  const executeLaunch = useCallback(async () => {
    if (!review || inFlightRef.current) return;
    inFlightRef.current = true;
    setSubmitting(true);
    setSlideState('sending');
    const jobs = review.jobs;
    const ids = jobs.map((j) => j.id);
    const idempotencyKey = generateIdempotencyKey();
    const isPractice = practice;

    try {
      if (!liveApi) {
        // Demo mode: simulate launch and report any phone-handoff/unsafe/duplicate rows in skipped review.
        await new Promise<void>((resolve) => setTimeout(resolve, 450));
        const skipped: SkippedLaunchItem[] = [];
        let started = 0;
        for (const job of jobs) {
          if (phoneHandoffUrl(job)) {
            skipped.push({
              jobId: job.id,
              title: job.title,
              company: job.company,
              reason: `Finish on ${phoneHandoffPlatform(job)} from your phone.`,
            });
          } else if (!job.guard.safe) {
            skipped.push({
              jobId: job.id,
              title: job.title,
              company: job.company,
              reason: 'Flagged by posting safety check.',
            });
          } else {
            started += 1;
          }
        }
        const skippedIds = skipped.map((s) => s.jobId);
        if (skippedIds.length > 0) selectMultipleJobs(skippedIds);
        else clearSelectedJobs();
        const doneCb = review.onDone;
        setReview(null);
        setSlideState('idle');
        setFeedback({
          started,
          preview: isPractice,
          runIds: started > 0 ? ['demo-run-preview'] : [],
          skipped,
        });
        doneCb?.();
        return;
      }

      const reply =
        review.action === 'retry'
          ? await liveApi.reviewAction({ action: 'retry', job_ids: ids, dry_run: isPractice }, idempotencyKey)
          : await liveApi.callTool('apply_to_jobs', { job_ids: ids, dry_run: isPractice }, { idempotencyKey });

      const summary = launchSummary(reply);
      const jobById = new Map(jobs.map((j) => [j.id, j]));
      const skipped: SkippedLaunchItem[] = summary.skipped.map((s) => {
        const match = jobById.get(s.jobId);
        return {
          jobId: s.jobId,
          title: match?.title ?? `Job #${s.jobId}`,
          company: match?.company ?? '',
          reason: s.reason,
        };
      });

      if (summary.runIds.length === 0 && skipped.length === 0) {
        const msg =
          typeof (reply as Record<string, unknown>)?.error === 'string'
            ? String((reply as Record<string, unknown>).error)
            : 'The application task could not be started.';
        throw new Error(msg);
      }

      const acceptedIds = ids.filter((id) => !skipped.some((s) => s.jobId === id));
      if (acceptedIds.length > 0) {
        if (skipped.length > 0) selectMultipleJobs(skipped.map((s) => s.jobId));
        else clearSelectedJobs();
      }
      const doneCb = review.onDone;
      setReview(null);
      setSlideState('idle');
      setFeedback({
        started: summary.runIds.length > 0 ? summary.started || acceptedIds.length : 0,
        preview: isPractice,
        runIds: summary.runIds,
        skipped,
      });
      void syncNow();
      doneCb?.();
    } catch (error) {
      setSlideState('failed');
      const message = error instanceof Error ? error.message : 'The application task could not be started.';
      setReview(null);
      setFeedback({
        started: 0,
        preview: isPractice,
        runIds: [],
        skipped: [],
        error: message,
      });
      void syncNow();
    } finally {
      inFlightRef.current = false;
      setSubmitting(false);
    }
  }, [review, practice, liveApi, syncNow, selectMultipleJobs, clearSelectedJobs]);

  const contextValue = useMemo(() => openApply, [openApply]);
  const limit = todaySummary.applications_limit;
  const remaining = limit === null ? 'No cap' : String(Math.max(0, limit - todaySummary.applications_today));
  const reviewCount = review?.jobs.length ?? 0;
  const isRetry = review?.action === 'retry';
  const summarySubtitle =
    review && review.jobs.length > 1
      ? applicationRouteSummary(review.jobs, review.routeIssues)
      : review?.jobs[0]
        ? `${review.jobs[0].company}${review.jobs[0].location ? `, ${review.jobs[0].location}` : ''}`
        : undefined;
  const policyBlocksLive = !practice && !automationStatus.real_actions_allowed;

  return (
    <ApplySheetContext.Provider value={contextValue}>
      {children}

      {/* Pre-launch per-batch Apply / Retry Review Sheet */}
      <RecessedBottomSheet
        visible={review !== null}
        onClose={closeReview}
        locked={submitting}
        dismissOnScrim={practice}
      >
        {review ? (
          <>
            <View style={styles.sheetHeader}>
              <ThemedText variant="title" accessibilityRole="header">
                {reviewCount === 1
                  ? `${isRetry ? 'Retry' : 'Apply to'} this job`
                  : `${isRetry ? 'Retry' : 'Apply to'} ${reviewCount} jobs`}
              </ThemedText>
              {summarySubtitle ? (
                <ThemedText variant="caption" tone="secondary">
                  {summarySubtitle}
                </ThemedText>
              ) : null}
            </View>

            {/* Per-batch mode choice — independent of global automationStatus.dry_run */}
            <View style={styles.modeSection}>
              <ThemedText variant="caption" tone="secondary">
                Choose how to run this batch
              </ThemedText>
              <View style={styles.modeRow}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityState={{ selected: practice }}
                  accessibilityLabel="Practice first, sends nothing"
                  disabled={submitting}
                  onPress={() => {
                    hapticSelection();
                    setPractice(true);
                    setSlideState('idle');
                  }}
                  style={[
                    styles.modeOption,
                    {
                      backgroundColor: practice ? colors.accentSoft : colors.canvasSunken,
                      borderColor: practice ? colors.accent : colors.borderSubtle,
                    },
                  ]}
                >
                  <ShieldCheck
                    size={layout.iconSm}
                    strokeWidth={1.75}
                    color={practice ? colors.accentInk : colors.inkSecondary}
                  />
                  <View style={styles.modeText}>
                    <ThemedText strong color={practice ? colors.accentInk : colors.inkPrimary}>
                      Practice first
                    </ThemedText>
                    <ThemedText variant="caption" tone="secondary">
                      Sends nothing
                    </ThemedText>
                  </View>
                </Pressable>

                <Pressable
                  accessibilityRole="button"
                  accessibilityState={{ selected: !practice }}
                  accessibilityLabel="Apply now, submits to employers"
                  disabled={submitting}
                  onPress={() => {
                    hapticSelection();
                    setPractice(false);
                    setSlideState('idle');
                  }}
                  style={[
                    styles.modeOption,
                    {
                      backgroundColor: !practice ? colors.dangerSoft : colors.canvasSunken,
                      borderColor: !practice ? colors.danger : colors.borderSubtle,
                    },
                  ]}
                >
                  <AlertTriangle
                    size={layout.iconSm}
                    strokeWidth={1.75}
                    color={!practice ? colors.dangerInk : colors.inkSecondary}
                  />
                  <View style={styles.modeText}>
                    <ThemedText strong color={!practice ? colors.dangerInk : colors.inkPrimary}>
                      Apply now
                    </ThemedText>
                    <ThemedText variant="caption" tone="secondary">
                      Live send
                    </ThemedText>
                  </View>
                </Pressable>
              </View>
            </View>

            {/* Per-job route / error / phone-handoff rows */}
            <View style={[styles.jobList, { borderColor: colors.borderSubtle }]}>
              {review.jobs.map((job, idx) => {
                const phone = phoneHandoffUrl(job);
                const routeIssue = review.routeIssues?.[job.id];
                const lastErr =
                  job.status === 'failed' || job.status === 'error' || job.status === 'retryable'
                    ? jobUsefulReason(job)
                    : '';
                const toneColor = phone || routeIssue ? colors.attentionInk : colors.inkSecondary;
                return (
                  <View
                    key={job.id}
                    style={[
                      styles.reviewJobRow,
                      idx > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.borderSubtle },
                    ]}
                  >
                    <View style={[styles.miniMonogram, { backgroundColor: colors.accentSoft }]}>
                      <ThemedText variant="caption" strong color={colors.accentInk}>
                        {jobCompanyInitials(job.company)}
                      </ThemedText>
                    </View>
                    <View style={styles.reviewJobBody}>
                      <ThemedText strong numberOfLines={2}>
                        {job.title}
                      </ThemedText>
                      <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
                        {[job.company, job.location].filter(Boolean).join(', ')}
                      </ThemedText>
                      <View style={styles.routeRow}>
                        {phone ? (
                          <Phone size={14} strokeWidth={1.75} color={colors.attentionInk} />
                        ) : routeIssue ? (
                          <AlertTriangle size={14} strokeWidth={1.75} color={colors.attentionInk} />
                        ) : (
                          <ExternalLink size={14} strokeWidth={1.75} color={colors.inkTertiary} />
                        )}
                        <ThemedText variant="caption" color={toneColor} style={styles.flex}>
                          {phone ? `Finish on ${phoneHandoffPlatform(job)} from your phone` : routeIssue || jobMethodLabel(job)}
                        </ThemedText>
                      </View>
                      {job.duplicate_of?.message ? (
                        <ThemedText variant="caption" tone="attention">
                          {job.duplicate_of.message}
                        </ThemedText>
                      ) : null}
                      {lastErr ? (
                        <ThemedText variant="caption" tone="danger">
                          {`Last failure: ${lastErr}`}
                        </ThemedText>
                      ) : null}
                    </View>
                  </View>
                );
              })}
            </View>

            <View style={styles.metaRow}>
              <ThemedText variant="caption" tone="secondary">
                Daily cap left
              </ThemedText>
              <ThemedText variant="caption" strong tnum>
                {remaining}
              </ThemedText>
            </View>

            {policyBlocksLive ? (
              <View style={[styles.banner, { backgroundColor: colors.attentionSoft, borderColor: colors.attentionBorder }]}>
                <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
                <ThemedText variant="caption" tone="attention" style={styles.flex}>
                  Live sends are currently blocked in server safety settings. The server may refuse Apply now, or choose Practice first.
                </ThemedText>
              </View>
            ) : null}

            <ThemedText variant="caption" tone="secondary">
              {practice
                ? 'Practice first fills the form using your saved resume and answers without sending anything.'
                : 'Apply now submits using your saved resume and answers. Submissions cannot be withdrawn here, and count only after server confirmation.'}
            </ThemedText>

            {practice ? (
              <ActionButton
                label={
                  reviewCount === 1
                    ? 'Practice first (sends nothing)'
                    : `Practice ${reviewCount} jobs (sends nothing)`
                }
                icon={ShieldCheck}
                loading={submitting}
                disabled={submitting}
                onPress={() => void executeLaunch()}
              />
            ) : (
              <SlideToConfirm
                key={`apply-slide-${reviewCount}-${practice ? 'p' : 'l'}`}
                status={slideState}
                label={reviewCount === 1 ? 'Slide to apply now' : `Slide to apply to ${reviewCount} jobs`}
                fallbackLabel={reviewCount === 1 ? 'Apply now' : `Apply now to ${reviewCount} jobs`}
                verifiedTitle="Queued — waiting for proof"
                tone="danger"
                onConfirm={() => void executeLaunch()}
              />
            )}

            <ActionButton label="Cancel" variant="quiet" disabled={submitting} onPress={closeReview} />
          </>
        ) : null}
      </RecessedBottomSheet>

      {/* Post-launch feedback & Skipped Jobs Review Modal/Sheet */}
      <RecessedBottomSheet visible={feedback !== null} onClose={closeFeedback}>
        {feedback ? (
          <>
            <View style={styles.feedbackHead}>
              <View style={styles.feedbackTitleRow}>
                {feedback.error || (feedback.started === 0 && feedback.skipped.length > 0) ? (
                  <AlertTriangle size={layout.iconMd} strokeWidth={1.75} color={colors.dangerInk} />
                ) : (
                  <CheckCircle2 size={layout.iconMd} strokeWidth={1.75} color={colors.verifiedInk} />
                )}
                <ThemedText variant="title" accessibilityRole="header" style={styles.flex}>
                  {feedback.error
                    ? 'Could not start applications'
                    : feedback.started === 0 && feedback.skipped.length > 0
                      ? 'No applications started'
                      : feedback.skipped.length > 0
                        ? `${feedback.skipped.length} skipped application${feedback.skipped.length === 1 ? '' : 's'}`
                        : feedback.preview
                          ? 'Practice run queued'
                          : 'Queued — waiting for proof'}
                </ThemedText>
              </View>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Close summary"
                onPress={closeFeedback}
                style={styles.closeBtn}
              >
                <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              </Pressable>
            </View>

            {feedback.error ? (
              <ThemedText tone="secondary" selectable>
                {feedback.error}
              </ThemedText>
            ) : (
              <ThemedText tone="secondary" accessibilityLiveRegion="polite">
                {feedback.started === 0 && feedback.skipped.length > 0
                  ? `No application task started. ${feedback.skipped.length} selected job${feedback.skipped.length === 1 ? '' : 's'} could not be started:`
                  : `${feedback.preview ? 'Practice' : 'Live'} batch started ${feedback.started} job${feedback.started === 1 ? '' : 's'}${feedback.runIds.length > 1 ? ` across ${feedback.runIds.length} runs` : ''}.${feedback.skipped.length > 0 ? ` ${feedback.skipped.length} skipped below.` : ''}`}
              </ThemedText>
            )}

            {feedback.skipped.length > 0 ? (
              <View style={styles.skippedSection}>
                <View style={styles.chipWrap}>
                  {groupedSkipReasons(feedback.skipped).map((line) => (
                    <StatusChip key={line} tone="attention" label={line} />
                  ))}
                </View>

                <View style={[styles.jobList, { borderColor: colors.borderSubtle }]}>
                  {feedback.skipped.map((item, idx) => (
                    <Pressable
                      key={`${item.jobId}-${idx}`}
                      accessibilityRole="button"
                      accessibilityLabel={`Open ${item.title}`}
                      onPress={() => {
                        closeFeedback();
                        if (item.jobId > 0) router.push(asHref(`/(tabs)/jobs/${item.jobId}`));
                      }}
                      style={({ pressed }) => [
                        styles.reviewJobRow,
                        idx > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.borderSubtle },
                        pressed && { backgroundColor: colors.surfaceRowPressed },
                      ]}
                    >
                      <View style={styles.reviewJobBody}>
                        <ThemedText strong>
                          {item.title}
                          {item.company ? ` · ${item.company}` : ''}
                        </ThemedText>
                        <ThemedText variant="caption" tone="attention">
                          {item.reason}
                        </ThemedText>
                      </View>
                    </Pressable>
                  ))}
                </View>

                <ThemedText variant="caption" tone="secondary">
                  Skipped jobs stay in your selection so you can review them. Opening this summary does not retry them.
                </ThemedText>
              </View>
            ) : null}

            {feedback.runIds.length === 1 ? (
              <ActionButton
                label="View progress"
                onPress={() => {
                  const runId = feedback.runIds[0];
                  closeFeedback();
                  router.push(runDetailHref(runId));
                }}
              />
            ) : feedback.runIds.length > 1 ? (
              <ActionButton
                label="View progress"
                onPress={() => {
                  closeFeedback();
                  router.push(asHref('/(tabs)/home/runs'));
                }}
              />
            ) : null}
            <ActionButton
              label={feedback.skipped.length > 0 ? 'Back to jobs' : 'Done'}
              variant={feedback.runIds.length > 0 ? 'secondary' : 'primary'}
              onPress={closeFeedback}
            />
          </>
        ) : null}
      </RecessedBottomSheet>
    </ApplySheetContext.Provider>
  );
}

export default function JobsLayout() {
  const colors = useThemeColors();
  return (
    <ApplySheetProvider>
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }} />
    </ApplySheetProvider>
  );
}

export function TextField({ label, style, multiline, editable = true, ...rest }: TextInputProps & { label: string }) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.field}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={colors.inkTertiary}
        multiline={multiline}
        editable={editable}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        {...rest}
        style={[
          textVariants.body,
          !fontsLoaded && styles.systemFont,
          styles.input,
          multiline && styles.multiline,
          {
            color: editable ? colors.inkPrimary : colors.inkSecondary,
            backgroundColor: colors.canvasSunken,
            borderColor: focused ? colors.accent : colors.borderStrong,
          },
          style,
        ]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  field: { gap: spacing.micro },
  input: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    borderWidth: 1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  multiline: { minHeight: spacing.s8 * 3, paddingVertical: spacing.s2, textAlignVertical: 'top' },
  systemFont: { fontFamily: undefined },
  sheetHeader: { gap: spacing.micro },
  modeSection: { gap: spacing.s1 },
  modeRow: { flexDirection: 'row', gap: spacing.s1 },
  modeOption: {
    flex: 1,
    minHeight: layout.minTouchTarget + spacing.s1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.md,
    borderWidth: 1,
    borderCurve: BORDER_CURVE,
  },
  modeText: { flex: 1, minWidth: 0 },
  jobList: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  reviewJobRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s2,
    paddingVertical: spacing.s2,
    paddingHorizontal: spacing.micro,
  },
  miniMonogram: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  reviewJobBody: { flex: 1, minWidth: 0, gap: spacing.micro },
  routeRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  metaRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s1,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  feedbackHead: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  feedbackTitleRow: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  closeBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: -spacing.s1,
    marginEnd: -spacing.s1,
  },
  skippedSection: { gap: spacing.s2 },
  chipWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
});
