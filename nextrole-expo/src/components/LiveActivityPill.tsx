import { router, useSegments } from 'expo-router';
import { Activity, Clock, ShieldAlert } from 'lucide-react-native';
import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import Animated, {
  FadeIn,
  FadeOut,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { shallowEqual, useAppStore, useStoreSelector } from '@/state';
import { durations, layout, projectVelocity, radius, spacing, springV3, useTheme } from '@/theme';
import type { LiveRunState } from '@/types';
import { hapticImpactLight } from '@/utils';

import { GlassSurface } from './GlassSurface';
import { asHref, runDetailHref } from './routes';
import { ThemedText } from './ThemedText';

const STALE_KEEP_MS = 10 * 60_000;

export interface LiveActivityPillProps {
  compact?: boolean;
  hidden?: boolean;
}

/** The run the pill should show: not dismissed, not on auth screens, not stale for 10 minutes. */
function useVisibleLiveRun(): LiveRunState | null {
  const { liveRun, isPillHiddenForRun } = useStoreSelector(
    (s) => ({ liveRun: s.liveRun, isPillHiddenForRun: s.isPillHiddenForRun }),
    shallowEqual
  );
  const segments = useSegments() as string[];
  const [expiredRunId, setExpiredRunId] = useState<string | null>(null);
  const runId = liveRun?.runId;
  const isLive = liveRun?.isLive;

  useEffect(() => {
    setExpiredRunId(null);
    if (!runId || isLive) return;
    const timer = setTimeout(() => setExpiredRunId(runId), STALE_KEEP_MS);
    return () => clearTimeout(timer);
  }, [runId, isLive]);

  if (!liveRun || segments[0] === '(auth)') return null;
  if (isPillHiddenForRun(liveRun.runId) || expiredRunId === liveRun.runId) return null;
  return liveRun;
}

/** True when the top LiveActivityPill is currently visible for an active run. */
export function useLivePillVisible(): boolean {
  return useVisibleLiveRun() !== null;
}

/** Top padding headers must reserve so the pill never covers them. */
export function useLivePillClearance(): number {
  return useVisibleLiveRun() ? layout.pillVisualHeight : 0;
}

export function LiveActivityPill({ compact = false, hidden = false }: LiveActivityPillProps = {}) {
  const run = useVisibleLiveRun();
  const insets = useSafeAreaInsets();

  if (hidden || !run) return null;
  return (
    <View pointerEvents="box-none" style={[styles.anchor, { top: insets.top + spacing.s1 }]}>
      <Pill key={run.runId} run={run} compact={compact} />
    </View>
  );
}

function Pill({ run, compact }: { run: LiveRunState; compact: boolean }) {
  const { colors } = useTheme();
  const { dismissRunPill } = useAppStore();
  const { width } = useWindowDimensions();
  const translateX = useSharedValue(0);
  const start = useSharedValue(0);

  const dismiss = useCallback(() => {
    hapticImpactLight();
    dismissRunPill(run.runId);
  }, [dismissRunPill, run.runId]);

  const pan = Gesture.Pan()
    .activeOffsetX([-spacing.s2, spacing.s2])
    .failOffsetY([-spacing.s2, spacing.s2])
    .onStart(() => {
      start.set(translateX.get());
    })
    .onUpdate((e) => {
      translateX.set(start.get() + e.translationX);
    })
    .onEnd((e) => {
      const projected = translateX.get() + projectVelocity(e.velocityX);
      if (Math.abs(projected) > width / 3) {
        translateX.set(
          withSpring(
            Math.sign(projected) * width,
            { ...springV3.pillDismiss, velocity: e.velocityX },
            (finished) => {
              if (finished) runOnJS(dismiss)();
            }
          )
        );
      } else {
        translateX.set(withSpring(0, { ...springV3.snapBack, velocity: e.velocityX }));
      }
    });

  const animated = useAnimatedStyle(() => ({ transform: [{ translateX: translateX.get() }] }));

  const Icon = run.waitingOnOwner ? ShieldAlert : run.isLive ? Activity : Clock;
  const ink = run.isLive ? colors.inkPrimary : colors.inkSecondary;
  const progress = run.total > 0 ? `${run.done}/${run.total}` : '';
  const freshness = run.isLive ? null : `Last seen ${run.lastSeenAt}`;

  return (
    <GestureDetector gesture={pan}>
      <Animated.View
        entering={FadeIn.duration(durations.state)}
        exiting={FadeOut.duration(durations.exitFast)}
        style={styles.wrap}
      >
        <Animated.View style={[styles.pillFrame, animated]}>
          <Pressable
            hitSlop={{ top: spacing.s1, bottom: spacing.s1 }}
            accessibilityRole="button"
            accessibilityLabel={`${run.title}, ${progress}${freshness ? `, ${freshness}` : ''}. ${
              run.waitingOnOwner ? 'Open waits that need you' : 'Open run'
            }`}
            accessibilityActions={[{ name: 'dismiss', label: 'Hide status pill' }]}
            onAccessibilityAction={(e) => {
              if (e.nativeEvent.actionName === 'dismiss') dismiss();
            }}
            onPress={() =>
              router.push(run.waitingOnOwner ? asHref('/attention') : runDetailHref(run.runId))
            }
          >
            <GlassSurface corner={radius.full} elevation="floating" contentStyle={[styles.row, compact && styles.rowCompact]}>
              <Icon size={16} strokeWidth={1.75} color={ink} />
              <ThemedText variant="caption" color={ink} numberOfLines={1} style={styles.title}>
                {run.title}
              </ThemedText>
              {!compact && freshness ? (
                <ThemedText variant="caption" tone="secondary" tnum numberOfLines={1}>
                  {freshness}
                </ThemedText>
              ) : null}
              {progress ? (
                <ThemedText variant="caption" color={ink} tnum numberOfLines={1}>
                  {progress}
                </ThemedText>
              ) : null}
            </GlassSurface>
          </Pressable>
        </Animated.View>
      </Animated.View>
    </GestureDetector>
  );
}

const styles = StyleSheet.create({
  anchor: { position: 'absolute', left: 0, right: 0, alignItems: 'center', zIndex: 20 },
  wrap: { maxWidth: '92%' },
  pillFrame: { borderRadius: radius.full },
  row: {
    minHeight: layout.pillCompactHeight,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingVertical: spacing.micro,
    paddingHorizontal: spacing.s2,
  },
  rowCompact: {
    paddingHorizontal: spacing.s1,
  },
  title: { flexShrink: 1, minWidth: 0 },
});
