import { router } from 'expo-router';
import { Activity, Clock, ShieldAlert, X } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  FadeIn,
  LinearTransition,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { canApply } from '@/api/mappers';
import { useAppStore } from '@/state';
import { durations, easings, layout, radius, spacing, springV3, useTheme } from '@/theme';
import type { DockMode, IrreversibleActionSpec, ReceiptResultPayload } from '@/types';

import { ActionButton } from './ActionButton';
import { setDockHeight, useKeyboardOpen } from './dockMetrics';
import { GlassSurface } from './GlassSurface';
import { asHref, runDetailHref } from './routes';
import { ThemedText } from './ThemedText';

export interface FloatingContextDockProps {
  compact?: boolean;
  hidden?: boolean;
}

export function FloatingContextDock({ compact = false, hidden = false }: FloatingContextDockProps = {}) {
  const insets = useSafeAreaInsets();
  const reduceMotion = useReducedMotion();
  const { activeDockMode } = useAppStore();
  const keyboardOpen = useKeyboardOpen();
  const visible = !hidden && activeDockMode !== 'idle' && !keyboardOpen;

  // Keep the last content mounted while the dock fades out.
  const [lastMode, setLastMode] = useState<DockMode>(activeDockMode);
  useEffect(() => {
    if (activeDockMode !== 'idle') setLastMode(activeDockMode);
  }, [activeDockMode]);
  const mode = visible ? activeDockMode : lastMode;

  const opacity = useSharedValue(visible ? 1 : 0);
  const translateY = useSharedValue(visible ? 0 : spacing.s2);
  useEffect(() => {
    opacity.set(withTiming(visible ? 1 : 0, { duration: durations.exitFast, easing: easings.uiOut }));
    const y = visible || reduceMotion ? 0 : spacing.s2;
    translateY.set(reduceMotion ? y : withSpring(y, springV3.dockMorph));
  }, [visible, reduceMotion, opacity, translateY]);
  const animated = useAnimatedStyle(() => ({
    opacity: opacity.get(),
    transform: [{ translateY: translateY.get() }],
  }));

  const morph = reduceMotion
    ? undefined
    : LinearTransition.springify()
        .mass(springV3.dockMorph.mass)
        .stiffness(springV3.dockMorph.stiffness)
        .damping(springV3.dockMorph.damping);

  return (
    <View
      pointerEvents="box-none"
      style={[styles.anchor, { bottom: layout.tabBarHeight + insets.bottom + layout.dockOffsetAboveTabs }]}
    >
      <Animated.View
        layout={morph}
        pointerEvents={visible ? 'auto' : 'none'}
        accessibilityElementsHidden={!visible}
        importantForAccessibility={visible ? 'auto' : 'no-hide-descendants'}
        style={[styles.shell, animated]}
        onLayout={(e) => setDockHeight(e.nativeEvent.layout.height)}
      >
        <GlassSurface corner={radius.dock} contentStyle={[styles.body, compact && styles.bodyCompact]}>
          <Animated.View key={mode} entering={FadeIn.duration(durations.exitFast)} style={styles.row}>
            {mode === 'multi-select-jobs' ? <SelectionContent /> : null}
            {mode === 'pending-attention' ? <AttentionContent /> : null}
            {mode === 'active-run' ? <RunContent /> : null}
          </Animated.View>
        </GlassSurface>
      </Animated.View>
    </View>
  );
}

function SelectionContent() {
  const { selectedJobIds, clearSelectedJobs, automationStatus, todaySummary, queueSnapshot, openReceipt, getJobById } =
    useAppStore();
  // A job can stop being applicable after it was selected.
  const ids = selectedJobIds.filter((id) => {
    const job = getJobById(id);
    return job !== undefined && canApply(job);
  });
  const count = ids.length;
  const live = !automationStatus.dry_run && automationStatus.real_actions_allowed;
  const noun = count === 1 ? 'job' : 'jobs';

  const apply = () => {
    const limit = todaySummary.applications_limit;
    const spec: IrreversibleActionSpec = {
      id: `apply_to_jobs:${ids.join(',')}`,
      title: `Apply to ${count} ${noun}`,
      subtitle: live
        ? 'Applications are submitted on employer sites and cannot be withdrawn here.'
        : 'Practice run. Nothing is submitted to employers.',
      slideLabel: `Slide to apply to ${count}`,
      fallbackButtonLabel: `Apply to ${count} ${noun}`,
      verifiedTitle: 'Applications confirmed',
      tone: 'accent',
      details: [
        { label: 'Jobs', value: String(count), tnum: true },
        { label: 'Mode', value: live ? 'Live send' : 'Practice', tone: live ? 'danger' : 'default' },
        {
          label: 'Daily cap left',
          value: limit === null ? 'No cap' : String(Math.max(0, limit - todaySummary.applications_today)),
          tnum: true,
        },
      ],
      warningNote: 'A job counts as applied only after the server confirms the submission.',
      simulateOutcome: 'queued',
      launchRunId: queueSnapshot.running[0]?.run_id,
      onConfirm: async (): Promise<ReceiptResultPayload> => {
        try {
          clearSelectedJobs();
          return {
            status: 'queued',
            title: 'Queued — waiting for proof',
            message: 'Launched on the hub. Submission counts only after server confirmation.',
            runId: queueSnapshot.running[0]?.run_id,
            ctaLabel: 'Track progress',
          };
        } catch {
          return {
            status: 'failed',
            title: 'Action not completed',
            message: 'The applications were not launched.',
            ctaLabel: 'Close',
          };
        }
      },
    };
    openReceipt(spec);
  };

  return (
    <>
      <ActionButton label="Clear" variant="quiet" corner={radius.dockInner} onPress={clearSelectedJobs} />
      <View style={styles.info}>
        <ThemedText strong tnum numberOfLines={1}>{`${count} selected`}</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          {live ? 'Live' : 'Practice'}
        </ThemedText>
      </View>
      <ActionButton label={`Apply (${count})`} corner={radius.dockInner} disabled={count === 0} onPress={apply} />
    </>
  );
}

function AttentionContent() {
  const { colors } = useTheme();
  const { attentionItems, dismissPendingAttentionDock } = useAppStore();
  const open = attentionItems.filter((item) => item.status === 'open');
  const label = open.length === 1 ? '1 wait needs you' : `${open.length} waits need you`;

  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Hide until next session"
        onPress={dismissPendingAttentionDock}
        style={styles.iconButton}
      >
        <X size={layout.iconMd} strokeWidth={1.75} color={colors.inkSecondary} />
      </Pressable>
      <View style={[styles.info, styles.inline]}>
        <ShieldAlert size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
        <ThemedText strong tnum style={styles.flex}>
          {label}
        </ThemedText>
      </View>
      <ActionButton
        label="Review"
        corner={radius.dockInner}
        onPress={() => router.push(asHref(open[0] ? `/attention/${open[0].id}` : '/attention'))}
      />
    </>
  );
}

function RunContent() {
  const { colors } = useTheme();
  const { liveRun, cancelRun, openReceipt } = useAppStore();
  if (!liveRun) return null;
  const { runId, title, done, total, isLive, lastSeenAt, canStop } = liveRun;
  const Icon = isLive ? Activity : Clock;

  const stop = () =>
    openReceipt({
      id: `cancel_run:${runId}`,
      title: `Stop ${title}`,
      subtitle: 'Remaining items will not run. Anything already sent stays sent.',
      slideLabel: 'Slide to stop run',
      fallbackButtonLabel: 'Stop this run',
      verifiedTitle: 'Run stopped',
      tone: 'danger',
      details: [
        { label: 'Run ID', value: runId, mono: true, selectable: true },
        { label: 'Progress', value: `${done}/${total}`, tnum: true },
      ],
      onConfirm: async () => {
        cancelRun(runId);
        return { status: 'verified', title: 'Run stopped', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });

  return (
    <>
      {canStop ? <ActionButton label="Stop" variant="quiet" corner={radius.dockInner} onPress={stop} /> : null}
      <View style={[styles.info, styles.inline]}>
        <Icon size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
        <View style={styles.flex}>
          <ThemedText strong tnum numberOfLines={1}>{total > 0 ? `${done}/${total}` : 'Running'}</ThemedText>
          <ThemedText variant="caption" tone="secondary" tnum numberOfLines={1}>
            {isLive ? title : `Last seen ${lastSeenAt}`}
          </ThemedText>
        </View>
      </View>
      <ActionButton label="Open" corner={radius.dockInner} onPress={() => router.push(runDetailHref(runId))} />
    </>
  );
}

const styles = StyleSheet.create({
  anchor: { position: 'absolute', left: spacing.s2, right: spacing.s2, alignItems: 'center' },
  shell: { width: '100%', maxWidth: layout.dockMaxWidth, borderRadius: radius.dock },
  body: { minHeight: layout.dockHeight, padding: spacing.s1, justifyContent: 'center' },
  bodyCompact: { minHeight: layout.pillVisualHeight, padding: spacing.micro },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  info: { flex: 1, minWidth: 0, paddingHorizontal: spacing.s1 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  flex: { flex: 1 },
  iconButton: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
