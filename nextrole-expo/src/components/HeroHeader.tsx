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
          borderBottomColor: colors.glassBorder,
          paddingTop: insets.top + (pillClearance > 0 ? spacing.s1 + pillClearance : spacing.s1),
          paddingStart: insets.left + spacing.s2,
          paddingEnd: insets.right + spacing.s2,
        },
      ]}
    >
      <View
        pointerEvents="none"
        style={[
          styles.ambientBand,
          { top: insets.top, backgroundColor: colors.ambientTop },
        ]}
      />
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
    overflow: 'hidden',
    paddingBottom: spacing.s2,
    gap: spacing.s1,
    borderBottomLeftRadius: radius.lg,
    borderBottomRightRadius: radius.lg,
    borderBottomWidth: 1,
    borderCurve: BORDER_CURVE,
  },
  ambientBand: {
    position: 'absolute',
    left: 0,
    right: 0,
    height: spacing.s5,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  titles: { flex: 1, gap: 0 },
});
