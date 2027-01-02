import { router, useLocalSearchParams } from 'expo-router';
import { Eye, EyeOff, Share2, Square } from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, ScrollView, Share, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { RunOutcomeRow } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, RUN_STATUS_WORD, useHasData } from '../_layout';

const LOG_LATEST = 25;
const ERROR_LINE_RE = /\b(error|err|fail|failed|exception|traceback|warn|warning|blocked|denied|timeout)\b/i;

type LogFilter = 'latest' | 'all' | 'errors';

const OUTCOME_WORD: Record<RunOutcomeRow['status'], string> = {
  applied: 'Applied',
  queued: 'Queued',
  needs_input: 'Needs your input',
  failed: 'Failed',
  skipped: 'Skipped',
  unconfirmed: 'Not confirmed',
};

export default function RunDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors } = useTheme();
  const {
    summary,
    detail,
    hidden,
    openReceipt,
    cancelRun,
    dismissRunPill,
    restoreRunPill,
    liveApi,
    loadRunDetail,
  } = useStoreSelector(
    (s) => ({
      summary: s.runs.find((r) => r.run_id === id),
      detail: s.runDetails[id],
      hidden: s.dismissedRunIds.includes(id),
      openReceipt: s.openReceipt,
      cancelRun: s.cancelRun,
      dismissRunPill: s.dismissRunPill,
      restoreRunPill: s.restoreRunPill,
      liveApi: s.liveApi,
      loadRunDetail: s.loadRunDetail,
    }),
    shallowEqual
  );
  const hasData = useHasData();
  const [logFilter, setLogFilter] = useState<LogFilter>('latest');
  const logScrollRef = useRef<ScrollView>(null);

  // The summary list is the live status; detail adds logs and outcomes.
  const run = useMemo(
    () =>
      detail && summary
        ? {
            ...detail,
            ...summary,
            ...(liveApi ? { done: detail.done, total: detail.total } : null),
          }
        : undefined,
    [detail, summary, liveApi]
  );
  const status = summary?.status;

  useEffect(() => {
    if (liveApi) loadRunDetail(id);
  }, [id, liveApi, loadRunDetail, status]);

  const allLogs = run?.logs ?? [];
  const errorLogs = useMemo(() => allLogs.filter((line) => ERROR_LINE_RE.test(line)), [allLogs]);
  const visibleLogs = useMemo(() => {
    if (logFilter === 'latest') return allLogs.slice(-LOG_LATEST);
    if (logFilter === 'errors') return errorLogs;
    return allLogs;
  }, [allLogs, errorLogs, logFilter]);
  const visibleLogText = useMemo(() => visibleLogs.join('\n'), [visibleLogs]);

  const scrollLogsToEnd = useCallback(() => {
    if (logFilter === 'latest') {
      logScrollRef.current?.scrollToEnd({ animated: false });
    }
  }, [logFilter]);

  useEffect(() => {
    if (logFilter === 'latest' && visibleLogs.length > 0) {
      const timer = setTimeout(scrollLogsToEnd, 40);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [logFilter, visibleLogs.length, scrollLogsToEnd]);

  const shareLogs = useCallback(() => {
    if (!run || visibleLogs.length === 0) return;
    void Share.share({
      title: `${run.title} log`,
      message: visibleLogText,
    }).catch(() => {});
  }, [run, visibleLogs.length, visibleLogText]);

  const stop = () => {
    if (!run) return;
    openReceipt({
      id: `cancel_run:${run.run_id}`,
      title: `Stop ${run.title}`,
      subtitle: 'Remaining items will not run. Anything already sent stays sent.',
      slideLabel: 'Slide to stop run',
      fallbackButtonLabel: 'Stop this run',
      verifiedTitle: 'Run stopped',
      tone: 'danger',
      details: [
        { label: 'Run ID', value: run.run_id, mono: true, selectable: true },
        { label: 'Progress', value: `${run.done}/${run.total}`, tnum: true },
        { label: 'Answers', value: run.answers_kept ? 'Kept' : 'Not saved' },
      ],
      onConfirm: async () => {
        void cancelRun(run.run_id);
        return { status: 'verified', title: 'Run stopped', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });
  };

  return (
    <ScreenScroll
      header={
        <HeroHeader title={hasData && run ? run.title : 'Run detail'} onBack={goBack}>
          {hasData && run ? (
            <View style={styles.heroMetaRow}>
              <ThemedText variant="display" tnum>
                {`${run.done}/${run.total}`}
              </ThemedText>
              <StatusChip
                tone={run.status === 'failed' ? 'danger' : run.status === 'running' ? 'accent' : 'neutral'}
                label={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' · Practice' : ''}`}
              />
              <ThemedText variant="caption" tone="secondary" tnum>
                {`Updated ${formatRelativeTime(run.updated_at)}`}
              </ThemedText>
            </View>
          ) : null}
        </HeroHeader>
      }
    >
      <DataGate emptyTitle="No run details" emptyMessage="Logs show after the run starts.">
        {!run ? (
          <StateView
            state="empty"
            title="Run not found"
            message="It may have aged out of history."
            actionLabel="See all runs"
            onAction={() => router.replace(asHref('/(tabs)/runs'))}
          />
        ) : (
          <>
            {run.summary_note ? (
              <ThemedText variant="caption" tone="secondary">
                {run.summary_note}
              </ThemedText>
            ) : null}

            {run.can_stop || run.status === 'running' ? (
              <View style={styles.actionRow}>
                {run.can_stop ? (
                  <ActionButton
                    label="Stop"
                    icon={Square}
                    variant="danger"
                    dense
                    onPress={stop}
                    style={styles.flex}
                  />
                ) : null}
                {run.status === 'running' ? (
                  <ActionButton
                    label={hidden ? 'Show pill' : 'Hide pill'}
                    icon={hidden ? Eye : EyeOff}
                    variant="secondary"
                    dense
                    onPress={() => (hidden ? restoreRunPill(run.run_id) : dismissRunPill(run.run_id))}
                    style={styles.flex}
                  />
                ) : null}
              </View>
            ) : null}

            {run.application_outcomes.length > 0 ? (
              <View style={styles.section}>
                <ThemedText variant="title" accessibilityRole="header">
                  Outcomes
                </ThemedText>
                {run.application_outcomes.map((row) => {
                  // "Applied" is only ever shown with server proof.
                  const word =
                    row.status === 'applied' && !row.submission_confirmed ? 'Not confirmed' : OUTCOME_WORD[row.status];
                  return (
                    <Panel key={row.job_id}>
                      <View style={styles.tight}>
                        <ThemedText strong>{row.title}</ThemedText>
                        <ThemedText variant="caption" tone="secondary">
                          {row.company}
                        </ThemedText>
                        {row.note ? (
                          <ThemedText variant="caption" tone="secondary">
                            {row.note}
                          </ThemedText>
                        ) : null}
                      </View>
                      <View style={styles.chipRow}>
                        <StatusChip tone={row.status === 'failed' ? 'danger' : 'neutral'} label={word} />
                        <StatusChip
                          tone={row.submission_confirmed ? 'verified' : 'neutral'}
                          label={row.submission_confirmed ? 'Confirmed' : 'No proof'}
                        />
                      </View>
                      <ActionButton
                        label="Open job"
                        variant="quiet"
                        dense
                        onPress={() => router.push(asHref(`/(tabs)/jobs/${row.job_id}`))}
                      />
                    </Panel>
                  );
                })}
              </View>
            ) : null}

            <View style={styles.section}>
              <View style={styles.logHead}>
                <ThemedText variant="title" accessibilityRole="header" style={styles.flex}>
                  Log
                </ThemedText>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Share log"
                  accessibilityState={{ disabled: visibleLogs.length === 0 }}
                  disabled={visibleLogs.length === 0}
                  hitSlop={spacing.s1}
                  onPress={shareLogs}
                  style={({ pressed }) => [
                    styles.shareBtn,
                    {
                      backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated,
                      borderColor: colors.borderSubtle,
                      opacity: visibleLogs.length === 0 ? 0.45 : 1,
                    },
                  ]}
                >
                  <Share2 size={16} strokeWidth={1.75} color={colors.accent} />
                  <ThemedText variant="caption" strong color={colors.accentInk}>
                    Share
                  </ThemedText>
                </Pressable>
              </View>

              <View style={styles.filterRow}>
                <FilterChip
                  label={`Latest ${LOG_LATEST}`}
                  selected={logFilter === 'latest'}
                  onPress={() => setLogFilter('latest')}
                />
                <FilterChip
                  label={`All (${allLogs.length})`}
                  selected={logFilter === 'all'}
                  onPress={() => setLogFilter('all')}
                />
                <FilterChip
                  label={`Errors (${errorLogs.length})`}
                  selected={logFilter === 'errors'}
                  onPress={() => setLogFilter('errors')}
                />
              </View>

              <View
                style={[
                  styles.logBox,
                  {
                    backgroundColor: colors.canvasSunken,
                    borderColor: colors.borderSubtle,
                  },
                ]}
              >
                {visibleLogs.length === 0 ? (
                  <View style={styles.logEmpty}>
                    <ThemedText variant="caption" tone="secondary" mono>
                      {logFilter === 'errors'
                        ? 'No error or warning lines in this log.'
                        : 'No log lines recorded yet.'}
                    </ThemedText>
                  </View>
                ) : (
                  <ScrollView
                    ref={logScrollRef}
                    nestedScrollEnabled
                    showsVerticalScrollIndicator
                    onContentSizeChange={scrollLogsToEnd}
                    style={styles.logScroll}
                    contentContainerStyle={styles.logContent}
                  >
                    <ThemedText variant="caption" mono selectable>
                      {visibleLogText}
                    </ThemedText>
                  </ScrollView>
                )}
              </View>
            </View>
          </>
        )}
      </DataGate>
    </ScreenScroll>
  );
}

function FilterChip({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  const { colors } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      hitSlop={spacing.micro}
      onPress={onPress}
      style={({ pressed }) => [
        styles.filterChip,
        {
          backgroundColor: selected
            ? colors.accentSoft
            : pressed
              ? colors.surfacePressed
              : colors.surfacePanel,
          borderColor: selected ? colors.accent : colors.borderSubtle,
        },
      ]}
    >
      <ThemedText variant="caption" strong={selected} color={selected ? colors.accentInk : colors.inkSecondary} tnum>
        {label}
      </ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  heroMetaRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.s1 },
  actionRow: { flexDirection: 'row', gap: spacing.s1 },
  section: { gap: spacing.s1 },
  tight: { gap: spacing.micro },
  chipRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  logHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  shareBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    minHeight: layout.pillVisualHeight - spacing.s1,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  filterRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  filterChip: {
    minHeight: layout.pillVisualHeight - spacing.s1,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
    alignItems: 'center',
    justifyContent: 'center',
  },
  logBox: {
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  logScroll: { maxHeight: 280 },
  logContent: { padding: spacing.s2 },
  logEmpty: { padding: spacing.s2 },
  flex: { flex: 1, minWidth: 0 },
});
