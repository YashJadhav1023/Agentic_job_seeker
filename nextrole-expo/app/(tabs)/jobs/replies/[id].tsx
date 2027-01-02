import { router, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { StyleSheet, Switch, View } from 'react-native';
import { KeyboardStickyView } from 'react-native-keyboard-controller';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { RecruiterReply } from '@/types';
import { formatBytes, formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, useHasData, useServerFirst } from '../../home/_layout';
import { TextField } from '../_layout';

export default function ReplyScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { getReplyById } = useAppStore();
  const hasData = useHasData();
  const reply = getReplyById(Number(id));

  if (!reply || !hasData) {
    return (
      <ScreenScroll header={<HeroHeader title="Reply" onBack={goBack} />}>
        <DataGate emptyTitle="No reply to show" emptyMessage="Reload to fetch this reply again." skeleton="card">
          <StateView
            state="empty"
            title="Reply not found"
            message="It may have been removed."
            actionLabel="Back to replies"
            onAction={() => router.replace(asHref('/(tabs)/jobs/replies'))}
          />
        </DataGate>
      </ScreenScroll>
    );
  }

  return <Editor key={reply.id} reply={reply} />;
}

function Editor({ reply }: { reply: RecruiterReply }) {
  const { colors } = useTheme();
  const { saveReplyDraft, sendReplyConfirmed, openReceipt, resumeMeta } = useAppStore();
  const bottom = useBottomClearance();
  const save = useServerFirst();
  const [draft, setDraft] = useState(reply.draft);
  const [attach, setAttach] = useState(reply.attach_resume);

  const editable = reply.status === 'pending_review';
  const saved = draft === reply.draft;
  const empty = draft.trim().length === 0;
  const subject = reply.subject.startsWith('Re:') ? reply.subject : `Re: ${reply.subject}`;

  const send = () =>
    openReceipt({
      id: `send_reply:${reply.id}`,
      title: `Send reply to ${reply.company}`,
      subtitle: 'This email leaves your Gmail and cannot be recalled.',
      slideLabel: 'Slide to send reply',
      fallbackButtonLabel: 'Send this reply',
      verifiedTitle: 'Reply sent',
      tone: 'accent',
      payload: { draft, attachResume: attach, to: reply.from_email },
      details: [
        { label: 'To', value: reply.from_email, selectable: true },
        { label: 'Subject', value: subject },
        { label: 'Message', value: draft },
        { label: 'Resume attached', value: attach ? `Yes (${resumeMeta.filename})` : 'No' },
      ],
      onConfirm: async () => {
        saveReplyDraft(reply.id, draft);
        sendReplyConfirmed(reply.id);
        return { status: 'verified', title: 'Reply sent', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <ScreenScroll
        header={<HeroHeader title={reply.from_name} subtitle={reply.company} onBack={goBack} />}
        contentContainerStyle={{ paddingBottom: spacing.s3 }}
        bottomOffset={spacing.s8 * 2}
      >
        <DataGate emptyTitle="No reply to show" emptyMessage="Reload to fetch this reply again.">
          <Panel>
            <View style={styles.tight}>
              <ThemedText strong>{reply.subject}</ThemedText>
              <ThemedText variant="caption" tone="secondary" selectable>
                {reply.from_email}
              </ThemedText>
              <ThemedText variant="caption" tone="tertiary" tnum>
                {formatRelativeTime(reply.received_at)}
              </ThemedText>
            </View>
            <ThemedText selectable>{reply.incoming_body}</ThemedText>
          </Panel>

          {reply.status === 'sent' ? <StatusChip tone="verified" label="Sent" /> : null}
          {reply.status === 'send_uncertain' ? (
            <StatusChip tone="attention" label="Status unknown. Check Sent mail." />
          ) : null}
          {reply.status === 'sending' ? <StatusChip tone="accent" label="Sending…" /> : null}

          <TextField
            label={editable ? 'Your reply' : 'Your reply (locked)'}
            multiline
            editable={editable}
            value={draft}
            onChangeText={setDraft}
          />

          {editable ? (
            <HairlineGroup>
              <HairlineRow
                title="Attach resume"
                subtitle={`${resumeMeta.filename}, ${formatBytes(resumeMeta.bytes)}`}
                trailing={
                  <Switch
                    accessibilityLabel="Attach resume"
                    value={attach}
                    onValueChange={setAttach}
                    trackColor={{ true: colors.accent, false: colors.borderStrong }}
                    thumbColor={colors.inkPrimary}
                  />
                }
              />
            </HairlineGroup>
          ) : null}
        </DataGate>
      </ScreenScroll>

      {editable ? (
        <KeyboardStickyView offset={{ closed: 0, opened: bottom - spacing.s1 }}>
          <View style={[styles.footer, { backgroundColor: colors.canvas, paddingBottom: bottom }]}>
            <ThemedText variant="caption" tone="secondary" accessibilityLiveRegion="polite" style={styles.status}>
              {save.busy ? 'Saving draft…' : saved ? 'Draft saved' : 'Unsaved changes'}
            </ThemedText>
            <View style={styles.buttons}>
              <ActionButton
                label="Save draft"
                variant="secondary"
                style={styles.flex}
                disabled={saved}
                loading={save.busy !== null}
                onPress={() => save.run('save', () => saveReplyDraft(reply.id, draft))}
              />
              <ActionButton
                label="Send reply"
                style={styles.flex}
                disabled={empty || save.busy !== null}
                onPress={send}
              />
            </View>
          </View>
        </KeyboardStickyView>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  tight: { gap: spacing.micro },
  footer: { paddingTop: spacing.s1, paddingHorizontal: spacing.s2, gap: spacing.s1 },
  status: { textAlign: 'center' },
  buttons: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
