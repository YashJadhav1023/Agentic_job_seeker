import { router } from 'expo-router';
import { RefreshCw } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { RecruiterReplyStatus } from '@/types';
import { formatClockTime, formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, useServerFirst } from '../../home/_layout';

const STATUS: Record<Exclude<RecruiterReplyStatus, 'ignored'>, { label: string; tone: StatusTone }> = {
  pending_review: { label: 'Draft to check', tone: 'attention' },
  sending: { label: 'Sending…', tone: 'accent' },
  sent: { label: 'Sent', tone: 'verified' },
  send_uncertain: { label: 'Status unknown', tone: 'attention' },
};

export default function RepliesScreen() {
  const { recruiterReplies, ignoreReply, liveApi, syncNow } = useAppStore();
  const [scanNote, setScanNote] = useState<string>();
  const [scanning, setScanning] = useState(false);
  const scan = useServerFirst();
  const [scannedAt, setScannedAt] = useState<string | null>(null);
  const runScan = () => {
    if (!liveApi) return scan.run('scan', () => setScannedAt(new Date().toISOString()));
    if (scanning) return;
    setScanning(true);
    setScanNote(undefined);
    liveApi
      .scanInbox()
      .then((reply) => {
        const r = (reply ?? {}) as { status?: string; error?: string; replies_found?: number; scanned?: number };
        setScanNote(
          r.error ??
            (r.status === 'no_credentials'
              ? 'Link Gmail in Accounts first.'
              : `Scanned ${r.scanned ?? 0} messages, ${r.replies_found ?? 0} new replies.`)
        );
        return syncNow();
      })
      .catch((error) => setScanNote(error instanceof Error ? error.message : 'The server did not answer.'))
      .finally(() => setScanning(false));
  };

  return (
    <ScreenScroll header={<HeroHeader title="Recruiter replies" onBack={goBack} />}>
      <DataGate emptyTitle="No replies yet" emptyMessage="Scan Gmail to look for new ones.">
        <ActionButton label="Scan Gmail" icon={RefreshCw} loading={scan.busy !== null || scanning} onPress={runScan} />
        {scanNote ? (
          <ThemedText variant="caption" tone="secondary" accessibilityLiveRegion="polite">
            {scanNote}
          </ThemedText>
        ) : null}
        {scannedAt ? (
          <ThemedText variant="caption" tone="secondary" tnum accessibilityLiveRegion="polite">
            {`Scanned at ${formatClockTime(scannedAt)}. No new replies.`}
          </ThemedText>
        ) : null}

        {recruiterReplies.every((r) => r.status === 'ignored') ? (
          <StateView
            state="empty"
            title="No replies yet"
            message="Scan Gmail to look for new ones."
            actionLabel="Scan Gmail"
            onAction={runScan}
          />
        ) : null}

        {recruiterReplies.map((reply) =>
          reply.status === 'ignored' ? null : (
            <Panel key={reply.id}>
              <HairlineRow
                title={reply.from_name}
                subtitle={reply.company}
                onPress={() => router.push(asHref(`/(tabs)/jobs/replies/${reply.id}`))}
              />
              <View style={styles.tight}>
                <ThemedText strong>{reply.subject}</ThemedText>
                <ThemedText tone="secondary" numberOfLines={2}>
                  {reply.snippet}
                </ThemedText>
                <ThemedText variant="caption" tone="tertiary" tnum>
                  {formatRelativeTime(reply.received_at)}
                </ThemedText>
              </View>
              <StatusChip tone={STATUS[reply.status].tone} label={STATUS[reply.status].label} />
              {reply.status === 'pending_review' ? (
                <ActionButton
                  label="Ignore"
                  variant="quiet"
                  accessibilityLabel={`Ignore reply from ${reply.from_name}`}
                  onPress={() => ignoreReply(reply.id)}
                />
              ) : reply.status !== 'sent' ? (
                <ThemedText variant="caption" tone="secondary">
                  Can’t be ignored until the send result is known.
                </ThemedText>
              ) : null}
            </Panel>
          )
        )}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  tight: { gap: spacing.micro },
});
