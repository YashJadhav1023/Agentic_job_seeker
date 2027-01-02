import { router, Stack } from 'expo-router';
import { AlertCircle } from 'lucide-react-native';
import React, { useState } from 'react';
import { Pressable, StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { asHref, StateView, ThemedText } from '@/components';
import type { SkeletonPreset } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme, useThemeColors } from '@/theme';
import type { Job, RunStatus } from '@/types';
import { afterSave, formatClockTime, hapticSelection, platformLabel } from '@/utils';

export const unstable_settings = { initialRouteName: 'index' };

export default function HomeLayout() {
  const colors = useThemeColors();
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }} />;
}

// Helpers shared by the Home and Jobs screens.

/** Stand-in for a server round trip until the real adapter exists. */
export const MOCK_SERVER_MS = 600;

export const RUN_STATUS_WORD: Record<RunStatus, string> = {
  queued: 'Queued',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Stopped',
};

export function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/(tabs)/home'));
}

export function useHasData(): boolean {
  const adapterMode = useStoreSelector((s) => s.adapterMode);
  return adapterMode === 'content' || adapterMode === 'stale';
}

export function useIsLive(): boolean {
  return useStoreSelector(
    (s) => !s.automationStatus.dry_run && s.automationStatus.real_actions_allowed
  );
}

/** Renders the loading, empty, error and stale states around a screen's content. */
export function DataGate({
  emptyTitle,
  emptyMessage,
  skeleton = 'list',
  children,
}: {
  emptyTitle: string;
  emptyMessage: string;
  skeleton?: SkeletonPreset;
  children?: React.ReactNode;
}) {
  const { colors } = useTheme();
  const { adapterMode, setAdapterMode, lastSyncedAt, lastErrorBanner, clearErrorBanner, syncNow } =
    useStoreSelector(
      (s) => ({
        adapterMode: s.adapterMode,
        setAdapterMode: s.setAdapterMode,
        lastSyncedAt: s.lastSyncedAt,
        lastErrorBanner: s.lastErrorBanner,
        clearErrorBanner: s.clearErrorBanner,
        syncNow: s.syncNow,
      }),
      shallowEqual
    );
  const restore = () => setAdapterMode('content');
  const retryBanner = () => {
    if (adapterMode === 'stale') setAdapterMode('content');
    clearErrorBanner();
    void syncNow();
  };

  if (adapterMode === 'loading') return <StateView state="loading" skeleton={skeleton} />;
  if (adapterMode === 'empty') {
    return (
      <StateView state="empty" title={emptyTitle} message={emptyMessage} actionLabel="Reload" onAction={restore} />
    );
  }
  if (adapterMode === 'error') {
    return (
      <StateView
        state="error"
        title="Your hub didn’t answer"
        message="Check the server connection, then try again."
        actionLabel="Try again"
        onAction={restore}
      />
    );
  }
  return (
    <>
      {lastErrorBanner ? (
        <View
          accessibilityLiveRegion="polite"
          style={[
            styles.noticeStrip,
            {
              backgroundColor: colors.canvasSunken,
              borderColor: colors.borderSubtle,
              borderTopColor: colors.specularTop,
            },
          ]}
        >
          <AlertCircle size={16} strokeWidth={1.75} color={colors.inkTertiary} />
          <ThemedText variant="caption" tone="secondary" numberOfLines={2} style={styles.flex}>
            {lastErrorBanner}
          </ThemedText>
          <View style={styles.noticeActions}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Retry sync"
              hitSlop={spacing.s1}
              onPress={retryBanner}
              style={({ pressed }) => [
                styles.noticeBtn,
                { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
              ]}
            >
              <ThemedText variant="caption" strong color={colors.accentInk}>
                Retry
              </ThemedText>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Dismiss notice"
              hitSlop={spacing.s1}
              onPress={clearErrorBanner}
              style={({ pressed }) => [
                styles.noticeBtn,
                pressed && { backgroundColor: colors.surfaceRowPressed },
              ]}
            >
              <ThemedText variant="caption" tone="tertiary">
                Dismiss
              </ThemedText>
            </Pressable>
          </View>
        </View>
      ) : null}
      {adapterMode === 'stale' ? (
        <StateView
          state="stale"
          title={`Last seen ${formatClockTime(lastSyncedAt)}`}
          message="Showing saved data. It may be out of date."
          actionLabel="Refresh"
          onAction={restore}
        />
      ) : null}
      {children}
    </>
  );
}

export function ChipRow<T extends string>({
  options,
  selected,
  onPress,
}: {
  options: ReadonlyArray<{ value: T; label: string }>;
  selected: ReadonlyArray<T>;
  onPress: (value: T) => void;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.wrap}>
      {options.map(({ value, label }) => {
        const on = selected.includes(value);
        return (
          <Pressable
            key={value}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            onPress={() => {
              hapticSelection();
              onPress(value);
            }}
            style={({ pressed }) => [
              styles.chip,
              {
                borderColor: on ? colors.accent : colors.borderStrong,
                backgroundColor: on ? colors.accentSoft : pressed ? colors.surfaceRowPressed : 'transparent',
              },
            ]}
          >
            <ThemedText variant="caption" tone={on ? 'primary' : 'secondary'} tnum>
              {label}
            </ThemedText>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Panel({ children, style }: { children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  return (
    <View
      style={[
        styles.panel,
        {
          backgroundColor: colors.surfacePanel,
          borderColor: colors.borderSubtle,
          borderTopColor: colors.specularTop,
        },
        style,
      ]}
    >
      {children}
    </View>
  );
}

/** Horizontal gutter and reading width for FlashList rows and headers. */
export function useGutter(): ViewStyle {
  const insets = useSafeAreaInsets();
  return {
    width: '100%',
    maxWidth: layout.readingMaxWidth,
    alignSelf: 'center',
    paddingStart: insets.left + spacing.s2,
    paddingEnd: insets.right + spacing.s2,
  };
}

/** Server-first actions: show progress, commit only after the (mock) server answers. */
export function useServerFirst() {
  const [busy, setBusy] = useState<string | null>(null);
  const run = (key: string, commit: () => void) => {
    setBusy(key);
    setTimeout(() => {
      commit();
      setBusy(null);
    }, MOCK_SERVER_MS);
  };
  return { busy, run };
}

export function useReviewActions() {
  const { markReviewJob, showUndoToast, openReceipt } = useStoreSelector(
    (s) => ({
      markReviewJob: s.markReviewJob,
      showUndoToast: s.showUndoToast,
      openReceipt: s.openReceipt,
    }),
    shallowEqual
  );
  const live = useIsLive();
  const { busy, run } = useServerFirst();
  const [notice, setNotice] = useState<string | null>(null);

  const mark = (job: Job, action: 'mark_applied' | 'not_applied') =>
    run(`${action}:${job.id}`, () =>
      afterSave(markReviewJob(job.id, action), (saved) => {
        if (!saved) {
          setNotice('The server did not change this job.');
          return;
        }
        showUndoToast({
          message: action === 'mark_applied' ? `Marked ${job.company} as applied.` : `Marked ${job.company} as not sent.`,
          onUndo: () => void markReviewJob(job.id, 'undo'),
        });
      })
    );

  const retry = (job: Job) => {
    if (!live) {
      setNotice(`Practice retry requested for ${job.company}. Nothing is submitted.`);
      return;
    }
    const maybeSent = job.stopped?.sent === 'maybe';
    openReceipt({
      id: `retry:${job.id}`,
      title: `Retry ${job.company} application`,
      subtitle: 'This submits on the employer site and cannot be withdrawn here.',
      slideLabel: 'Slide to retry',
      fallbackButtonLabel: 'Retry this application',
      verifiedTitle: 'Application confirmed',
      tone: maybeSent ? 'danger' : 'accent',
      details: [
        { label: 'Role', value: job.title },
        { label: 'Company', value: job.company },
        { label: 'Platform', value: platformLabel(job.platform) },
        { label: 'Mode', value: 'Live send', tone: 'danger' },
      ],
      warningNote: maybeSent
        ? 'The first attempt may already have gone through. Retrying can create a duplicate.'
        : undefined,
      onConfirm: async () => ({
        status: 'queued',
        title: 'Queued — waiting for proof',
        message: 'It counts only after the server confirms the submission.',
        ctaLabel: 'Done',
      }),
    });
  };

  return { busy, notice, mark, retry };
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  noticeStrip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  noticeActions: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  noticeBtn: {
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  chip: {
    minHeight: layout.minTouchTarget,
    minWidth: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.full,
    borderWidth: 1,
  },
  panel: {
    padding: spacing.s2,
    gap: spacing.s1,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
