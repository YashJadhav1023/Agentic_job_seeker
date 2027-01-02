import { AlertTriangle, ArrowRight, Check, Clock, XCircle, type LucideIcon } from 'lucide-react-native';
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, useWindowDimensions, View } from 'react-native';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import Animated, {
  FadeIn,
  LinearTransition,
  runOnJS,
  useAnimatedReaction,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withSpring,
} from 'react-native-reanimated';

import { BORDER_CURVE, durations, layout, radius, rubberband, spacing, springV3, useTheme } from '@/theme';
import type { ReceiptStatus, ReceiptTone } from '@/types';
import { hapticError, hapticImpactMedium, hapticSelection, hapticSuccess } from '@/utils';

import { ActionButton } from './ActionButton';
import { shouldCommit } from './slideCommit';
import { ThemedText } from './ThemedText';

export type SlideState = ReceiptStatus | 'dragging';

export interface SlideToConfirmProps {
  status: ReceiptStatus;
  label: string;
  fallbackLabel: string;
  verifiedTitle: string;
  tone?: ReceiptTone;
  onConfirm: () => void;
}

const TRACK = spacing.s7;
const PAD = spacing.micro;
const THUMB = spacing.s6;
const COMMIT = 0.85;
const THRESHOLDS = [0.25, 0.5, 0.75, COMMIT];

export function SlideToConfirm({ status, label, fallbackLabel, verifiedTitle, tone = 'accent', onConfirm }: SlideToConfirmProps) {
  const { colors } = useTheme();
  const reduceMotion = useReducedMotion();
  const { fontScale } = useWindowDimensions();
  const collapsed = reduceMotion || fontScale >= 1.3;
  const [dragging, setDragging] = useState(false);
  const state: SlideState = status === 'idle' && dragging ? 'dragging' : status;

  const x = useSharedValue(0);
  const max = useSharedValue(0);
  const active = useSharedValue(false);

  useEffect(() => {
    if (status === 'idle') x.set(0);
    else setDragging(false);
    if (status === 'verified') hapticSuccess();
    if (status === 'failed') hapticError();
  }, [status, x]);

  const commit = useCallback(() => {
    hapticImpactMedium();
    onConfirm();
  }, [onConfirm]);

  // One selection tick per threshold crossed while the finger is down.
  useAnimatedReaction(
    () => {
      if (!active.get() || max.get() <= 0) return 0;
      const progress = x.get() / max.get();
      return THRESHOLDS.filter((t) => progress >= t).length;
    },
    (step, previous) => {
      if (previous !== null && step > previous) runOnJS(hapticSelection)();
    }
  );

  const pan = Gesture.Pan()
    .activeOffsetX([-spacing.s1, spacing.s1])
    .failOffsetY([-spacing.s2, spacing.s2])
    .onStart(() => {
      active.set(true);
      runOnJS(setDragging)(true);
    })
    .onUpdate((e) => {
      const next = e.translationX;
      x.set(next < 0 ? rubberband(next, THUMB) : Math.min(next, max.get()));
    })
    // onEnd also runs for a cancelled gesture that had started, so `success` decides.
    .onEnd((_e, success) => {
      if (shouldCommit(success, x.get(), max.get(), COMMIT)) {
        x.set(withSpring(max.get(), springV3.slideThumb));
        runOnJS(commit)();
      } else {
        x.set(withSpring(0, springV3.slideThumb));
      }
    })
    .onFinalize((_e, success) => {
      if (!success) x.set(withSpring(0, springV3.slideThumb));
      active.set(false);
      runOnJS(setDragging)(false);
    });

  const thumbStyle = useAnimatedStyle(() => ({ transform: [{ translateX: x.get() }] }));
  const fillStyle = useAnimatedStyle(() => ({ width: Math.max(0, x.get()) + THUMB }));
  const labelStyle = useAnimatedStyle(() => ({
    opacity: max.get() > 0 ? Math.max(0, 1 - (x.get() / max.get()) * 1.6) : 1,
  }));

  const thumb = {
    accent: { bg: colors.accent, ink: colors.onAccent },
    danger: { bg: colors.danger, ink: colors.onDanger },
    attention: { bg: colors.attention, ink: colors.onAttention },
  }[tone];

  if (state === 'idle' || state === 'dragging') {
    const fallback = (
      <ActionButton
        label={fallbackLabel}
        corner={radius.full}
        variant={collapsed ? (tone === 'danger' ? 'danger' : 'primary') : 'secondary'}
        onPress={commit}
      />
    );
    if (collapsed) return fallback;
    return (
      <View style={styles.stack}>
        <View
          // Screen readers use the single-tap button below.
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          onLayout={(e) => max.set(e.nativeEvent.layout.width - THUMB - PAD * 2 - StyleSheet.hairlineWidth * 2)}
          style={[styles.track, { borderColor: colors.borderStrong }]}
        >
          <Animated.View style={[styles.fill, { backgroundColor: colors.accentSoft }, fillStyle]} />
          <Animated.View style={[styles.labelWrap, labelStyle]}>
            <ThemedText strong numberOfLines={1}>
              {label}
            </ThemedText>
          </Animated.View>
          <GestureDetector gesture={pan}>
            <Animated.View style={[styles.thumb, { backgroundColor: thumb.bg }, thumbStyle]}>
              <ArrowRight size={layout.iconMd} strokeWidth={1.75} color={thumb.ink} />
            </Animated.View>
          </GestureDetector>
        </View>
        {fallback}
      </View>
    );
  }

  const capsule: { bg: string; ink: string; text: string; icon: LucideIcon | null } = {
    sending: { bg: thumb.bg, ink: thumb.ink, text: 'Sending to server…', icon: null },
    verified: { bg: colors.verified, ink: colors.onVerified, text: verifiedTitle, icon: Check },
    queued: { bg: colors.accentSoft, ink: colors.inkPrimary, text: 'Queued — waiting for proof', icon: Clock },
    uncertain: { bg: colors.attention, ink: colors.onAttention, text: 'Status unknown — check first', icon: AlertTriangle },
    failed: { bg: colors.danger, ink: colors.onDanger, text: 'Not completed', icon: XCircle },
  }[state];
  const Icon = capsule.icon;

  return (
    <Animated.View
      layout={LinearTransition.springify().mass(springV3.settle.mass).stiffness(springV3.settle.stiffness).damping(springV3.settle.damping)}
      accessibilityRole={state === 'sending' ? 'progressbar' : 'text'}
      accessibilityLabel={capsule.text}
      accessibilityLiveRegion="polite"
      accessibilityState={{ busy: state === 'sending', disabled: state === 'sending' }}
      style={[styles.capsule, { backgroundColor: capsule.bg }]}
    >
      <Animated.View key={state} entering={FadeIn.duration(durations.iconMorph)} style={styles.capsuleRow}>
        {Icon ? (
          <Icon size={layout.iconSm} strokeWidth={1.75} color={capsule.ink} />
        ) : (
          <ActivityIndicator size={layout.iconSm} color={capsule.ink} />
        )}
        <ThemedText strong color={capsule.ink} style={styles.capsuleText}>
          {capsule.text}
        </ThemedText>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  stack: { gap: spacing.s2 },
  track: {
    height: TRACK,
    padding: PAD,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
    justifyContent: 'center',
    overflow: 'hidden',
  },
  fill: { position: 'absolute', top: PAD, bottom: PAD, start: PAD, borderRadius: radius.full },
  labelWrap: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center', paddingHorizontal: THUMB },
  thumb: { width: THUMB, height: THUMB, borderRadius: radius.full, alignItems: 'center', justifyContent: 'center' },
  capsule: {
    alignSelf: 'center',
    minHeight: TRACK,
    paddingHorizontal: spacing.s3,
    paddingVertical: spacing.s1,
    borderRadius: radius.full,
    borderCurve: BORDER_CURVE,
    justifyContent: 'center',
  },
  capsuleRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  capsuleText: { flexShrink: 1 },
});
