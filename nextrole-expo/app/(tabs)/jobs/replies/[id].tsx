import { router, useLocalSearchParams } from 'expo-router';
import { FileText, X } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { Alert, StyleSheet, Switch, View } from 'react-native';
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
import { BORDER_CURVE, radius, spacing, useTheme } from '@/theme';
import type { RecruiterReply, RecruiterReplyStatus } from '@/types';
import { afterSave, formatBytes, formatRelativeTime } from '@/utils';

import { DataGate, Panel, useHasData } from '../../home/_layout';
import { TextField } from '../_layout';

function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/replies'));
}

interface ReplyWithTopic extends RecruiterReply {
  classification?: string;
}

function topicLabel(raw?: string): string {
  const key = (raw ?? '').trim().toLowerCase();
  if (!key || key === 'ignored') return '';
  if (key === 'interview_invite') return 'Interview';
  if (key === 'ctc_inquiry') return 'Salary';
  if (key === 'rejection') return 'Rejection';
  if (key === 'status_update') return 'Update';
  return `${key[0].toUpperCase()}${key.slice(1).replace(/_/g, ' ')}`;
}

function isReplyNeeded(status: RecruiterReplyStatus, classification?: string): boolean {
  const topic = (classification ?? '').trim().toLowerCase();
  return status === 'pending_review' && (topic.startsWith('interview') || topic === 'ctc_inquiry');
}

function canDismissReply(reply: ReplyWithTopic): boolean {
  return (
    reply.status !== 'sent' &&
    reply.status !== 'sending' &&
    reply.status !== 'send_uncertain' &&
    reply.status !== 'ignored' &&
    (reply.classification ?? '').toLowerCase() !== 'ignored'
  );
}

export default function ReplyScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const numericId = Number(id);
  const { getReplyById, liveApi } = useAppStore();
  const hasData = useHasData();
  const storeReply = getReplyById(numericId) as ReplyWithTopic | undefined;
  const [liveReply, setLiveReply] = useState<ReplyWithTopic | null>(null);

  useEffect(() => {
    if (!liveApi || !Number.isFinite(numericId)) return;
    let active = true;
    void liveApi
      .replies({ limit: 50 })
      .then((res) => {
        if (!active) return;
        const rows = Array.isArray(res?.replies) ? res.replies : [];
        const match = rows.find((item) => Number((item as Record<string, unknown>)?.id) === numericId) as
          | Record<string, unknown>
          | undefined;
        if (!match) return;
        const rawStatus = String(match.status ?? 'pending_review');
        const status: RecruiterReplyStatus =
          rawStatus === 'pending_review' ||
          rawStatus === 'sending' ||
          rawStatus === 'sent' ||
          rawStatus === 'send_uncertain' ||
          rawStatus === 'ignored'
            ? rawStatus
            : 'pending_review';
        const from = String(match.from_email ?? match.sender ?? match.from_addr ?? '');
        const body = String(match.incoming_body ?? match.body ?? match.snippet ?? '');
        setLiveReply({
          id: numericId,
          from_name: String(match.from_name ?? '') || from,
          from_email: from,
          company: String(match.company ?? ''),
          job_id: match.job_id ? Number(match.job_id) : undefined,
          job_title: typeof match.job_title === 'string' ? match.job_title : undefined,
          subject: String(match.subject ?? ''),
          received_at: String(match.received_at ?? match.created_at ?? ''),
          snippet: String(match.snippet ?? '') || body.slice(0, 140),
          incoming_body: body,
          draft: String(match.draft ?? match.draft_reply ?? ''),
          attach_resume: match.attach_resume === true || match.attach_resume === 1,
          status,
          classification: typeof match.classification === 'string' ? match.classification : undefined,
        });
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [liveApi, numericId]);

  const reply = liveReply ?? storeReply;

  if (!reply || !hasData) {
    return (
      <ScreenScroll header={<HeroHeader title="Reply" onBack={goBack} />}>
        <DataGate emptyTitle="No reply to show" emptyMessage="Reload to fetch this reply again." skeleton="card">
          <StateView
            state="empty"
            title="Reply not found"
            message="It may have been removed."
            actionLabel="Back to replies"
            onAction={() => router.replace(asHref('/replies'))}
          />
        </DataGate>
      </ScreenScroll>
    );
  }

  return <Editor key={reply.id} reply={reply} />;
}

function Editor({ reply }: { reply: ReplyWithTopic }) {
  const { colors } = useTheme();
  const {
    saveReplyDraft,
    sendReplyConfirmed,
    ignoreReply,
    openReceipt,
    resumeMeta,
    liveApi,
    syncNow,
  } = useAppStore();
  const bottom = useBottomClearance();
  const [draft, setDraft] = useState(reply.draft);
  const [attach, setAttach] = useState(true);
  const [fullMessage, setFullMessage] = useState(false);
  const [saving, setSaving] = useState(false);
  const [dismissing, setDismissing] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; isError: boolean } | null>(null);

  const editable = reply.status === 'pending_review';
  const saved = draft === reply.draft;
  const empty = draft.trim().length === 0;
  const subject = reply.subject.toLowerCase().startsWith('re:') ? reply.subject : `Re: ${reply.subject}`;
  const bodyText = reply.incoming_body.trim();
  const isLong = bodyText.length > 320 || (bodyText.match(/\n/g)?.length ?? 0) > 7;
  const topic = topicLabel(reply.classification);
  const needsReply = isReplyNeeded(reply.status, reply.classification);
  const dismissable = canDismissReply(reply);

  const handleSave = async () => {
    if (saving || !editable) return;
    setSaving(true);
    setFeedback(null);
    try {
      await afterSave(saveReplyDraft(reply.id, draft.trim()), (ok) => {
        setFeedback(
          ok
            ? { text: 'Draft saved. It has not been sent.', isError: false }
            : { text: 'Could not save draft.', isError: true }
        );
      });
    } catch (error) {
      setFeedback({
        text: error instanceof Error ? error.message : 'Could not save draft.',
        isError: true,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDismiss = () => {
    if (!dismissable || dismissing) return;
    if (!liveApi) {
      ignoreReply(reply.id);
      goBack();
      return;
    }
    Alert.alert(
      'Dismiss this message?',
      'It will be hidden from your to-review list. Nothing is sent.',
      [
        { text: 'Keep', style: 'cancel' },
        {
          text: 'Dismiss',
          style: 'destructive',
          onPress: () => {
            setDismissing(true);
            setFeedback(null);
            void liveApi
              .ignoreReply(reply.id)
              .then(async (res) => {
                const r = (res ?? {}) as { ok?: boolean; error?: string };
                if (r.ok === false) {
                  throw new Error(r.error ?? 'Could not dismiss.');
                }
                await syncNow();
                goBack();
              })
              .catch((error) => {
                setFeedback({
                  text: error instanceof Error ? error.message : 'Could not dismiss.',
                  isError: true,
                });
              })
              .finally(() => setDismissing(false));
          },
        },
      ]
    );
  };

  const send = () => {
    if (!reply.from_email.trim()) {
      setFeedback({ text: 'The sender address is missing.', isError: true });
      return;
    }
    openReceipt({
      id: `send_reply:${reply.id}`,
      title: `Send reply to ${reply.company || reply.from_name}`,
      subtitle: 'This email leaves your Gmail and cannot be recalled.',
      slideLabel: 'Slide to send reply',
      fallbackButtonLabel: 'Send this reply',
      verifiedTitle: 'Reply sent',
      tone: 'accent',
      payload: { draft: draft.trim(), attachResume: attach, to: reply.from_email },
      details: [
        { label: 'To', value: reply.from_email, selectable: true },
        { label: 'Subject', value: subject },
        { label: 'Message', value: draft.trim() },
        { label: 'Resume attached', value: attach ? `Yes (${resumeMeta.filename || 'current resume'})` : 'No' },
      ],
      onConfirm: async () => {
        saveReplyDraft(reply.id, draft.trim());
        sendReplyConfirmed(reply.id);
        return {
          status: 'verified',
          title: 'Reply sent',
          message: 'Confirmed by server response.',
          ctaLabel: 'Done',
        };
      },
    });
  };

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <ScreenScroll
        header={<HeroHeader title={reply.from_name} subtitle={reply.company} onBack={goBack} />}
        contentContainerStyle={{ paddingBottom: spacing.s3 }}
        bottomOffset={spacing.s8 * 2}
      >
        <DataGate emptyTitle="No reply to show" emptyMessage="Reload to fetch this reply again.">
          <View style={styles.pillRow}>
            {topic ? <StatusChip label={topic} /> : null}
            {needsReply ? (
              <StatusChip tone="attention" label="Reply needed" />
            ) : reply.status === 'sent' ? (
              <StatusChip tone="verified" label="Sent" />
            ) : reply.status === 'send_uncertain' ? (
              <StatusChip tone="attention" label="Status unknown. Check Sent mail." />
            ) : reply.status === 'sending' ? (
              <StatusChip tone="accent" label="Sending…" />
            ) : (
              <StatusChip label="To review" />
            )}
          </View>

          <Panel>
            <View style={styles.tight}>
              <ThemedText strong>{reply.subject || 'No subject'}</ThemedText>
              <ThemedText variant="caption" tone="secondary" selectable>
                {reply.from_email}
              </ThemedText>
              {reply.received_at ? (
                <ThemedText variant="caption" tone="tertiary" tnum>
                  {formatRelativeTime(reply.received_at)}
                </ThemedText>
              ) : null}
            </View>
            {isLong && !fullMessage ? (
              <ThemedText numberOfLines={7}>
                {bodyText}
              </ThemedText>
            ) : (
              <ThemedText selectable>
                {bodyText || 'The message text is not available.'}
              </ThemedText>
            )}
            {isLong ? (
              <View style={styles.toggleRow}>
                <ActionButton
                  label={fullMessage ? 'Show less' : 'Read the whole message'}
                  variant="quiet"
                  dense
                  accessibilityState={{ expanded: fullMessage }}
                  onPress={() => setFullMessage((prev) => !prev)}
                />
              </View>
            ) : null}
          </Panel>

          <TextField
            label={editable ? 'Your reply' : 'Your reply (locked)'}
            multiline
            editable={editable}
            value={draft}
            onChangeText={setDraft}
          />

          <ThemedText variant="caption" tone="secondary">
            Check names, salary, availability and other facts before sending.
          </ThemedText>

          {editable || dismissable ? (
            <HairlineGroup>
              {editable ? (
                <HairlineRow
                  icon={FileText}
                  title="Attach my current resume"
                  subtitle={resumeMeta.filename ? `${resumeMeta.filename}, ${formatBytes(resumeMeta.bytes)}` : undefined}
                  trailing={
                    <Switch
                      accessibilityLabel="Attach resume"
                      value={attach}
                      onValueChange={setAttach}
                      trackColor={{ true: colors.accent, false: colors.borderStrong }}
                      thumbColor={colors.surface}
                    />
                  }
                />
              ) : null}
              {dismissable ? (
                <HairlineRow
                  icon={X}
                  title={dismissing ? 'Dismissing…' : 'Dismiss this message'}
                  subtitle="Hides it from your list. Nothing is sent."
                  disabled={dismissing || saving}
                  onPress={handleDismiss}
                />
              ) : null}
            </HairlineGroup>
          ) : null}

          {!editable ? (
            <View
              style={[
                styles.noticeBox,
                {
                  backgroundColor: reply.status === 'sent' ? colors.verifiedSoft : colors.attentionSoft,
                  borderColor: reply.status === 'sent' ? colors.verified : colors.attentionBorder,
                },
              ]}
            >
              <ThemedText
                variant="caption"
                tone={reply.status === 'sent' ? 'verified' : 'attention'}
              >
                {reply.status === 'sent'
                  ? 'This reply has already been sent.'
                  : 'This reply is being sent, or we could not confirm that it was. Refresh the inbox before you try again.'}
              </ThemedText>
            </View>
          ) : null}

          {feedback ? (
            <ThemedText
              variant="caption"
              tone={feedback.isError ? 'danger' : 'secondary'}
              accessibilityLiveRegion="polite"
              selectable
            >
              {feedback.text}
            </ThemedText>
          ) : null}
        </DataGate>
      </ScreenScroll>

      {editable ? (
        <KeyboardStickyView offset={{ closed: 0, opened: bottom - spacing.s1 }}>
          <View style={[styles.footer, { backgroundColor: colors.canvas, paddingBottom: bottom }]}>
            <ThemedText variant="caption" tone="secondary" accessibilityLiveRegion="polite" style={styles.status}>
              {saving
                ? 'Saving draft…'
                : saved
                  ? attach
                    ? 'Draft saved · Resume attached'
                    : 'Draft saved · No attachment'
                  : 'Unsaved changes'}
            </ThemedText>
            <View style={styles.buttons}>
              <ActionButton
                label="Save draft"
                variant="secondary"
                style={styles.flex}
                disabled={saved || saving || dismissing}
                loading={saving}
                onPress={() => void handleSave()}
              />
              <ActionButton
                label="Review and send"
                style={styles.flex}
                disabled={empty || saving || dismissing}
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
  pillRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  toggleRow: { alignItems: 'flex-start' },
  noticeBox: {
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  footer: { paddingTop: spacing.s1, paddingHorizontal: spacing.s2, gap: spacing.s1 },
  status: { textAlign: 'center' },
  buttons: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
