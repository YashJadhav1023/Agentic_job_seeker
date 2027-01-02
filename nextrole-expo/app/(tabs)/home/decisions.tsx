import { router } from 'expo-router';
import React from 'react';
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
import { spacing } from '@/theme';
import type { UnsureMessage } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel } from './_layout';

const KIND_LABEL: Record<UnsureMessage['kind'], string> = {
  email: 'Email',
  whatsapp: 'WhatsApp',
  reply: 'Recruiter reply',
};

export default function DecisionsScreen() {
  const { waitingDecisions, decideUnsureMessage, retryOutageJobs, openReceipt } = useAppStore();
  const { unsure_messages: messages, outage_jobs: outage } = waitingDecisions;
  const maybeCount = outage.filter((j) => j.maybe_sent).length;
  const unsentCount = outage.length - maybeCount;

  const decide = (message: UnsureMessage, sent: boolean) =>
    openReceipt({
      id: `decide_message:${message.id}:${sent}`,
      title: sent ? 'Record message as sent' : 'Release message to send again',
      subtitle: sent
        ? 'The hub will not send this message again.'
        : 'The hub may send this message again.',
      slideLabel: sent ? 'Slide to record as sent' : 'Slide to release',
      fallbackButtonLabel: sent ? 'Record as sent' : 'Release message',
      verifiedTitle: 'Decision saved',
      tone: sent ? 'accent' : 'danger',
      details: [
        { label: 'Kind', value: KIND_LABEL[message.kind] },
        { label: 'To', value: message.to, selectable: true },
        { label: 'Subject', value: message.subject },
        { label: 'Attempted', value: formatRelativeTime(message.at), tnum: true },
      ],
      warningNote: sent
        ? 'If the message never left, it will not be retried.'
        : 'Duplicate risk: if the message actually left, the recipient can get it twice.',
      onConfirm: async () => {
        decideUnsureMessage(message.id, sent);
        return {
          status: 'verified',
          title: 'Decision saved',
          message: sent ? 'Recorded on your confirmation.' : 'Released. It has not been sent again yet.',
          ctaLabel: 'Done',
        };
      },
    });

  const retry = (includeMaybeSent: boolean) => {
    const count = includeMaybeSent ? outage.length : unsentCount;
    openReceipt({
      id: `retry_outage_jobs:${includeMaybeSent}`,
      title: `Retry ${count} outage ${count === 1 ? 'job' : 'jobs'}`,
      subtitle: 'Retried applications cannot be withdrawn here.',
      slideLabel: 'Slide to retry',
      fallbackButtonLabel: `Retry ${count} ${count === 1 ? 'job' : 'jobs'}`,
      verifiedTitle: 'Retries confirmed',
      tone: includeMaybeSent ? 'danger' : 'attention',
      details: [
        { label: 'Confirmed unsent', value: String(unsentCount), tnum: true },
        {
          label: 'May already be sent',
          value: String(includeMaybeSent ? maybeCount : 0),
          tnum: true,
          tone: includeMaybeSent && maybeCount > 0 ? 'danger' : 'default',
        },
      ],
      warningNote: includeMaybeSent
        ? 'High duplicate risk: some of these may already have reached the employer.'
        : 'Duplicate risk is lower because these were never sent. Check your Sent mail if unsure.',
      onConfirm: async () => {
        retryOutageJobs(includeMaybeSent);
        return {
          status: 'queued',
          title: 'Queued — waiting for proof',
          message: 'Each job counts only after the server confirms the submission.',
          ctaLabel: 'Done',
        };
      },
    });
  };

  return (
    <ScreenScroll
      header={<HeroHeader title="Waiting decisions" subtitle="The hub will not guess these" onBack={goBack} />}
    >
      <DataGate emptyTitle="No decisions waiting" emptyMessage="Unsure messages and outage jobs show here.">
        {messages.length === 0 && outage.length === 0 ? (
          <StateView
            state="empty"
            title="No decisions waiting"
            message="Unsure messages and outage jobs show here."
            actionLabel="Back to Home"
            onAction={() => router.push(asHref('/(tabs)/home'))}
          />
        ) : null}

        {messages.length > 0 ? (
          <View style={styles.section}>
            <ThemedText variant="title">Did these messages send?</ThemedText>
            {messages.map((message) => (
              <Panel key={message.id}>
                <StatusChip tone="attention" label={`${KIND_LABEL[message.kind]} status unknown`} />
                <View style={styles.tight}>
                  <ThemedText strong>{message.subject}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" selectable>
                    {message.to}
                  </ThemedText>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {formatRelativeTime(message.at)}
                  </ThemedText>
                </View>
                <ThemedText tone="secondary">{message.check}</ThemedText>
                <View style={styles.tight}>
                  <ActionButton label="It was sent" variant="secondary" onPress={() => decide(message, true)} />
                  <ActionButton label="It was not sent" variant="secondary" onPress={() => decide(message, false)} />
                </View>
              </Panel>
            ))}
          </View>
        ) : null}

        {outage.length > 0 ? (
          <View style={styles.section}>
            <ThemedText variant="title">Jobs hit by an outage</ThemedText>
            {outage.map((job) => (
              <Panel key={job.job_id}>
                <StatusChip
                  tone={job.maybe_sent ? 'attention' : 'neutral'}
                  label={job.maybe_sent ? 'May already be sent' : 'Not sent'}
                />
                <View style={styles.tight}>
                  <ThemedText strong>{job.title}</ThemedText>
                  <ThemedText tone="secondary">{job.company}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" selectable>
                    {job.to}
                  </ThemedText>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {formatRelativeTime(job.at)}
                  </ThemedText>
                </View>
              </Panel>
            ))}
            {unsentCount > 0 ? <ActionButton label={`Retry unsent (${unsentCount})`} onPress={() => retry(false)} /> : null}
            {maybeCount > 0 ? (
              <ActionButton label={`Retry all (${outage.length})`} variant="danger" onPress={() => retry(true)} />
            ) : null}
          </View>
        ) : null}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s2 },
  tight: { gap: spacing.s1 },
});
