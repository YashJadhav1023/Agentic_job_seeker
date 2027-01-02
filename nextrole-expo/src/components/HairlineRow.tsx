import { Check, ChevronRight, type LucideIcon } from 'lucide-react-native';
import React from 'react';
import { Pressable, StyleSheet, View, type PressableProps } from 'react-native';

import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';

import { ThemedText } from './ThemedText';

export interface HairlineRowProps extends Omit<PressableProps, 'style' | 'children'> {
  title: string;
  subtitle?: string;
  /** Right-aligned value. */
  value?: string;
  tnum?: boolean;
  mono?: boolean;
  icon?: LucideIcon;
  trailing?: React.ReactNode;
  selected?: boolean;
  destructive?: boolean;
}

export function HairlineRow({
  title,
  subtitle,
  value,
  tnum,
  mono,
  icon: Icon,
  trailing,
  selected,
  destructive,
  onPress,
  onLongPress,
  accessibilityLabel,
  accessibilityRole,
  accessibilityState,
  ...rest
}: HairlineRowProps) {
  const { colors } = useTheme();
  const interactive = Boolean(onPress || onLongPress);

  return (
    <Pressable
      {...rest}
      onPress={onPress}
      onLongPress={onLongPress}
      disabled={rest.disabled}
      accessible={interactive || undefined}
      accessibilityRole={accessibilityRole ?? (interactive ? 'button' : undefined)}
      accessibilityLabel={accessibilityLabel ?? [title, subtitle, value].filter(Boolean).join(', ')}
      accessibilityState={{ selected, disabled: Boolean(rest.disabled), ...accessibilityState }}
      style={({ pressed }) => [
        styles.row,
        pressed && interactive && { backgroundColor: colors.surfaceRowPressed },
        selected && { backgroundColor: colors.surfacePressed },
      ]}
    >
      {Icon ? (
        <View style={[styles.well, { backgroundColor: colors.canvasSunken }]}>
          <Icon size={layout.iconSm} strokeWidth={1.75} color={destructive ? colors.dangerInk : colors.inkSecondary} />
        </View>
      ) : null}
      <View style={styles.text}>
        <ThemedText strong tone={destructive ? 'danger' : 'primary'}>
          {title}
        </ThemedText>
        {subtitle ? (
          <ThemedText variant="caption" tone="secondary">
            {subtitle}
          </ThemedText>
        ) : null}
      </View>
      {value ? (
        <ThemedText tone="secondary" tnum={tnum} mono={mono} style={styles.value}>
          {value}
        </ThemedText>
      ) : null}
      {selected ? <Check size={layout.iconSm} strokeWidth={1.75} color={colors.accentInk} /> : null}
      {trailing ??
        (onPress && !selected ? (
          <ChevronRight size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
        ) : null)}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingVertical: spacing.micro,
    paddingStart: spacing.micro,
    paddingEnd: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  well: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  text: { flex: 1, minWidth: 0, gap: spacing.micro, paddingStart: spacing.micro },
  value: { flexShrink: 1, textAlign: 'right' },
});
