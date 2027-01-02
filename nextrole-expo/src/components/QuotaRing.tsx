import React from 'react';
import { StyleSheet, View } from 'react-native';
import Svg, { Circle } from 'react-native-svg';

import { spacing, useTheme } from '@/theme';

import { ThemedText } from './ThemedText';

export interface QuotaRingProps {
  value: number;
  /** null means no cap. */
  limit: number | null;
  label: string;
  size?: number;
}

const STROKE = spacing.s1;

export function QuotaRing({ value, limit, label, size = spacing.s8 * 2 }: QuotaRingProps) {
  const { colors } = useTheme();
  const r = (size - STROKE) / 2;
  const circumference = 2 * Math.PI * r;
  const fraction = limit && limit > 0 ? Math.min(1, value / limit) : 0;
  const full = limit !== null && value >= limit;
  const cap = limit === null ? 'No cap' : `of ${limit}`;

  return (
    <View accessible accessibilityLabel={`${label}: ${value}, ${cap}`} style={styles.wrap}>
      <View style={{ width: size, height: size }}>
        <Svg width={size} height={size}>
          <Circle cx={size / 2} cy={size / 2} r={r} stroke={colors.borderSubtle} strokeWidth={STROKE} fill="none" />
          {fraction > 0 ? (
            <Circle
              cx={size / 2}
              cy={size / 2}
              r={r}
              stroke={full ? colors.attention : colors.accent}
              strokeWidth={STROKE}
              strokeLinecap="round"
              strokeDasharray={[circumference, circumference]}
              strokeDashoffset={circumference * (1 - fraction)}
              fill="none"
              rotation={-90}
              origin={`${size / 2}, ${size / 2}`}
            />
          ) : null}
        </Svg>
        <View style={styles.center}>
          <ThemedText variant="display" tnum>
            {value}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary" tnum>
            {cap}
          </ThemedText>
        </View>
      </View>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: 'center', gap: spacing.s1 },
  center: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center' },
});
