import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import React, { useCallback, useMemo, useState } from 'react';
import { RefreshControl, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { OutageJob, UnsureMessage } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, useGutter, useHasData } from './_layout';

const KIND_LABEL: Record<UnsureMessage['kind'], string> = {
  email: 'Email',
  whatsapp: 'WhatsApp',
  reply: 'Recruiter reply',
};

type DecisionRow =
  | { type: 'header'; key: string; title: string }
  | { type: 'message'; key: string; message: UnsureMessage }
  | { type: 'outage'; key: string; job: OutageJob }
  | { type: 'outage_actions'; key: string; unsentCount: number; maybeCount: number; total: number };

export default function DecisionsScreen() {
  const { colors } = useTheme();
  const { waitingDecisions, decideUnsureMessage, retryOutageJobs, openReceipt, syncNow } = useStoreSelector(
    (s) => ({
      waitingDecisions: s.waitingDecisions,
      decideUnsureMessage: s.decideUnsureMessage,
      retryOutageJobs: s.retryOutageJobs,
      openReceipt: s.openReceipt,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();
  const [refreshing, setRefreshing] = useState(false);

  const { unsure_messages: messages, outage_jobs: outage } = waitingDecisions;
  const maybeCount = outage.filter((j) => j.maybe_sent).length;
  const unsentCount = outage.length - maybeCount;

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const rows = useMemo<DecisionRow[]>(() => {
    if (!hasData) return [];
    const list: DecisionRow[] = [];
    if (messages.length > 0) {
      list.push({ type: 'header', key: 'h-messages', title: 'Did these messages send?' });
      for (const message of messages) {
        list.push({ type: 'message', key: `m-${message.id}`, message });
      }
    }
    if (outage.length > 0) {
      list.push({ type: 'header', key: 'h-outage', title: 'Jobs hit by an outage' });
      for (const job of outage) {
        list.push({ type: 'outage', key: `o-${job.job_id}`, job });
      }
      list.push({
        type: 'outage_actions',
        key: 'o-actions',
        unsentCount,
        maybeCount,
        total: outage.length,
      });
    }
    return list;
  }, [hasData, messages, outage, unsentCount, maybeCount]);

  const decide = useCallback(
    (message: UnsureMessage, sent: boolean) =>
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
      }),
    [openReceipt, decideUnsureMessage]
  );

  const retry = useCallback(
    (includeMaybeSent: boolean) => {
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
    },
    [outage.length, unsentCount, maybeCount, openReceipt, retryOutageJobs]
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={rows}
        keyExtractor={(item) => item.key}
        getItemType={(item) => item.type}
        estimatedItemSize={180}
        contentContainerStyle={{ paddingBottom: bottom }}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
        }
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader title="Waiting decisions" subtitle="The hub will not guess these" onBack={goBack} />
            <View style={gutter}>
              <DataGate emptyTitle="No decisions waiting" emptyMessage="Unsure messages and outage jobs show here." />
            </View>
          </View>
        }
        renderItem={({ item }) => (
          <View style={[gutter, styles.item]}>
            {item.type === 'header' ? (
              <ThemedText variant="title" accessibilityRole="header">
                {item.title}
              </ThemedText>
            ) : item.type === 'message' ? (
              <Panel>
                <StatusChip tone="attention" label={`${KIND_LABEL[item.message.kind]} status unknown`} />
                <View style={styles.tight}>
                  <ThemedText strong>{item.message.subject}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" selectable>
                    {item.message.to}
                  </ThemedText>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {formatRelativeTime(item.message.at)}
                  </ThemedText>
                </View>
                <ThemedText tone="secondary">{item.message.check}</ThemedText>
                <View style={styles.tight}>
                  <ActionButton
                    label="It was sent"
                    variant="secondary"
                    dense
                    onPress={() => decide(item.message, true)}
                  />
                  <ActionButton
                    label="It was not sent"
                    variant="secondary"
                    dense
                    onPress={() => decide(item.message, false)}
                  />
                </View>
              </Panel>
            ) : item.type === 'outage' ? (
              <Panel>
                <StatusChip
                  tone={item.job.maybe_sent ? 'attention' : 'neutral'}
                  label={item.job.maybe_sent ? 'May already be sent' : 'Not sent'}
                />
                <View style={styles.tight}>
                  <ThemedText strong>{item.job.title}</ThemedText>
                  <ThemedText tone="secondary">{item.job.company}</ThemedText>
                  <ThemedText variant="caption" tone="secondary" selectable>
                    {item.job.to}
                  </ThemedText>
                  <ThemedText variant="caption" tone="secondary" tnum>
                    {formatRelativeTime(item.job.at)}
                  </ThemedText>
                </View>
              </Panel>
            ) : (
              <View style={styles.tight}>
                {item.unsentCount > 0 ? (
                  <ActionButton label={`Retry unsent (${item.unsentCount})`} onPress={() => retry(false)} />
                ) : null}
                {item.maybeCount > 0 ? (
                  <ActionButton label={`Retry all (${item.total})`} variant="danger" onPress={() => retry(true)} />
                ) : null}
              </View>
            )}
          </View>
        )}
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No decisions waiting"
                message="Unsure messages and outage jobs show here."
                actionLabel="Back to Home"
                onAction={() => router.replace(asHref('/(tabs)/home'))}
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
  header: { gap: spacing.s2, paddingBottom: spacing.s1 },
  item: { paddingBottom: spacing.s2 },
  tight: { gap: spacing.s1 },
});
