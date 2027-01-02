import { ArrowLeft } from 'lucide-react-native';
import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';

import { useLivePillClearance } from './LiveActivityPill';
import { ModeIndicator } from './ModeIndicator';
import { ThemedText } from './ThemedText';

export interface HeroHeaderProps {
  title: string;
  subtitle?: string;
  onBack?: () => void;
  trailing?: React.ReactNode;
  children?: React.ReactNode;
}

export function HeroHeader({ title, subtitle, onBack, trailing, children }: HeroHeaderProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const pillClearance = useLivePillClearance();

  return (
    <View
      style={[
        styles.band,
        {
          backgroundColor: colors.surfacePanel,
          borderBottomColor: colors.borderSubtle,
          paddingTop: insets.top + spacing.s2 + pillClearance,
          paddingStart: insets.left + spacing.s2,
          paddingEnd: insets.right + spacing.s2,
        },
      ]}
    >
      <View style={styles.row}>
        {onBack ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Go back"
            hitSlop={spacing.s1 + spacing.micro}
            onPress={onBack}
          >
            <ArrowLeft size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
          </Pressable>
        ) : null}
        <View style={styles.titles}>
          <ThemedText variant="title" accessibilityRole="header">
            {title}
          </ThemedText>
          {subtitle ? (
            <ThemedText variant="caption" tone="secondary">
              {subtitle}
            </ThemedText>
          ) : null}
        </View>
        {trailing}
      </View>
      <ModeIndicator />
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  band: {
    paddingBottom: spacing.s3,
    gap: spacing.s2,
    borderBottomLeftRadius: radius.sheet,
    borderBottomRightRadius: radius.sheet,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s3 },
  titles: { flex: 1, gap: spacing.micro },
});
