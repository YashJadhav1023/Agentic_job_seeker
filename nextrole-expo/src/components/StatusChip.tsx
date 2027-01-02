import { AlertTriangle, Check, Clock, Info, XCircle, type LucideIcon } from 'lucide-react-native';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';

import { ThemedText } from './ThemedText';

export type StatusTone = 'verified' | 'attention' | 'danger' | 'accent' | 'neutral';

export interface StatusChipProps {
  /** Plain word. Colour is never the only signal (WCAG 1.4.1). */
  label: string;
  tone?: StatusTone;
  icon?: LucideIcon;
  tnum?: boolean;
}

const toneIcon: Record<StatusTone, LucideIcon> = {
  verified: Check,
  attention: AlertTriangle,
  danger: XCircle,
  accent: Clock,
  neutral: Info,
};

export function StatusChip({ label, tone = 'neutral', icon, tnum }: StatusChipProps) {
  const { colors } = useTheme();
  const Icon = icon ?? toneIcon[tone];
  const palette = {
    verified: { bg: colors.verifiedSoft, ink: colors.verifiedInk },
    attention: { bg: colors.attentionSoft, ink: colors.attentionInk },
    danger: { bg: colors.dangerSoft, ink: colors.dangerInk },
    accent: { bg: colors.accentSoft, ink: colors.accentInk },
    neutral: { bg: colors.practiceBg, ink: colors.practiceInk },
  }[tone];

  return (
    <View accessible accessibilityLabel={label} style={[styles.chip, { backgroundColor: palette.bg }]}>
      <Icon size={layout.iconSm} strokeWidth={1.75} color={palette.ink} />
      <ThemedText variant="caption" color={palette.ink} tnum={tnum} style={styles.label}>
        {label}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingVertical: spacing.micro,
    paddingHorizontal: spacing.s1,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  label: { includeFontPadding: false, flexShrink: 1 },
});
