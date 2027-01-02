import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import React, { useCallback, useMemo, useState } from 'react';
import { Linking, RefreshControl, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineRow,
  HeroHeader,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { receiptCheckText } from '@/state/liveActions';
import { spacing, useTheme } from '@/theme';
import type { Job, NeedCategory, StoppedOption } from '@/types';
import { formatClockTime, formatRelativeTime, platformLabel } from '@/utils';

import { DataGate, goBack, Panel, useGutter, useHasData, useReviewActions, useServerFirst } from './_layout';

const NEED_ORDER: NeedCategory[] = ['answer', 'check_sent', 'company_site', 'human_check', 'sign_in', 'error'];

const NEED_LABEL: Record<NeedCategory, string> = {
  answer: 'Needs your answers',
  check_sent: 'Check if sent',
  company_site: 'Company site',
  human_check: 'Human check',
  sign_in: 'Sign in needed',
  error: 'Stopped',
};

type ReviewJob = Job & { need: NeedCategory };

function safeWebUrl(raw: string | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!/^https?:\/\//i.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export default function ReviewScreen() {
  const { colors } = useTheme();
  const { jobs, skipJob, markReviewJob, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      jobs: s.jobs,
      skipJob: s.skipJob,
      markReviewJob: s.markReviewJob,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();
  const { busy, notice, mark, retry } = useReviewActions();
  const scan = useServerFirst();
  const [scanResult, setScanResult] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const checkReceipts = useCallback(async () => {
    if (!liveApi) return setScanResult('Demo mode: no mail was checked.');
    setChecking(true);
    setScanResult(null);
    try {
      const found = receiptCheckText(await liveApi.confirmEmail());
      setScanResult(`${formatClockTime(new Date().toISOString())}: ${found}`);
      void syncNow().catch(() => {});
    } catch (error) {
      setScanResult(error instanceof Error ? error.message : 'The server did not answer.');
    } finally {
      setChecking(false);
    }
  }, [liveApi, syncNow]);

  const items = useMemo<ReviewJob[]>(() => {
    if (!hasData) return [];
    return jobs
      .filter((job): job is ReviewJob => job.need !== undefined)
      .sort((a, b) => NEED_ORDER.indexOf(a.need) - NEED_ORDER.indexOf(b.need));
  }, [hasData, jobs]);

  const openUrl = (job: Job) => {
    const target = safeWebUrl(job.handoff_url ?? job.apply_url ?? job.url);
    if (!target) {
      setScanResult('This job has no valid http/https link to open.');
      return;
    }
    void Linking.openURL(target).catch(() => {});
  };

  const resolveWait = (job: Job) => {
    const id = job.waiting_for?.attention_id;
    router.push(asHref(id ? `/attention/${id}` : '/attention'));
  };

  const option = (job: Job, value: StoppedOption) => {
    const disabled = busy !== null;
    switch (value) {
      case 'sent':
        return (
          <ActionButton
            key={value}
            label="It was sent"
            variant="secondary"
            dense
            disabled={disabled}
            loading={busy === `mark_applied:${job.id}`}
            onPress={() => mark(job, 'mark_applied')}
          />
        );
      case 'not_sent':
        return (
          <ActionButton
            key={value}
            label="It was not sent"
            variant="secondary"
            dense
            disabled={disabled}
            loading={busy === `not_applied:${job.id}`}
            onPress={() => mark(job, 'not_applied')}
          />
        );
      case 'open_on_phone': {
        const hasUrl = safeWebUrl(job.handoff_url ?? job.apply_url ?? job.url) !== null;
        return (
          <ActionButton
            key={value}
            label="Open on phone"
            variant="secondary"
            dense
            disabled={!hasUrl}
            onPress={() => openUrl(job)}
          />
        );
      }
      case 'retry':
        return (
          <ActionButton
            key={value}
            label="Retry"
            dense
            disabled={disabled || Boolean(job.stopped?.retry_blocked ?? job.retry_blocked_reason)}
            onPress={() => retry(job)}
          />
        );
      case 'skip':
        return (
          <ActionButton
            key={value}
            label="Skip"
            variant="quiet"
            dense
            disabled={disabled}
            onPress={() => skipJob(job.id)}
          />
        );
    }
  };

  const actions = (job: ReviewJob) => {
    if (job.stopped) return job.stopped.options.map((value) => option(job, value));
    switch (job.need) {
      case 'answer':
        return [
          <ActionButton
            key="answer"
            label="Answer questions"
            dense
            onPress={() =>
              job.waiting_for?.attention_id ? resolveWait(job) : router.push(asHref('/(tabs)/agent/questions'))
            }
          />,
          option(job, 'skip'),
        ];
      case 'check_sent':
        return [option(job, 'sent'), option(job, 'not_sent'), option(job, 'skip')];
      case 'company_site':
        return [
          <ActionButton
            key="copilot"
            label="Open Copilot"
            dense
            onPress={() => router.push(asHref(`/copilot/${job.id}`))}
          />,
          option(job, 'open_on_phone'),
          option(job, 'skip'),
        ];
      case 'human_check':
      case 'sign_in':
        return [
          <ActionButton
            key="resolve"
            label={job.need === 'sign_in' ? 'Sign in' : 'Solve check'}
            dense
            onPress={() => resolveWait(job)}
          />,
          option(job, 'skip'),
        ];
      case 'error':
        return [option(job, 'retry'), option(job, 'skip')];
    }
  };

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={items}
        keyExtractor={(job) => String(job.id)}
        estimatedItemSize={240}
        contentContainerStyle={{ paddingBottom: bottom }}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
        }
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader title="Review inbox" subtitle="Most urgent first" onBack={goBack} />
            <View style={[gutter, styles.block]}>
              <DataGate emptyTitle="Nothing needs review" emptyMessage="The next check runs when scheduled.">
                <ActionButton
                  label={checking ? 'Checking Gmail' : 'Check Gmail receipts'}
                  variant="secondary"
                  disabled={checking || scan.busy !== null}
                  onPress={() => void checkReceipts()}
                />
                {scanResult ? (
                  <ThemedText variant="caption" tone="secondary" tnum accessibilityLiveRegion="polite">
                    {scanResult}
                  </ThemedText>
                ) : null}
                {notice ? (
                  <ThemedText tone="secondary" accessibilityLiveRegion="polite">
                    {notice}
                  </ThemedText>
                ) : null}
              </DataGate>
            </View>
          </View>
        }
        renderItem={({ item: job }) => (
          <View style={[gutter, styles.item]}>
            <Panel>
              <HairlineRow
                title={job.title}
                subtitle={`${job.company} on ${platformLabel(job.platform)}`}
                onPress={() => router.push(asHref(`/(tabs)/jobs/${job.id}`))}
              />
              <StatusChip tone={job.need === 'error' ? 'danger' : 'attention'} label={NEED_LABEL[job.need]} />

              {job.waiting_for ? <ThemedText tone="secondary">{job.waiting_for.text}</ThemedText> : null}

              {job.stopped ? (
                <View style={styles.block}>
                  <ThemedText>{job.stopped.what}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {`${job.stopped.answered} answers given${job.stopped.answers_kept ? ' and kept' : ''}`}
                  </ThemedText>
                  {job.stopped.site_words ? (
                    <ThemedText variant="caption" tone="secondary" selectable>
                      {`Site said: “${job.stopped.site_words}”`}
                    </ThemedText>
                  ) : null}
                  {job.stopped.sent === 'maybe' ? (
                    <ThemedText variant="caption" tone="attention">
                      Status unknown. Check Sent mail before retrying.
                    </ThemedText>
                  ) : null}
                  {job.stopped.retry_blocked ? (
                    <ThemedText variant="caption" tone="attention">
                      {job.stopped.retry_blocked}
                    </ThemedText>
                  ) : null}
                </View>
              ) : null}

              {job.maybe_receipt ? (
                <View style={styles.block}>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {`Possible receipt, ${formatRelativeTime(job.maybe_receipt.at)}`}
                  </ThemedText>
                  <ThemedText selectable>{job.maybe_receipt.subject}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" selectable>
                    {job.maybe_receipt.from}
                  </ThemedText>
                  {job.maybe_receipt.also.length > 0 ? (
                    <ThemedText variant="caption" tone="attention">
                      This mail could also belong to these jobs. Check before you confirm.
                    </ThemedText>
                  ) : null}
                  {job.maybe_receipt.also.map((other) => (
                    <HairlineRow
                      key={other.job_id}
                      title={other.title}
                      subtitle={other.company}
                      onPress={() => router.push(asHref(`/(tabs)/jobs/${other.job_id}`))}
                    />
                  ))}
                  <ActionButton
                    label="Not this mail"
                    variant="quiet"
                    dense
                    disabled={busy !== null || scan.busy !== null}
                    onPress={() => scan.run(`mail:${job.id}`, () => markReviewJob(job.id, 'not_this_mail'))}
                    loading={scan.busy === `mail:${job.id}`}
                  />
                </View>
              ) : null}

              <View style={styles.block}>{actions(job)}</View>
            </Panel>
          </View>
        )}
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="Nothing needs review"
                message="The next check runs when scheduled."
                actionLabel="Go to jobs"
                onAction={() => router.push(asHref('/(tabs)/jobs'))}
              />
            </View>
          ) : null
        }
      />
      <StatusBarScrim tone="panel" />
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s2, paddingBottom: spacing.s2 },
  item: { paddingBottom: spacing.s2 },
  block: { gap: spacing.s1 },
});
