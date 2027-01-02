import { router } from 'expo-router';
import React, { useState } from 'react';
import { Linking, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { useAppStore } from '@/state';
import { receiptCheckText } from '@/state/liveActions';
import { spacing } from '@/theme';
import type { Job, NeedCategory, StoppedOption } from '@/types';
import { formatClockTime, formatRelativeTime, platformLabel } from '@/utils';

import { DataGate, goBack, Panel, useReviewActions, useServerFirst } from './_layout';

const NEED_ORDER: NeedCategory[] = ['answer', 'check_sent', 'company_site', 'human_check', 'sign_in', 'error'];

const NEED_LABEL: Record<NeedCategory, string> = {
  answer: 'Needs your answers',
  check_sent: 'Check if sent',
  company_site: 'Company site',
  human_check: 'Human check',
  sign_in: 'Sign in needed',
  error: 'Stopped',
};

export default function ReviewScreen() {
  const { jobs, skipJob, markReviewJob, liveApi, syncNow } = useAppStore();
  const { busy, notice, mark, retry } = useReviewActions();
  const scan = useServerFirst();
  const [scanResult, setScanResult] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const checkReceipts = async () => {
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
  };

  const items = jobs
    .filter((job): job is Job & { need: NeedCategory } => job.need !== undefined)
    .sort((a, b) => NEED_ORDER.indexOf(a.need) - NEED_ORDER.indexOf(b.need));

  const openUrl = (job: Job) => void Linking.openURL(job.handoff_url ?? job.apply_url ?? job.url).catch(() => {});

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
            disabled={disabled}
            loading={busy === `not_applied:${job.id}`}
            onPress={() => mark(job, 'not_applied')}
          />
        );
      case 'open_on_phone':
        return <ActionButton key={value} label="Open on phone" variant="secondary" onPress={() => openUrl(job)} />;
      case 'retry':
        return (
          <ActionButton
            key={value}
            label="Retry"
            disabled={disabled || Boolean(job.stopped?.retry_blocked ?? job.retry_blocked_reason)}
            onPress={() => retry(job)}
          />
        );
      case 'skip':
        return <ActionButton key={value} label="Skip" variant="quiet" disabled={disabled} onPress={() => skipJob(job.id)} />;
    }
  };

  const actions = (job: Job & { need: NeedCategory }) => {
    if (job.stopped) return job.stopped.options.map((value) => option(job, value));
    switch (job.need) {
      case 'answer':
        return [
          <ActionButton
            key="answer"
            label="Answer questions"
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
          <ActionButton key="copilot" label="Open Copilot" onPress={() => router.push(asHref(`/copilot/${job.id}`))} />,
          option(job, 'open_on_phone'),
          option(job, 'skip'),
        ];
      case 'human_check':
      case 'sign_in':
        return [
          <ActionButton
            key="resolve"
            label={job.need === 'sign_in' ? 'Sign in' : 'Solve check'}
            onPress={() => resolveWait(job)}
          />,
          option(job, 'skip'),
        ];
      case 'error':
        return [option(job, 'retry'), option(job, 'skip')];
    }
  };

  return (
    <ScreenScroll header={<HeroHeader title="Review inbox" subtitle="Most urgent first" onBack={goBack} />}>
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

        {items.length === 0 ? (
          <StateView
            state="empty"
            title="Nothing needs review"
            message="The next check runs when scheduled."
            actionLabel="Go to jobs"
            onAction={() => router.push(asHref('/(tabs)/jobs'))}
          />
        ) : (
          items.map((job) => (
            <Panel key={job.id}>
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
                    disabled={busy !== null || scan.busy !== null}
                    onPress={() => scan.run(`mail:${job.id}`, () => markReviewJob(job.id, 'not_this_mail'))}
                    loading={scan.busy === `mail:${job.id}`}
                  />
                </View>
              ) : null}

              <View style={styles.block}>{actions(job)}</View>
            </Panel>
          ))
        )}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  block: { gap: spacing.s1 },
});
