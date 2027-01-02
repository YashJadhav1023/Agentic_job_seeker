import { X } from 'lucide-react-native';
import React, { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  FadeIn,
  FadeOut,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';

import { useAppStore } from '@/state';
import { BORDER_CURVE, durations, easings, layout, radius, shadows, spacing, useTheme } from '@/theme';
import type { UndoToastItem } from '@/types';

import { useBottomClearance } from './ScreenScroll';
import { ThemedText } from './ThemedText';

export function UndoToastHost() {
  const { undoToast } = useAppStore();
  const bottom = useBottomClearance();

  return (
    <View pointerEvents="box-none" style={[styles.anchor, { bottom }]} accessibilityLiveRegion="polite">
      {undoToast ? <Toast key={undoToast.id} toast={undoToast} /> : null}
    </View>
  );
}

function Toast({ toast }: { toast: UndoToastItem }) {
  const { colors } = useTheme();
  const { triggerUndo, dismissUndoToast } = useAppStore();
  const reduceMotion = useReducedMotion();
  const remaining = useSharedValue(1);
  const timed = !toast.stays && !reduceMotion;

  useEffect(() => {
    if (timed) remaining.set(withTiming(0, { duration: toast.durationMs, easing: easings.linear }));
  }, [timed, toast.durationMs, remaining]);

  const hairline = useAnimatedStyle(() => ({ transform: [{ scaleX: remaining.get() }] }));

  return (
    <Animated.View
      entering={FadeIn.duration(durations.state)}
      exiting={FadeOut.duration(durations.exitFast)}
      style={[styles.toast, { backgroundColor: colors.toastBg }]}
    >
      <View style={styles.row}>
        <ThemedText color={colors.toastInk} style={styles.message}>
          {toast.message}
        </ThemedText>
        <Pressable accessibilityRole="button" accessibilityLabel={`${toast.actionLabel}: ${toast.message}`} onPress={triggerUndo} style={styles.action}>
          <ThemedText strong color={colors.toastAction}>
            {toast.actionLabel}
          </ThemedText>
        </Pressable>
        {toast.stays ? (
          <Pressable accessibilityRole="button" accessibilityLabel="Dismiss" onPress={dismissUndoToast} style={styles.action}>
            <X size={layout.iconSm} strokeWidth={1.75} color={colors.toastInk} />
          </Pressable>
        ) : null}
      </View>
      {timed ? <Animated.View style={[styles.hairline, { backgroundColor: colors.toastAction }, hairline]} /> : null}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  anchor: { position: 'absolute', left: spacing.s2, right: spacing.s2, alignItems: 'center' },
  toast: {
    width: '100%',
    maxWidth: layout.dockMaxWidth,
    borderRadius: radius.dock,
    borderCurve: BORDER_CURVE,
    overflow: 'hidden',
    boxShadow: shadows.toast,
  },
  row: { flexDirection: 'row', alignItems: 'center', paddingStart: spacing.s2, paddingEnd: spacing.s1 },
  message: { flex: 1, paddingVertical: spacing.s1 },
  action: {
    minWidth: layout.minTouchTarget,
    minHeight: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: spacing.s1,
  },
  hairline: { height: spacing.micro / 2, transformOrigin: 'left' },
});
