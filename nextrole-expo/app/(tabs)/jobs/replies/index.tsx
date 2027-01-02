import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { AlertTriangle, RefreshCw, X } from 'lucide-react-native';
import React, { memo, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  View,
} from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { RecruiterReply, RecruiterReplyStatus } from '@/types';
import { formatRelativeTime, hapticSelection } from '@/utils';

import { DataGate, useGutter, useHasData } from '../../home/_layout';

function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/(tabs)/jobs'));
}

type InboxTab = 'all' | 'pending_review' | 'sent';

interface ReplyRowItem extends RecruiterReply {
  classification?: string;
}

const TABS: ReadonlyArray<{ value: InboxTab; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'pending_review', label: 'To review' },
  { value: 'sent', label: 'Sent' },
];

const STATUS_META: Record<Exclude<RecruiterReplyStatus, 'ignored'>, { label: string; tone: StatusTone }> = {
  pending_review: { label: 'To review', tone: 'neutral' },
  sending: { label: 'Sending…', tone: 'accent' },
  sent: { label: 'Sent', tone: 'verified' },
  send_uncertain: { label: 'Status unknown', tone: 'attention' },
};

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

function canDismissReply(reply: ReplyRowItem): boolean {
  return (
    reply.status !== 'sent' &&
    reply.status !== 'sending' &&
    reply.status !== 'send_uncertain' &&
    reply.status !== 'ignored' &&
    (reply.classification ?? '').toLowerCase() !== 'ignored'
  );
}

function mapRawReply(raw: Record<string, unknown>): ReplyRowItem {
  const from = String(raw.from_email ?? raw.sender ?? raw.from_addr ?? '');
  const body = String(raw.incoming_body ?? raw.body ?? raw.snippet ?? '');
  const rawStatus = String(raw.status ?? 'pending_review');
  const status: RecruiterReplyStatus =
    rawStatus === 'pending_review' ||
    rawStatus === 'sending' ||
    rawStatus === 'sent' ||
    rawStatus === 'send_uncertain' ||
    rawStatus === 'ignored'
      ? rawStatus
      : 'pending_review';
  return {
    id: Number(raw.id ?? 0),
    from_name: String(raw.from_name ?? '') || from,
    from_email: from,
    company: String(raw.company ?? ''),
    job_id: raw.job_id ? Number(raw.job_id) : undefined,
    job_title: typeof raw.job_title === 'string' ? raw.job_title : undefined,
    subject: String(raw.subject ?? ''),
    received_at: String(raw.received_at ?? raw.created_at ?? ''),
    snippet: String(raw.snippet ?? '') || body.slice(0, 140),
    incoming_body: body,
    draft: String(raw.draft ?? raw.draft_reply ?? ''),
    attach_resume: raw.attach_resume === true || raw.attach_resume === 1,
    status,
    classification: typeof raw.classification === 'string' ? raw.classification : undefined,
  };
}

interface ReplyCardProps {
  reply: ReplyRowItem;
  busy: boolean;
  onOpen: (id: number) => void;
  onDismiss: (reply: ReplyRowItem) => void;
}

const ReplyCard = memo(function ReplyCard({ reply, busy, onOpen, onDismiss }: ReplyCardProps) {
  const { colors } = useTheme();
  const topic = topicLabel(reply.classification);
  const needsReply = isReplyNeeded(reply.status, reply.classification);
  const dismissable = canDismissReply(reply);
  const sender = reply.from_name || reply.from_email || 'Sender not provided';
  const statusMeta = reply.status === 'ignored' ? null : STATUS_META[reply.status];

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${reply.subject || 'No subject'}, from ${sender}`}
      onPress={() => onOpen(reply.id)}
      style={({ pressed }) => [
        styles.card,
        {
          backgroundColor: pressed ? colors.surfaceRowPressed : colors.surfacePanel,
          borderTopColor: colors.specularTop,
        },
      ]}
    >
      <View style={styles.cardHeader}>
        <View style={styles.cardText}>
          <ThemedText strong numberOfLines={1}>
            {reply.subject || 'No subject'}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
            {[sender, reply.company].filter(Boolean).join(' · ')}
          </ThemedText>
        </View>
        {dismissable ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`Dismiss reply from ${sender}`}
            hitSlop={spacing.s1}
            disabled={busy}
            onPress={(e) => {
              e.stopPropagation();
              onDismiss(reply);
            }}
            style={({ pressed }) => [
              styles.dismissBtn,
              { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
            ]}
          >
            <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          </Pressable>
        ) : null}
      </View>

      {reply.snippet ? (
        <ThemedText variant="caption" tone="secondary" numberOfLines={2}>
          {reply.snippet}
        </ThemedText>
      ) : null}

      <View style={styles.pillRow}>
        {topic ? <StatusChip label={topic} /> : null}
        {needsReply ? (
          <StatusChip tone="attention" label="Reply needed" />
        ) : statusMeta ? (
          <StatusChip tone={statusMeta.tone} label={statusMeta.label} />
        ) : null}
      </View>

      {reply.received_at ? (
        <ThemedText variant="caption" tone="tertiary" tnum>
          {formatRelativeTime(reply.received_at)}
        </ThemedText>
      ) : null}
    </Pressable>
  );
});

export default function RepliesScreen() {
  const { colors } = useTheme();
  const {
    recruiterReplies,
    ignoreReply,
    accountsOverview,
    liveApi,
    syncNow,
  } = useAppStore();
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();

  const [tab, setTab] = useState<InboxTab>('all');
  const [liveRows, setLiveRows] = useState<ReplyRowItem[] | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [dismissingId, setDismissingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ text: string; isError: boolean } | null>(null);

  const fetchLive = useCallback(
    async (activeTab: InboxTab) => {
      if (!liveApi) {
        setLiveRows(null);
        return;
      }
      try {
        const reply = await liveApi.replies({
          status: activeTab === 'all' ? undefined : activeTab,
          limit: 50,
        });
        const list = Array.isArray(reply?.replies) ? reply.replies : [];
        setLiveRows(list.map((row) => mapRawReply((row ?? {}) as Record<string, unknown>)));
      } catch (error) {
        setNotice({
          text: error instanceof Error ? error.message : 'Could not refresh replies.',
          isError: true,
        });
      }
    },
    [liveApi]
  );

  useEffect(() => {
    if (liveApi) void fetchLive(tab);
  }, [liveApi, tab, fetchLive]);

  const gmailLinked =
    accountsOverview.gmail.app_password && accountsOverview.gmail.user.trim().length > 0;
  const showGmailBanner = hasData && !gmailLinked;

  const sourceRows = useMemo<ReplyRowItem[]>(() => {
    if (liveApi && liveRows) return liveRows;
    return recruiterReplies as ReplyRowItem[];
  }, [liveApi, liveRows, recruiterReplies]);

  const displayedRows = useMemo(() => {
    return sourceRows.filter((reply) => {
      if (reply.status === 'ignored' || (reply.classification ?? '').toLowerCase() === 'ignored') {
        return false;
      }
      if (tab === 'pending_review') return reply.status === 'pending_review';
      if (tab === 'sent') return reply.status === 'sent';
      return true;
    });
  }, [sourceRows, tab]);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    setNotice(null);
    try {
      if (liveApi) {
        await Promise.all([fetchLive(tab), syncNow()]);
      }
    } finally {
      setRefreshing(false);
    }
  }, [fetchLive, liveApi, syncNow, tab]);

  const runScan = useCallback(async () => {
    if (scanning) return;
    setScanning(true);
    setNotice(null);
    try {
      if (!liveApi) {
        setNotice({ text: 'Inbox checked. No new sample replies.', isError: false });
        return;
      }
      const reply = (await liveApi.scanInbox()) as {
        status?: string;
        error?: string;
        replies_found?: number;
        scanned?: number;
      } | null;
      if (reply?.error) {
        setNotice({ text: reply.error, isError: true });
        return;
      }
      setNotice({
        text:
          reply?.status === 'no_credentials'
            ? 'Connect Gmail in Accounts first.'
            : `Scanned ${reply?.scanned ?? 0} messages, ${reply?.replies_found ?? 0} new replies.`,
        isError: reply?.status === 'no_credentials',
      });
      await Promise.all([fetchLive(tab), syncNow()]);
    } catch (error) {
      setNotice({
        text: error instanceof Error ? error.message : 'The server did not answer.',
        isError: true,
      });
    } finally {
      setScanning(false);
    }
  }, [fetchLive, liveApi, scanning, syncNow, tab]);

  const handleOpen = useCallback((id: number) => {
    router.push(asHref(`/replies/${id}`));
  }, []);

  const handleDismiss = useCallback(
    (reply: ReplyRowItem) => {
      if (!canDismissReply(reply) || dismissingId !== null) return;
      if (!liveApi) {
        ignoreReply(reply.id);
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
              setDismissingId(reply.id);
              void liveApi
                .ignoreReply(reply.id)
                .then(async (res) => {
                  const r = (res ?? {}) as { ok?: boolean; error?: string };
                  if (r.ok === false) {
                    throw new Error(r.error ?? 'Could not dismiss.');
                  }
                  setNotice({ text: 'Message dismissed. Nothing was sent.', isError: false });
                  await Promise.all([fetchLive(tab), syncNow()]);
                })
                .catch((error) => {
                  setNotice({
                    text: error instanceof Error ? error.message : 'Could not dismiss.',
                    isError: true,
                  });
                })
                .finally(() => setDismissingId(null));
            },
          },
        ]
      );
    },
    [dismissingId, fetchLive, ignoreReply, liveApi, syncNow, tab]
  );

  const renderItem = useCallback(
    ({ item }: { item: ReplyRowItem }) => (
      <View style={gutter}>
        <ReplyCard
          reply={item}
          busy={dismissingId === item.id}
          onOpen={handleOpen}
          onDismiss={handleDismiss}
        />
      </View>
    ),
    [dismissingId, gutter, handleDismiss, handleOpen]
  );

  const listHeader = (
    <View style={[gutter, styles.headerBody]}>
      <DataGate emptyTitle="No replies yet" emptyMessage="Scan Gmail to look for new ones.">
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.tabsRow}
          keyboardShouldPersistTaps="handled"
        >
          {TABS.map((item) => {
            const active = tab === item.value;
            return (
              <Pressable
                key={item.value}
                accessibilityRole="tab"
                accessibilityState={{ selected: active }}
                onPress={() => {
                  hapticSelection();
                  setTab(item.value);
                }}
                style={({ pressed }) => [
                  styles.tabPill,
                  {
                    borderColor: active ? colors.accent : colors.borderStrong,
                    backgroundColor: active
                      ? colors.accentSoft
                      : pressed
                        ? colors.surfaceRowPressed
                        : 'transparent',
                  },
                ]}
              >
                <ThemedText
                  variant="caption"
                  strong={active}
                  color={active ? colors.accentInk : colors.inkSecondary}
                >
                  {item.label}
                </ThemedText>
              </Pressable>
            );
          })}
        </ScrollView>

        <ActionButton
          label={scanning ? 'Checking your inbox…' : 'Check inbox'}
          icon={RefreshCw}
          loading={scanning}
          disabled={scanning}
          onPress={() => void runScan()}
        />

        {notice ? (
          <View
            style={[
              styles.noticeBox,
              {
                backgroundColor: notice.isError ? colors.dangerSoft : colors.surfacePanel,
                borderColor: notice.isError ? colors.danger : colors.borderSubtle,
              },
            ]}
          >
            <ThemedText
              variant="caption"
              tone={notice.isError ? 'danger' : 'secondary'}
              accessibilityLiveRegion="polite"
              selectable
            >
              {notice.text}
            </ThemedText>
          </View>
        ) : null}

        {showGmailBanner ? (
          <View
            style={[
              styles.bannerBox,
              {
                backgroundColor: colors.attentionSoft,
                borderColor: colors.attentionBorder,
              },
            ]}
          >
            <View style={styles.bannerTop}>
              <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <ThemedText variant="caption" tone="attention" style={styles.flex}>
                Connect Gmail in Accounts to scan your inbox.
              </ThemedText>
            </View>
            <ActionButton
              label="Open Accounts"
              variant="secondary"
              dense
              onPress={() => router.push(asHref('/(tabs)/profile/accounts'))}
            />
          </View>
        ) : null}
      </DataGate>
    </View>
  );

  const listFooter =
    hasData && displayedRows.length >= 50 ? (
      <View style={[gutter, styles.footer]}>
        <ThemedText variant="caption" tone="secondary" style={styles.center}>
          Only the latest 50 replies are shown.
        </ThemedText>
      </View>
    ) : null;

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <HeroHeader
        title="Recruiter inbox"
        onBack={goBack}
        trailing={
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Refresh replies"
            hitSlop={spacing.s1}
            onPress={() => void handleRefresh()}
            style={({ pressed }) => [
              styles.headerIcon,
              { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
            ]}
          >
            <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
          </Pressable>
        }
      />

      <FlashList
        data={hasData ? displayedRows : []}
        keyExtractor={(reply) => String(reply.id)}
        estimatedItemSize={128}
        contentContainerStyle={{ paddingBottom: bottom }}
        ItemSeparatorComponent={Separator}
        ListHeaderComponent={listHeader}
        ListFooterComponent={listFooter}
        renderItem={renderItem}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void handleRefresh()}
            tintColor={colors.accent}
            colors={[colors.accent]}
          />
        }
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No replies here"
                message="Tap Check inbox to look for recruiter messages. You decide what is sent."
                actionLabel="Check inbox"
                onAction={() => void runScan()}
              />
            </View>
          ) : null
        }
      />

      <StatusBarScrim tone="panel" />
    </View>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  flex: { flex: 1 },
  center: { textAlign: 'center' },
  headerIcon: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  headerBody: { paddingTop: spacing.s2, paddingBottom: spacing.s2, gap: spacing.s2 },
  tabsRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1, paddingEnd: spacing.s2 },
  tabPill: {
    minHeight: layout.pillVisualHeight,
    paddingHorizontal: spacing.s2,
    borderRadius: radius.full,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  noticeBox: {
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  bannerBox: {
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    gap: spacing.s1,
  },
  bannerTop: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  card: {
    padding: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
    gap: spacing.s1,
  },
  cardHeader: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  cardText: { flex: 1, minWidth: 0, gap: spacing.micro },
  dismissBtn: {
    width: layout.pillVisualHeight,
    height: layout.pillVisualHeight,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pillRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  separator: { height: spacing.s1 },
  footer: { paddingTop: spacing.s2 },
});
