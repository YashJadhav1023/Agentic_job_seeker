import { FlashList } from '@shopify/flash-list';
import { router, useLocalSearchParams } from 'expo-router';
import {
  AlertTriangle,
  Briefcase,
  Check,
  ChevronDown,
  Copy,
  Mail,
  MessageCircle,
  MoreVertical,
  Phone,
  RefreshCw,
  Search,
  ShieldCheck,
  Square,
  SquareCheck,
  Users,
  X,
} from 'lucide-react-native';
import React, { memo, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  MatchBadge,
  RecessedBottomSheet,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';
import type { Job, JobSort } from '@/types';
import { formatSalaryRange, hapticSelection, platformLabel } from '@/utils';

import { DataGate, Panel, useGutter, useHasData } from '../home/_layout';
import {
  canApply,
  canSelectJob,
  jobCompanyInitials,
  jobRelativeDay,
  jobSiteWord,
  jobStatusLabel,
  jobUsefulReason,
  MAX_SELECTED_APPLICATIONS,
  needsEmployerLink,
  phoneHandoffUrl,
  useApplyReceipt,
} from './_layout';

type Bucket = 'to_apply' | 'need' | 'applied' | 'skipped';

const BUCKETS: ReadonlyArray<{ value: Bucket; label: string }> = [
  { value: 'to_apply', label: 'To apply' },
  { value: 'need', label: 'Need you' },
  { value: 'applied', label: 'Applied' },
  { value: 'skipped', label: 'Skipped' },
];

/** Exact disjoint server states behind each stage (zero duplicate statuses). */
const BUCKET_STATES: Record<Bucket, string[]> = {
  to_apply: ['new', 'scored', 'previewed', 'queued', 'running'],
  need: [
    'form_unconfirmed',
    'form_submitted',
    'requires_input',
    'human_check',
    'login_required',
    'needs_review',
    'no_contact',
    'blocked',
    'retryable',
    'failed',
    'error',
  ],
  applied: ['applied', 'already_applied', 'emailed', 'replied'],
  skipped: ['skip', 'closed', 'cancelled'],
};

const SORT_LABELS: Record<JobSort, string> = {
  newest: 'Newest',
  score: 'Best match',
};

function bucketOf(job: Job): Bucket {
  if (job.status === 'skip' || job.status === 'closed') return 'skipped';
  if (job.need) return 'need';
  if (job.status === 'failed' || job.status === 'error' || job.status === 'retryable') return 'need';
  const done =
    job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed' || job.status === 'replied';
  if (done) return job.submission_confirmed === true ? 'applied' : 'need';
  return 'to_apply';
}

function parseStageParam(stage?: string): Bucket {
  if (stage === 'need' || stage === 'review' || stage === 'failed') return 'need';
  if (stage === 'applied') return 'applied';
  if (stage === 'skipped' || stage === 'archived') return 'skipped';
  return 'to_apply';
}

function jobTimestampMs(job: Job): number {
  const raw = job.discovered_at || job.posted_at;
  if (!raw) return 0;
  const ts = new Date(raw).getTime();
  return Number.isFinite(ts) ? ts : 0;
}

function matchesQuery(job: Job, q: string): boolean {
  if (!q) return true;
  if (job.title.toLowerCase().includes(q)) return true;
  if (job.company.toLowerCase().includes(q)) return true;
  if (job.location.toLowerCase().includes(q)) return true;
  if (platformLabel(job.platform).toLowerCase().includes(q)) return true;
  if (job.reason && job.reason.toLowerCase().includes(q)) return true;
  if (job.stopped?.what && job.stopped.what.toLowerCase().includes(q)) return true;
  for (const s of job.matched_skills) {
    if (s.toLowerCase().includes(q)) return true;
  }
  return false;
}

function monogramSlot(company: string): 0 | 1 | 2 | 3 {
  let hash = 0;
  for (let i = 0; i < company.length; i += 1) {
    hash = (hash * 31 + company.charCodeAt(i)) | 0;
  }
  return (Math.abs(hash) % 4) as 0 | 1 | 2 | 3;
}

interface JobRowProps {
  job: Job;
  selected: boolean;
  selecting: boolean;
  bucket: Bucket;
  gutterStyle: ReturnType<typeof useGutter>;
  onOpen: (id: number) => void;
  onToggleSelect: (id: number) => void;
  onSkip: (id: number) => void;
  onApply: (job: Job) => void;
}

const JobRow = memo(function JobRow({
  job,
  selected,
  selecting,
  bucket,
  gutterStyle,
  onOpen,
  onToggleSelect,
  onSkip,
  onApply,
}: JobRowProps) {
  const { colors } = useTheme();
  const isPhoneHandoff = phoneHandoffUrl(job) !== null;
  const isMissingLink = needsEmployerLink(job);
  const isPractice = job.status === 'previewed';
  const isDuplicate = Boolean(job.duplicate_of?.job_id || job.duplicate_of?.message);
  const busy = job.status === 'running' || job.status === 'queued';
  const applicable = canApply(job);
  const selectable = canSelectJob(job);
  const isFailed = job.status === 'failed' || job.status === 'error';
  const isConfirmedApplied =
    (job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed' || job.status === 'replied') &&
    job.submission_confirmed === true;

  const reasonLine =
    job.need || isFailed || job.status === 'retryable'
      ? jobUsefulReason(job)
      : job.duplicate_of?.message ?? '';

  const showStatusChip =
    isPhoneHandoff ||
    isMissingLink ||
    isPractice ||
    isFailed ||
    Boolean(job.need) ||
    busy ||
    isConfirmedApplied ||
    job.status === 'retryable' ||
    job.status === 'skip' ||
    job.status === 'closed' ||
    job.status === 'emailed';

  const statusTone = isConfirmedApplied
    ? 'verified'
    : isFailed
      ? 'danger'
      : isPhoneHandoff || isMissingLink || job.need || job.status === 'retryable'
        ? 'attention'
        : busy
          ? 'accent'
          : 'neutral';

  const statusIcon = isPhoneHandoff
    ? Phone
    : isPractice
      ? ShieldCheck
      : isMissingLink
        ? AlertTriangle
        : undefined;

  const foundDay = !showStatusChip ? jobRelativeDay(job) : '';
  const experience = job.experience_range && job.experience_range !== 'Not stated' ? job.experience_range : '';
  const facts = [jobSiteWord(job), foundDay, experience].filter(Boolean).join(' · ');

  const monoSlot = monogramSlot(job.company);
  const monoPalette = [
    { bg: colors.accentSoft, ink: colors.accentInk },
    { bg: colors.verifiedSoft, ink: colors.verifiedInk },
    { bg: colors.attentionSoft, ink: colors.attentionInk },
    { bg: colors.practiceBg, ink: colors.practiceInk },
  ][monoSlot];

  const Box = selected ? SquareCheck : Square;

  const handlePress = () => {
    if (selecting && selectable) {
      hapticSelection();
      onToggleSelect(job.id);
    } else {
      onOpen(job.id);
    }
  };

  const handleLongPress = selectable
    ? () => {
        hapticSelection();
        onToggleSelect(job.id);
      }
    : undefined;

  return (
    <View style={gutterStyle}>
      <Panel style={selected ? { borderWidth: 1, borderColor: colors.accent } : undefined}>
        <Pressable
          accessibilityRole={selecting && selectable ? 'checkbox' : 'button'}
          accessibilityState={selecting && selectable ? { checked: selected } : undefined}
          accessibilityLabel={
            selecting && selectable
              ? `Select ${job.title} at ${job.company}`
              : `Open ${job.title} at ${job.company}`
          }
          onPress={handlePress}
          onLongPress={handleLongPress}
          style={({ pressed }) => [styles.cardTop, pressed && { backgroundColor: colors.surfaceRowPressed }]}
        >
          {/* Crisp company monogram circle */}
          <View style={[styles.monogram, { backgroundColor: monoPalette.bg }]}>
            <ThemedText variant="caption" strong color={monoPalette.ink}>
              {jobCompanyInitials(job.company)}
            </ThemedText>
          </View>

          <View style={styles.cardBody}>
            <View style={styles.titleRow}>
              <ThemedText strong numberOfLines={2} style={styles.flex}>
                {job.title}
              </ThemedText>
              {selecting && (selectable || selected) ? (
                <View style={styles.checkWrap}>
                  <Box
                    size={layout.iconMd}
                    strokeWidth={1.75}
                    color={selected ? colors.accent : colors.inkSecondary}
                  />
                </View>
              ) : null}
            </View>

            <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
              {[job.company, job.location].filter(Boolean).join(' · ')}
            </ThemedText>

            <View style={styles.metaLine}>
              <ThemedText variant="caption" tone="secondary" tnum>
                {formatSalaryRange(job.salary)}
              </ThemedText>
              {facts ? (
                <ThemedText variant="caption" tone="tertiary" numberOfLines={1} style={styles.flex}>
                  {`· ${facts}`}
                </ThemedText>
              ) : null}
            </View>
          </View>
        </Pressable>

        <View style={styles.chips}>
          <MatchBadge score={job.score} />
          {showStatusChip ? (
            <StatusChip tone={statusTone} icon={statusIcon} label={jobStatusLabel(job)} />
          ) : (
            <StatusChip icon={Briefcase} label={platformLabel(job.platform)} />
          )}
          {isDuplicate ? (
            <StatusChip
              tone="attention"
              icon={Copy}
              label={job.duplicate_of?.job_id ? `Duplicate of #${job.duplicate_of.job_id}` : 'Duplicate'}
            />
          ) : null}
          {isPhoneHandoff && jobStatusLabel(job) !== 'Apply on phone' ? (
            <StatusChip tone="attention" icon={Phone} label="Apply on phone" />
          ) : null}
        </View>

        {reasonLine ? (
          <ThemedText
            variant="caption"
            color={isFailed ? colors.dangerInk : colors.attentionInk}
            numberOfLines={2}
          >
            {reasonLine}
          </ThemedText>
        ) : null}

        {!selecting ? (
          <View style={styles.actions}>
            <ActionButton
              dense
              label="View"
              variant="secondary"
              accessibilityLabel={`View ${job.title}`}
              style={styles.flex}
              onPress={() => onOpen(job.id)}
            />
            {!busy && (bucket === 'to_apply' || bucket === 'need') ? (
              <ActionButton
                dense
                label="Skip"
                variant="quiet"
                accessibilityLabel={`Skip ${job.title}`}
                style={styles.flex}
                onPress={() => onSkip(job.id)}
              />
            ) : null}
            {applicable ? (
              <ActionButton
                dense
                label="Apply"
                accessibilityLabel={`Apply to ${job.company}`}
                style={styles.flex}
                onPress={() => onApply(job)}
              />
            ) : null}
          </View>
        ) : null}
      </Panel>
    </View>
  );
});

export default function JobsScreen() {
  const { colors, fontsLoaded, isDark } = useTheme();
  const params = useLocalSearchParams<{ run_id?: string; stage?: string }>();

  const slice = useStoreSelector(
    (s) => ({
      jobs: s.jobs,
      selectedJobIds: s.selectedJobIds,
      unreadRepliesCount: s.unreadRepliesCount,
      jobsPage: s.jobsPage,
      jobTotals: s.jobTotals,
      pendingReviewCount: s.pendingReviewCount,
      liveApi: s.liveApi,
    }),
    shallowEqual
  );

  const actions = useStoreSelector(
    (s) => ({
      toggleSelectJob: s.toggleSelectJob,
      selectMultipleJobs: s.selectMultipleJobs,
      clearSelectedJobs: s.clearSelectedJobs,
      skipJob: s.skipJob,
      loadJobsBucket: s.loadJobsBucket,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );

  const apply = useApplyReceipt();
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();

  const [bucket, setBucket] = useState<Bucket>(() => parseStageParam(params.stage));
  const [sort, setSort] = useState<JobSort>('newest');
  const [runId, setRunId] = useState<string | undefined>(() => params.run_id?.trim() || undefined);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const deferredSearchQuery = useDeferredValue(searchQuery);
  const [hideLowFit, setHideLowFit] = useState(false);
  const [picking, setPicking] = useState(false);
  const [sortSheetOpen, setSortSheetOpen] = useState(false);
  const [moreSheetOpen, setMoreSheetOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [limitNote, setLimitNote] = useState<string | null>(null);

  const lastStageTotalsRef = useRef<Record<string, number>>({});

  // Sync route query params if navigated from Runs / Home with run_id or stage.
  useEffect(() => {
    if (params.stage) {
      setBucket(parseStageParam(params.stage));
    }
  }, [params.stage]);

  useEffect(() => {
    const nextRun = params.run_id?.trim() || undefined;
    setRunId(nextRun);
    if (nextRun && !params.stage) setBucket('to_apply');
  }, [params.run_id, params.stage]);

  const { jobs, selectedJobIds, unreadRepliesCount, jobsPage, jobTotals, pendingReviewCount, liveApi } = slice;
  const { toggleSelectJob, selectMultipleJobs, clearSelectedJobs, skipJob, loadJobsBucket, syncNow } = actions;

  const paged = jobsPage !== null;
  const selecting = picking || selectedJobIds.length > 0;
  const searching = searchOpen || searchQuery.length > 0;

  // Fetch active bucket from server with exact sort & explicit runId (null clears previous run filter).
  useEffect(() => {
    if (liveApi && paged) {
      void loadJobsBucket(bucket, BUCKET_STATES[bucket], false, { sort, runId: runId ?? null });
    }
  }, [bucket, sort, runId, liveApi, paged, loadJobsBucket]);

  // Cache server total per runId|bucket so counts don't flicker while switching tabs/sorting.
  useEffect(() => {
    if (!liveApi || !jobsPage || typeof jobsPage.total !== 'number') return;
    if (jobsPage.key === bucket && (jobsPage.runId ?? '') === (runId ?? '')) {
      lastStageTotalsRef.current[`${runId ?? ''}|${bucket}`] = jobsPage.total;
    }
  }, [liveApi, jobsPage, bucket, runId]);

  const selectedSet = useMemo(() => new Set(selectedJobIds), [selectedJobIds]);

  const runMismatch = Boolean(liveApi && runId && (jobsPage?.runId ?? '') !== runId);
  const runLoading = Boolean(liveApi && runId && (runMismatch || jobsPage?.loading) && jobs.length === 0);

  // Single-pass bucket partitioning & counting (isolated to runId results when run-filtered).
  const { bucketJobs, bucketCounts, lowMatchCount } = useMemo(() => {
    const partitioned: Record<Bucket, Job[]> = {
      to_apply: [],
      need: [],
      applied: [],
      skipped: [],
    };
    const counts: Record<Bucket, number> = {
      to_apply: 0,
      need: 0,
      applied: 0,
      skipped: 0,
    };
    let low = 0;

    if (runMismatch) {
      return { bucketJobs: partitioned, bucketCounts: counts, lowMatchCount: low };
    }

    for (const job of jobs) {
      if (!liveApi && runId && job.active_run_id !== runId) continue;
      const b = bucketOf(job);
      counts[b] += 1;
      partitioned[b].push(job);
      if (b === bucket && job.score < 50) low += 1;
    }

    return { bucketJobs: partitioned, bucketCounts: counts, lowMatchCount: low };
  }, [jobs, bucket, runMismatch, liveApi, runId]);

  // Exact server totals per stage.
  const stageTotals = useMemo(() => {
    const resolve = (stage: Bucket): number => {
      if (!liveApi) return bucketCounts[stage];
      if (stage === 'need' && !runId) return pendingReviewCount;
      if (jobsPage?.key === stage && (jobsPage.runId ?? '') === (runId ?? '') && typeof jobsPage.total === 'number') {
        return jobsPage.total;
      }
      const cached = lastStageTotalsRef.current[`${runId ?? ''}|${stage}`];
      if (typeof cached === 'number') return cached;
      if (!runId && typeof jobTotals[stage] === 'number') return jobTotals[stage];
      if (!runId) {
        let sum = 0;
        let sawAny = false;
        for (const st of BUCKET_STATES[stage]) {
          if (typeof jobTotals[st] === 'number') {
            sum += jobTotals[st];
            sawAny = true;
          }
        }
        if (sawAny) return sum;
      }
      return bucketCounts[stage];
    };
    return {
      to_apply: resolve('to_apply'),
      need: resolve('need'),
      applied: resolve('applied'),
      skipped: resolve('skipped'),
    };
  }, [liveApi, bucketCounts, pendingReviewCount, jobsPage, runId, jobTotals]);

  const visible = useMemo(() => {
    const q = deferredSearchQuery.trim().toLowerCase();
    const list = bucketJobs[bucket].filter((job) => {
      if (hideLowFit && job.score < 50) return false;
      return matchesQuery(job, q);
    });
    const sorted = [...list];
    if (sort === 'score') {
      sorted.sort((a, b) => b.score - a.score || jobTimestampMs(b) - jobTimestampMs(a));
    } else {
      sorted.sort((a, b) => jobTimestampMs(b) - jobTimestampMs(a) || b.score - a.score);
    }
    return sorted;
  }, [bucketJobs, bucket, hideLowFit, deferredSearchQuery, sort]);

  const eligibleVisible = useMemo(() => visible.filter(canSelectJob), [visible]);
  const selectedJobs = useMemo(() => {
    const byId = new Map(jobs.map((j) => [j.id, j]));
    return selectedJobIds.map((id) => byId.get(id)).filter((j): j is Job => Boolean(j));
  }, [jobs, selectedJobIds]);

  const allEligibleSelected =
    eligibleVisible.length > 0 &&
    eligibleVisible.slice(0, MAX_SELECTED_APPLICATIONS).every((j) => selectedSet.has(j.id));

  const activeTotal = stageTotals[bucket];
  const showingStart = visible.length === 0 ? 0 : 1;
  const showingEnd = visible.length;
  const rangeSummary = runMismatch
    ? 'Loading run jobs…'
    : visible.length === 0
      ? `0 of ${activeTotal} jobs`
      : deferredSearchQuery.trim() || hideLowFit
        ? `${visible.length} shown of ${activeTotal} jobs`
        : `${showingStart}–${showingEnd} of ${activeTotal} jobs`;

  const more = Boolean(
    liveApi &&
      jobsPage?.key === bucket &&
      (jobsPage.runId ?? '') === (runId ?? '') &&
      (jobsPage.hasMore || jobsPage.loading)
  );

  const openPath = useCallback((path: string) => router.push(asHref(path)), []);
  const openJob = useCallback((id: number) => router.push(asHref(`/(tabs)/jobs/${id}`)), []);

  const handleToggleSelect = useCallback(
    (jobId: number) => {
      if (!selectedSet.has(jobId) && selectedJobIds.length >= MAX_SELECTED_APPLICATIONS) {
        setLimitNote(`Select ${MAX_SELECTED_APPLICATIONS} or fewer jobs at a time.`);
        return;
      }
      setLimitNote(null);
      setPicking(true);
      toggleSelectJob(jobId);
    },
    [selectedSet, selectedJobIds.length, toggleSelectJob]
  );

  const handleSelectAll = useCallback(() => {
    setLimitNote(null);
    if (allEligibleSelected) {
      clearSelectedJobs();
      setPicking(true);
      return;
    }
    const capped = eligibleVisible.slice(0, MAX_SELECTED_APPLICATIONS).map((j) => j.id);
    if (eligibleVisible.length > MAX_SELECTED_APPLICATIONS) {
      setLimitNote(`Selected the first ${MAX_SELECTED_APPLICATIONS} jobs (batch cap).`);
    }
    setPicking(true);
    selectMultipleJobs(capped);
  }, [allEligibleSelected, eligibleVisible, clearSelectedJobs, selectMultipleJobs]);

  const handleCancelSelection = useCallback(() => {
    setLimitNote(null);
    setPicking(false);
    clearSelectedJobs();
  }, [clearSelectedJobs]);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
      if (liveApi) {
        await loadJobsBucket(bucket, BUCKET_STATES[bucket], false, { sort, runId: runId ?? null });
      }
    } finally {
      setRefreshing(false);
    }
  }, [syncNow, liveApi, loadJobsBucket, bucket, sort, runId]);

  const handleStageChange = useCallback(
    (next: Bucket) => {
      hapticSelection();
      setLimitNote(null);
      setPicking(false);
      clearSelectedJobs();
      setBucket(next);
    },
    [clearSelectedJobs]
  );

  const handleApplyOne = useCallback((job: Job) => apply(job), [apply]);
  const handleApplyBatch = useCallback(() => {
    if (selectedJobs.length === 0) return;
    if (selectedJobs.length > MAX_SELECTED_APPLICATIONS) {
      setLimitNote(`Select ${MAX_SELECTED_APPLICATIONS} or fewer jobs at a time.`);
      return;
    }
    apply(selectedJobs, {
      onDone: () => {
        setPicking(false);
      },
    });
  }, [selectedJobs, apply]);

  const extraData = useMemo(
    () => ({ selectedSet, selecting, bucket, colors }),
    [selectedSet, selecting, bucket, colors]
  );

  const renderItem = useCallback(
    ({ item }: { item: Job }) => (
      <JobRow
        job={item}
        selected={selectedSet.has(item.id)}
        selecting={selecting}
        bucket={bucket}
        gutterStyle={gutter}
        onOpen={openJob}
        onToggleSelect={handleToggleSelect}
        onSkip={skipJob}
        onApply={handleApplyOne}
      />
    ),
    [selectedSet, selecting, bucket, gutter, openJob, handleToggleSelect, skipJob, handleApplyOne]
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={hasData ? visible : []}
        extraData={extraData}
        keyExtractor={(job) => String(job.id)}
        estimatedItemSize={172}
        refreshing={refreshing}
        onRefresh={() => void handleRefresh()}
        contentContainerStyle={{ paddingBottom: bottom }}
        ItemSeparatorComponent={Separator}
        keyboardShouldPersistTaps="handled"
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader
              title="Jobs"
              trailing={
                <View style={styles.headerActions}>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={searching ? 'Close search' : 'Search this list'}
                    hitSlop={spacing.micro}
                    onPress={() => {
                      if (searching && !searchQuery) setSearchOpen(false);
                      else if (searching) {
                        setSearchQuery('');
                        setSearchOpen(false);
                      } else {
                        setSearchOpen(true);
                      }
                    }}
                    style={styles.iconBtn}
                  >
                    {searching ? (
                      <X size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
                    ) : (
                      <Search size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
                    )}
                  </Pressable>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel="More options"
                    hitSlop={spacing.micro}
                    onPress={() => setMoreSheetOpen(true)}
                    style={styles.iconBtn}
                  >
                    <MoreVertical size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
                  </Pressable>
                </View>
              }
            >
              {/* Single-row horizontal scrolling quick links */}
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={styles.hScrollRow}
              >
                <ActionButton
                  dense
                  label="Find jobs"
                  icon={Search}
                  onPress={() => openPath('/(tabs)/search')}
                />
                <ActionButton
                  dense
                  label={unreadRepliesCount > 0 ? `Replies (${unreadRepliesCount})` : 'Replies'}
                  icon={Mail}
                  variant="secondary"
                  onPress={() => openPath('/replies')}
                />
                <ActionButton
                  dense
                  label="Contacts"
                  icon={Users}
                  variant="secondary"
                  onPress={() => openPath('/contacts')}
                />
                <ActionButton
                  dense
                  label="WhatsApp"
                  icon={MessageCircle}
                  variant="secondary"
                  onPress={() => openPath('/whatsapp')}
                />
              </ScrollView>
            </HeroHeader>

            {/* Single-row horizontal scrolling stage chips with exact server totals */}
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={[gutter, styles.hScrollRow]}
            >
              {BUCKETS.map((b) => {
                const on = bucket === b.value;
                const count = stageTotals[b.value];
                const isNeedBadge = b.value === 'need' && count > 0;
                return (
                  <Pressable
                    key={b.value}
                    accessibilityRole="button"
                    accessibilityState={{ selected: on }}
                    accessibilityLabel={`${b.label}, ${count}`}
                    onPress={() => handleStageChange(b.value)}
                    style={[
                      styles.stageChip,
                      {
                        backgroundColor: on
                          ? colors.accent
                          : isNeedBadge
                            ? colors.attentionSoft
                            : colors.surfacePanel,
                        borderColor: on
                          ? colors.accent
                          : isNeedBadge
                            ? colors.attentionBorder
                            : colors.borderSubtle,
                      },
                    ]}
                  >
                    <ThemedText
                      variant="caption"
                      strong={on || isNeedBadge}
                      color={on ? colors.onAccent : isNeedBadge ? colors.attentionInk : colors.inkSecondary}
                    >
                      {b.label}
                    </ThemedText>
                    <View
                      style={[
                        styles.countPill,
                        {
                          backgroundColor: on
                            ? isDark
                              ? 'rgba(11, 22, 16, 0.16)'
                              : 'rgba(248, 245, 238, 0.22)'
                            : isNeedBadge
                              ? colors.surface
                              : colors.canvasSunken,
                        },
                      ]}
                    >
                      <ThemedText
                        variant="caption"
                        strong
                        tnum
                        color={on ? colors.onAccent : isNeedBadge ? colors.attentionInk : colors.inkPrimary}
                        style={styles.countText}
                      >
                        {String(count)}
                      </ThemedText>
                    </View>
                  </Pressable>
                );
              })}
            </ScrollView>

            <View style={[gutter, styles.controlsStack]}>
              {/* Inline Search input when toggled */}
              {searching ? (
                <View
                  style={[
                    styles.searchBar,
                    { backgroundColor: colors.canvasSunken, borderColor: colors.borderStrong },
                  ]}
                >
                  <Search size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
                  <TextInput
                    accessibilityLabel="Filter jobs in this list"
                    placeholder="Filter by title, company, skill, city..."
                    placeholderTextColor={colors.inkTertiary}
                    value={searchQuery}
                    onChangeText={setSearchQuery}
                    autoFocus={!searchQuery}
                    returnKeyType="search"
                    style={[
                      textVariants.body,
                      !fontsLoaded && styles.systemFont,
                      styles.searchInput,
                      { color: colors.inkPrimary },
                    ]}
                  />
                  {searchQuery ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel="Clear search text"
                      onPress={() => setSearchQuery('')}
                      hitSlop={spacing.micro}
                    >
                      <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                    </Pressable>
                  ) : null}
                </View>
              ) : null}

              {/* Active run_id filter chip & low-fit indicator */}
              {runId || hideLowFit ? (
                <View style={styles.activeFilterRow}>
                  {runId ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`Remove run filter ${runId}`}
                      onPress={() => {
                        setPicking(false);
                        clearSelectedJobs();
                        setRunId(undefined);
                        router.setParams({ run_id: '' });
                      }}
                      style={[
                        styles.filterChip,
                        { backgroundColor: colors.accentSoft, borderColor: colors.accent },
                      ]}
                    >
                      <ThemedText variant="caption" strong mono color={colors.accentInk}>
                        {`Run: ${runId.length > 14 ? `${runId.slice(0, 12)}…` : runId}`}
                      </ThemedText>
                      <X size={14} strokeWidth={2} color={colors.accentInk} />
                    </Pressable>
                  ) : null}
                  {hideLowFit ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel="Show low matches under 50"
                      onPress={() => setHideLowFit(false)}
                      style={[
                        styles.filterChip,
                        { backgroundColor: colors.practiceBg, borderColor: colors.borderSubtle },
                      ]}
                    >
                      <ThemedText variant="caption" strong color={colors.practiceInk}>
                        Hiding &lt;50%
                      </ThemedText>
                      <X size={14} strokeWidth={2} color={colors.practiceInk} />
                    </Pressable>
                  ) : null}
                </View>
              ) : null}

              {/* Toolbar: Sort / Range / Select mode */}
              {hasData ? (
                selecting ? (
                  <View style={[styles.selectBar, { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle }]}>
                    <View style={styles.selectTop}>
                      <ThemedText strong tnum>
                        {`${selectedJobIds.length} selected`}
                      </ThemedText>
                      <View style={styles.selectLinks}>
                        <ActionButton
                          dense
                          label={
                            allEligibleSelected
                              ? 'Clear'
                              : eligibleVisible.length > MAX_SELECTED_APPLICATIONS
                                ? `Select ${MAX_SELECTED_APPLICATIONS}`
                                : 'Select all'
                          }
                          variant="quiet"
                          onPress={handleSelectAll}
                        />
                        <ActionButton
                          dense
                          label="Cancel"
                          variant="quiet"
                          onPress={handleCancelSelection}
                        />
                      </View>
                    </View>
                    {limitNote ? (
                      <ThemedText variant="caption" tone="attention">
                        {limitNote}
                      </ThemedText>
                    ) : null}
                    <ActionButton
                      dense
                      label={`Apply (${selectedJobs.length})`}
                      disabled={selectedJobs.length === 0}
                      onPress={handleApplyBatch}
                    />
                  </View>
                ) : (
                  <View style={styles.toolbarRow}>
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`Sort jobs, currently ${SORT_LABELS[sort]}`}
                      onPress={() => setSortSheetOpen(true)}
                      hitSlop={spacing.micro}
                      style={styles.sortBtn}
                    >
                      <ThemedText variant="caption" strong color={colors.accentInkOnCanvas}>
                        {SORT_LABELS[sort]}
                      </ThemedText>
                      <ChevronDown size={16} strokeWidth={2} color={colors.accentInkOnCanvas} />
                    </Pressable>

                    <ThemedText variant="caption" tone="secondary" tnum style={styles.rangeText}>
                      {rangeSummary}
                    </ThemedText>

                    {eligibleVisible.length > 0 ? (
                      <Pressable
                        accessibilityRole="button"
                        accessibilityLabel="Select several jobs"
                        hitSlop={spacing.micro}
                        onPress={() => setPicking(true)}
                        style={styles.selectLink}
                      >
                        <ThemedText variant="caption" strong color={colors.accentInkOnCanvas}>
                          Select
                        </ThemedText>
                      </Pressable>
                    ) : null}
                  </View>
                )
              ) : null}

              <DataGate emptyTitle="No jobs yet" emptyMessage="Search the boards to fill your pipeline." />
            </View>
          </View>
        }
        renderItem={renderItem}
        ListFooterComponent={
          hasData && more ? (
            <View style={[gutter, styles.footer]}>
              <ActionButton
                label={jobsPage?.loading ? 'Loading more jobs' : 'Load more'}
                variant="secondary"
                disabled={Boolean(jobsPage?.loading)}
                loading={Boolean(jobsPage?.loading)}
                onPress={() => void loadJobsBucket(bucket, BUCKET_STATES[bucket], true, { sort, runId: runId ?? null })}
              />
            </View>
          ) : null
        }
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              {runMismatch || runLoading ? (
                <StateView state="loading" skeleton="list" />
              ) : (
                <StateView
                  state="empty"
                  title={
                    deferredSearchQuery.trim()
                      ? 'No matches in this list'
                      : hideLowFit && lowMatchCount > 0
                        ? 'Only low matches here'
                        : bucket === 'applied'
                          ? 'No applications yet'
                          : bucket === 'need'
                            ? 'Nothing needs you'
                            : bucket === 'skipped'
                              ? 'No skipped or closed jobs'
                              : 'No jobs to apply to right now'
                  }
                  message={
                    deferredSearchQuery.trim()
                      ? 'Try another word or clear the search filter.'
                      : hideLowFit && lowMatchCount > 0
                        ? `${lowMatchCount} low match${lowMatchCount === 1 ? ' is' : 'es are'} hidden.`
                        : 'Pick another stage or search for more roles.'
                  }
                  actionLabel={
                    deferredSearchQuery.trim()
                      ? 'Clear search'
                      : hideLowFit && lowMatchCount > 0
                        ? 'Show them'
                        : 'Find jobs'
                  }
                  onAction={
                    deferredSearchQuery.trim()
                      ? () => setSearchQuery('')
                      : hideLowFit && lowMatchCount > 0
                        ? () => setHideLowFit(false)
                        : () => openPath('/(tabs)/search')
                  }
                />
              )}
            </View>
          ) : null
        }
      />

      {/* Pinned status bar scrim so scrolled cards never bleed behind system clock */}
      <StatusBarScrim tone="panel" />

      {/* Sort Picker Bottom Sheet */}
      <RecessedBottomSheet visible={sortSheetOpen} onClose={() => setSortSheetOpen(false)}>
        <ThemedText variant="title" accessibilityRole="header">
          Sort jobs
        </ThemedText>
        <HairlineGroup>
          {(['newest', 'score'] as const).map((option) => (
            <HairlineRow
              key={option}
              title={SORT_LABELS[option]}
              subtitle={option === 'newest' ? 'Most recently discovered first' : 'Highest resume match score first'}
              selected={sort === option}
              onPress={() => {
                hapticSelection();
                setSort(option);
                setSortSheetOpen(false);
              }}
            />
          ))}
        </HairlineGroup>
      </RecessedBottomSheet>

      {/* More Menu Bottom Sheet */}
      <RecessedBottomSheet visible={moreSheetOpen} onClose={() => setMoreSheetOpen(false)}>
        <ThemedText variant="title" accessibilityRole="header">
          Jobs options
        </ThemedText>
        <HairlineGroup>
          <HairlineRow
            title="Refresh"
            subtitle="Pull latest jobs and review items"
            icon={RefreshCw}
            onPress={() => {
              setMoreSheetOpen(false);
              void handleRefresh();
            }}
          />
          <HairlineRow
            title="Find jobs"
            subtitle="Run a multi-board or career scan"
            icon={Search}
            onPress={() => {
              setMoreSheetOpen(false);
              openPath('/(tabs)/search');
            }}
          />
          <HairlineRow
            title={
              lowMatchCount > 0 ? `Hide low matches (<50) · ${lowMatchCount}` : 'Hide low matches (<50)'
            }
            subtitle="Filter out roles scored below 50%"
            trailing={
              <View
                style={[
                  styles.checkboxBox,
                  {
                    borderColor: hideLowFit ? colors.accent : colors.borderStrong,
                    backgroundColor: hideLowFit ? colors.accent : 'transparent',
                  },
                ]}
              >
                {hideLowFit ? <Check size={14} strokeWidth={2.5} color={colors.onAccent} /> : null}
              </View>
            }
            onPress={() => {
              hapticSelection();
              setHideLowFit((prev) => !prev);
            }}
          />
          <HairlineRow
            title="Select several"
            subtitle={`Pick up to ${MAX_SELECTED_APPLICATIONS} jobs for one batch`}
            icon={SquareCheck}
            disabled={eligibleVisible.length === 0}
            onPress={() => {
              setMoreSheetOpen(false);
              setPicking(true);
            }}
          />
        </HairlineGroup>
      </RecessedBottomSheet>
    </View>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  flex: { flex: 1, minWidth: 0 },
  header: { gap: spacing.s1, paddingBottom: spacing.s1 },
  headerActions: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  iconBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.full,
  },
  hScrollRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
  },
  stageChip: {
    minHeight: layout.pillVisualHeight,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingStart: spacing.s2,
    paddingEnd: spacing.s1,
    borderRadius: radius.full,
    borderWidth: 1,
  },
  countPill: {
    minWidth: spacing.s3,
    paddingHorizontal: spacing.s1,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  countText: { includeFontPadding: false },
  controlsStack: { gap: spacing.s1 },
  searchBar: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    borderRadius: radius.md,
    borderWidth: 1,
    borderCurve: BORDER_CURVE,
  },
  searchInput: { flex: 1, minWidth: 0, paddingVertical: spacing.s1 },
  systemFont: { fontFamily: undefined },
  activeFilterRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  filterChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingHorizontal: spacing.s1 + spacing.micro,
    paddingVertical: spacing.micro,
    borderRadius: radius.full,
    borderWidth: 1,
  },
  toolbarRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.s1,
    minHeight: layout.pillVisualHeight,
  },
  sortBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingVertical: spacing.micro,
  },
  rangeText: { flex: 1, textAlign: 'center' },
  selectLink: { paddingVertical: spacing.micro, paddingStart: spacing.s1 },
  selectBar: {
    padding: spacing.s2,
    gap: spacing.s1,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  selectTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.s1,
  },
  selectLinks: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  separator: { height: spacing.s1 },
  footer: { paddingTop: spacing.s2 },
  cardTop: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s2,
    borderRadius: radius.md,
  },
  monogram: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cardBody: { flex: 1, minWidth: 0, gap: spacing.micro },
  titleRow: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  checkWrap: { paddingStart: spacing.micro },
  metaLine: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  checkboxBox: {
    width: 22,
    height: 22,
    borderRadius: 6,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
