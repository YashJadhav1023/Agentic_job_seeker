import React, { useEffect, useState } from 'react';
import { StyleSheet, View, type DimensionValue, type StyleProp, type ViewStyle } from 'react-native';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { BORDER_CURVE, durations, easings, radius, spacing, useTheme } from '@/theme';

export type SkeletonPreset = 'row' | 'hero' | 'card' | 'list';

export interface ShimmerSkeletonProps {
  preset?: SkeletonPreset;
  /** Custom block (ignored when `preset` is set). */
  width?: DimensionValue;
  height?: number;
  corner?: number;
  /** Rows in the `list` preset. */
  count?: number;
  style?: StyleProp<ViewStyle>;
}

function Block({ width = '100%', height = spacing.s3, corner = radius.sm, style }: ShimmerSkeletonProps) {
  const { colors } = useTheme();
  const reduceMotion = useReducedMotion();
  const [measured, setMeasured] = useState(0);
  const progress = useSharedValue(0);

  useEffect(() => {
    if (reduceMotion) return;
    progress.set(withRepeat(withTiming(1, { duration: durations.shimmer, easing: easings.linear }), -1, false));
    return () => cancelAnimation(progress);
  }, [reduceMotion, progress]);

  const sweep = useAnimatedStyle(() => ({
    transform: [{ translateX: -measured * 0.4 + progress.get() * measured * 1.4 }],
  }));

  return (
    <View
      onLayout={(e) => setMeasured(e.nativeEvent.layout.width)}
      style={[styles.block, { width, height, borderRadius: corner, backgroundColor: colors.skeletonBase }, style]}
    >
      {!reduceMotion && measured > 0 ? (
        <Animated.View style={[styles.sweep, { backgroundColor: colors.skeletonHighlight }, sweep]} />
      ) : null}
    </View>
  );
}

function Row() {
  return (
    <View style={styles.row}>
      <Block width={spacing.s5} height={spacing.s5} />
      <View style={styles.lines}>
        <Block width="70%" />
        <Block width="45%" height={spacing.s2} />
      </View>
    </View>
  );
}

export function ShimmerSkeleton({ preset, count = 4, style, ...block }: ShimmerSkeletonProps) {
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading…" style={[styles.group, style]}>
      {preset === undefined ? <Block {...block} /> : null}
      {preset === 'row' ? <Row /> : null}
      {preset === 'list' ? Array.from({ length: count }, (_, i) => <Row key={i} />) : null}
      {preset === 'hero' ? (
        <>
          <Block width="50%" height={spacing.s4} />
          <Block width="80%" height={spacing.s2} />
          <Block height={spacing.s8} corner={radius.lg} />
        </>
      ) : null}
      {preset === 'card' ? <Block height={spacing.s8 * 2} corner={radius.lg} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  group: { gap: spacing.s1 },
  block: { overflow: 'hidden', borderCurve: BORDER_CURVE },
  sweep: { position: 'absolute', top: 0, bottom: 0, width: '40%' },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2, minHeight: spacing.s7, padding: spacing.s1 },
  lines: { flex: 1, gap: spacing.s1 },
});
