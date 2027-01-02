import React from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { radius, spacing, useTheme } from '@/theme';

import { GlassSurface } from './GlassSurface';
import { ThemedText } from './ThemedText';

export interface HairlineGroupProps {
  title?: string;
  footer?: string;
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
}

/** 20dp layered glass panel with 8dp padding, so bordered child rows (11dp) stay concentric. */
export function HairlineGroup({ title, footer, children, style }: HairlineGroupProps) {
  const { colors } = useTheme();
  const rows = React.Children.toArray(children);

  return (
    <View style={[styles.section, style]}>
      {title ? (
        <ThemedText variant="title" accessibilityRole="header">
          {title}
        </ThemedText>
      ) : null}
      <GlassSurface corner={radius.lg} elevation="base" contentStyle={styles.panel}>
        {rows.map((row, i) => (
          <React.Fragment key={React.isValidElement(row) ? row.key : i}>
            {i > 0 ? <View style={[styles.rule, { backgroundColor: colors.borderSubtle }]} /> : null}
            {row}
          </React.Fragment>
        ))}
      </GlassSurface>
      {footer ? (
        <ThemedText variant="caption" tone="tertiary">
          {footer}
        </ThemedText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s1 },
  panel: {
    padding: spacing.s1,
  },
  rule: { height: StyleSheet.hairlineWidth, marginHorizontal: spacing.s1 },
});
