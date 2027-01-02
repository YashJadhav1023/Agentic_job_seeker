import { router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { Linking, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  MatchBadge,
  QuotaRing,
  runDetailHref,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import { formatPercent, formatRelativeTime, formatSalaryRange, platformLabel } from '@/utils';

import { DataGate, goBack, Panel, useHasData, useReviewActions } from '../home/_layout';
import { canApply, jobStatusLabel, useApplyReceipt } from './_layout';

export default function JobDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { getJobById, skipJob, markReviewJob, todaySummary, liveApi } = useAppStore();
  const { busy, notice, mark, retry } = useReviewActions();
  const apply = useApplyReceipt();
  const hasData = useHasData();
  const job = getJobById(Number(id));

  if (!job || !hasData) {
    return (
      <ScreenScroll header={<HeroHeader title="Job detail" onBack={goBack} />}>
        <DataGate emptyTitle="No job details" emptyMessage="Reload to fetch this job again." skeleton="card">
          <StateView
            state="empty"
            title="Job not found"
            message="It may have been removed from your pipeline."
            actionLabel="Back to jobs"
            onAction={() => router.replace(asHref('/(tabs)/jobs'))}
          />
        </DataGate>
      </ScreenScroll>
    );
  }

  const skills = job.matched_skills.length + job.missing_skills.length;
  const running = job.status === 'running' || job.status === 'queued';
  const finished =
    job.status === 'applied' || job.status === 'already_applied' || job.status === 'skip' || job.status === 'closed';
  const uncertain = job.need === 'check_sent' || job.stopped?.sent === 'maybe';
  const stoppedReason = job.stopped?.what ?? job.reason;
  const attentionId = job.waiting_for?.attention_id;

  return (
    <ScreenScroll
      header={
        <HeroHeader title={job.title} subtitle={job.company} onBack={goBack}>
          <View style={styles.hero}>
            <View style={styles.score}>
              <ThemedText variant="display" tnum>
                {formatPercent(job.score)}
              </ThemedText>
              <MatchBadge score={job.score} />
              <ThemedText variant="caption" tone="secondary" tnum>
                {`${job.matched_skills.length} of ${skills} listed skills matched`}
              </ThemedText>
            </View>
            <QuotaRing
              label="Applications today"
              value={todaySummary.applications_today}
              limit={todaySummary.applications_limit}
            />
          </View>
        </HeroHeader>
      }
    >
      <DataGate emptyTitle="No job details" emptyMessage="Reload to fetch this job again.">
        <Panel>
          <StatusChip tone={job.need ? 'attention' : 'neutral'} label={jobStatusLabel(job)} />
          {stoppedReason ? <ThemedText selectable>{stoppedReason}</ThemedText> : null}
          {uncertain ? (
            <ThemedText variant="caption" tone="attention">
              Status unknown. Check Sent mail before retrying.
            </ThemedText>
          ) : null}
          {job.waiting_for ? (
            <ThemedText tone="secondary">{`Waiting for: ${job.waiting_for.text}`}</ThemedText>
          ) : null}
          {job.retry ? (
            <ThemedText variant="caption" tone="secondary">
              {job.retry.text}
            </ThemedText>
          ) : null}
          {notice ? (
            <ThemedText tone="secondary" accessibilityLiveRegion="polite">
              {notice}
            </ThemedText>
          ) : null}

          <View style={styles.stack}>
            {running && job.active_run_id ? (
              <ActionButton label="View progress" onPress={() => router.push(runDetailHref(job.active_run_id!))} />
            ) : null}
            {canApply(job) ? <ActionButton label="Apply" onPress={() => apply(job)} /> : null}
            {attentionId ? (
              <ActionButton label="Resolve wait" onPress={() => router.push(asHref(`/attention/${attentionId}`))} />
            ) : null}
            {job.status === 'failed' && job.retry?.possible ? (
              <ActionButton
                label="Retry"
                disabled={Boolean(job.stopped?.retry_blocked ?? job.retry_blocked_reason)}
                onPress={() => retry(job)}
              />
            ) : null}
            {!finished && !running ? (
              <>
                <ActionButton
                  label="Open Copilot"
                  variant="secondary"
                  onPress={() => router.push(asHref(`/copilot/${job.id}`))}
                />
                <ActionButton
                  label="Mark applied"
                  variant="secondary"
                  disabled={busy !== null}
                  loading={busy === `mark_applied:${job.id}`}
                  onPress={() => mark(job, 'mark_applied')}
                />
                {uncertain ? (
                  <ActionButton
                    label="Not sent"
                    variant="secondary"
                    disabled={busy !== null}
                    loading={busy === `not_applied:${job.id}`}
                    onPress={() => mark(job, 'not_applied')}
                  />
                ) : null}
                <ActionButton label="Skip" variant="quiet" disabled={busy !== null} onPress={() => skipJob(job.id)} />
              </>
            ) : null}
            {job.undo ? (
              <ActionButton label={job.undo.label} variant="quiet" onPress={() => void markReviewJob(job.id, 'undo')} />
            ) : null}
          </View>
        </Panel>

        <View style={styles.stack}>
          <ThemedText variant="title">Posting check</ThemedText>
          <StatusChip
            tone={job.guard.checked === false ? 'neutral' : !job.guard.safe ? 'danger' : job.guard.flags.length > 0 ? 'attention' : 'verified'}
            label={job.guard.checked === false ? 'Not checked' : !job.guard.safe ? 'Unsafe posting' : job.guard.flags.length > 0 ? 'Safe with notes' : 'Safe'}
          />
          <ThemedText tone="secondary">{job.guard.summary}</ThemedText>
          {job.guard.flags.map((flag) => (
            <StatusChip key={flag} tone="attention" label={flag} />
          ))}
        </View>

        <View style={styles.stack}>
          <ThemedText variant="title">Skills</ThemedText>
          <ThemedText variant="caption" tone="secondary">
            {job.match_notes}
          </ThemedText>
          <View style={styles.chips}>
            {job.matched_skills.map((skill) => (
              <StatusChip key={skill} tone="verified" label={skill} />
            ))}
          </View>
          {job.missing_skills.length > 0 ? (
            <>
              <ThemedText variant="caption" tone="secondary">
                Missing
              </ThemedText>
              <View style={styles.chips}>
                {job.missing_skills.map((skill) => (
                  <StatusChip key={skill} tone="attention" label={skill} />
                ))}
              </View>
            </>
          ) : null}
        </View>

        <HairlineGroup title="Details">
          <HairlineRow title="Salary" value={formatSalaryRange(job.salary)} tnum />
          <HairlineRow title="Experience" value={job.experience_range} tnum />
          <HairlineRow title="Location" value={job.location} />
          <HairlineRow title="Work mode" value={job.work_mode} />
          <HairlineRow title="Platform" value={platformLabel(job.platform)} />
          <HairlineRow title="Posted" value={formatRelativeTime(job.posted_at)} tnum />
          <HairlineRow
            title="Open posting"
            accessibilityRole="link"
            onPress={() => {
              const handoff = liveApi && job.handoff_url && job.latest_task_id;
              void Linking.openURL(handoff ? (job.handoff_url as string) : job.url)
                .then(() => (handoff ? liveApi.conversionOpened(job.latest_task_id as number) : null))
                .catch(() => {});
            }}
          />
        </HairlineGroup>

        <View style={styles.stack}>
          <ThemedText variant="title">Description</ThemedText>
          <ThemedText selectable>{job.description}</ThemedText>
        </View>
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  hero: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: spacing.s3 },
  score: { flex: 1, minWidth: spacing.s8 * 2, gap: spacing.s1 },
  stack: { gap: spacing.s1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
});
