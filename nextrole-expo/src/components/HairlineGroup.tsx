import React from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { BORDER_CURVE, radius, spacing, useTheme } from '@/theme';

import { ThemedText } from './ThemedText';

export interface HairlineGroupProps {
  title?: string;
  footer?: string;
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
}

/** 20dp panel with 8dp padding, so child rows (12dp) stay concentric. */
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
      <View style={[styles.panel, { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop }]}>
        {rows.map((row, i) => (
          <React.Fragment key={React.isValidElement(row) ? row.key : i}>
            {i > 0 ? <View style={[styles.rule, { backgroundColor: colors.borderSubtle }]} /> : null}
            {row}
          </React.Fragment>
        ))}
      </View>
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
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
    padding: spacing.s1,
    gap: spacing.micro,
  },
  rule: { height: StyleSheet.hairlineWidth, marginHorizontal: spacing.s1 },
});
