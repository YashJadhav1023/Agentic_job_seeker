import { router, useLocalSearchParams } from 'expo-router';
import { Eye, EyeOff, Square } from 'lucide-react-native';
import React, { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { useAppStore } from '@/state';
import { radius, spacing, useTheme } from '@/theme';
import type { RunOutcomeRow } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, RUN_STATUS_WORD, useHasData } from '../_layout';

const LOG_TAIL = 120;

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
    runs,
    getRunDetail,
    openReceipt,
    cancelRun,
    dismissRunPill,
    restoreRunPill,
    isPillHiddenForRun,
    liveApi,
    loadRunDetail,
  } = useAppStore();
  const hasData = useHasData();

  // The summary list is the live status; detail adds logs and outcomes.
  const summary = runs.find((r) => r.run_id === id);
  const detail = getRunDetail(id);
  // The live list carries no counts, so those come from the run's own detail.
  const run = detail && summary
    ? {
        ...detail,
        ...summary,
        ...(liveApi ? { done: detail.done, total: detail.total } : null),
      }
    : undefined;
  const status = summary?.status;

  useEffect(() => {
    if (liveApi) loadRunDetail(id);
  }, [id, liveApi, loadRunDetail, status]);
  const hidden = isPillHiddenForRun(id);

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
            <View style={styles.hero}>
              <ThemedText variant="display" tnum>
                {`${run.done}/${run.total}`}
              </ThemedText>
              <StatusChip
                tone={run.status === 'failed' ? 'danger' : run.status === 'running' ? 'accent' : 'neutral'}
                label={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' in practice' : ''}`}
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
            onAction={() => router.replace(asHref('/(tabs)/home/runs'))}
          />
        ) : (
          <>
            {run.summary_note ? <ThemedText tone="secondary">{run.summary_note}</ThemedText> : null}

            <View style={styles.stack}>
              {run.can_stop ? <ActionButton label="Stop run" icon={Square} variant="danger" onPress={stop} /> : null}
              {run.status === 'running' ? (
                <ActionButton
                  label={hidden ? 'Show status pill' : 'Hide status pill'}
                  icon={hidden ? Eye : EyeOff}
                  variant="secondary"
                  onPress={() => (hidden ? restoreRunPill(run.run_id) : dismissRunPill(run.run_id))}
                />
              ) : null}
            </View>

            {run.application_outcomes.length > 0 ? (
              <View style={styles.stack}>
                <ThemedText variant="title">Outcomes</ThemedText>
                {run.application_outcomes.map((row) => {
                  // "Applied" is only ever shown with server proof.
                  const word =
                    row.status === 'applied' && !row.submission_confirmed ? 'Not confirmed' : OUTCOME_WORD[row.status];
                  return (
                    <Panel key={row.job_id}>
                      <View style={styles.tight}>
                        <ThemedText strong>{row.title}</ThemedText>
                        <ThemedText tone="secondary">{row.company}</ThemedText>
                        <ThemedText variant="caption" tone="secondary">
                          {row.note}
                        </ThemedText>
                      </View>
                      <StatusChip tone={row.status === 'failed' ? 'danger' : 'neutral'} label={word} />
                      <StatusChip
                        tone={row.submission_confirmed ? 'verified' : 'neutral'}
                        label={row.submission_confirmed ? 'Confirmed by server' : 'No submission proof'}
                      />
                      <ActionButton
                        label="Open job"
                        variant="quiet"
                        onPress={() => router.push(asHref(`/(tabs)/jobs/${row.job_id}`))}
                      />
                    </Panel>
                  );
                })}
              </View>
            ) : null}

            <View style={styles.stack}>
              <ThemedText variant="title">Log</ThemedText>
              <View style={[styles.log, { backgroundColor: colors.canvasSunken }]}>
                <ThemedText variant="caption" mono selectable>
                  {run.logs.slice(-LOG_TAIL).join('\n')}
                </ThemedText>
              </View>
            </View>
          </>
        )}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  hero: { gap: spacing.s1 },
  stack: { gap: spacing.s1 },
  tight: { gap: spacing.micro },
  log: { padding: spacing.s2, borderRadius: radius.md },
});
