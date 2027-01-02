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

const DEFAULT_SIZE = 88;

export function QuotaRing({ value, limit, label, size = DEFAULT_SIZE }: QuotaRingProps) {
  const { colors, isDark } = useTheme();
  const compact = size < 112;
  const stroke = compact ? 6 : spacing.s1;
  const r = (size - stroke) / 2;
  const circumference = 2 * Math.PI * r;
  const fraction = limit && limit > 0 ? Math.min(1, value / limit) : 0;
  const full = limit !== null && value >= limit;
  const cap = limit === null ? 'No cap' : `of ${limit}`;

  return (
    <View accessible accessibilityLabel={`${label || 'Quota'}: ${value}, ${cap}`} style={styles.wrap}>
      <View style={{ width: size, height: size }}>
        <Svg width={size} height={size}>
          <Circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            stroke={colors.glassBorder}
            strokeWidth={stroke}
            fill={isDark ? 'rgba(255, 255, 255, 0.03)' : 'rgba(255, 255, 255, 0.50)'}
          />
          {fraction > 0 ? (
            <Circle
              cx={size / 2}
              cy={size / 2}
              r={r}
              stroke={full ? colors.attention : colors.accent}
              strokeWidth={stroke}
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
          <ThemedText variant={compact ? 'title' : 'display'} tnum style={styles.value}>
            {value}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary" tnum style={styles.cap}>
            {cap}
          </ThemedText>
        </View>
      </View>
      {label ? (
        <ThemedText variant="caption" tone="secondary">
          {label}
        </ThemedText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: 'center', gap: spacing.micro },
  center: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center' },
  value: { includeFontPadding: false },
  cap: { includeFontPadding: false, marginTop: -2 },
});
