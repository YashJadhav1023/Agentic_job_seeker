import type { LucideIcon } from 'lucide-react-native';
import React from 'react';
import { ActivityIndicator, Platform, Pressable, StyleSheet, type PressableProps, type StyleProp, type ViewStyle } from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from 'react-native-reanimated';

import { BORDER_CURVE, durations, easings, layout, radius, spacing, useTheme } from '@/theme';

import { ThemedText } from './ThemedText';

export type ActionButtonVariant = 'primary' | 'secondary' | 'danger' | 'quiet';

export interface ActionButtonProps extends Omit<PressableProps, 'style' | 'children'> {
  label: string;
  variant?: ActionButtonVariant;
  icon?: LucideIcon;
  /** Submitting state: disables the button and shows the 20dp inline indicator. */
  loading?: boolean;
  /** Compact list mode: skips Reanimated shared value allocation and uses lightweight Pressable feedback. */
  dense?: boolean;
  corner?: number;
  style?: StyleProp<ViewStyle>;
}

function getButtonPalette(variant: ActionButtonVariant, colors: ReturnType<typeof useTheme>['colors']) {
  return {
    primary: { bg: colors.accent, pressed: colors.accentPressed, ink: colors.onAccent },
    danger: { bg: colors.danger, pressed: colors.dangerPressed, ink: colors.onDanger },
    secondary: { bg: colors.surfaceElevated, pressed: colors.surfacePressed, ink: colors.inkPrimary },
    quiet: { bg: 'transparent', pressed: colors.surfaceRowPressed, ink: colors.inkPrimary },
  }[variant];
}

function DenseActionButton({
  label,
  variant = 'primary',
  icon: Icon,
  loading = false,
  dense = false,
  disabled,
  corner = radius.md,
  style,
  accessibilityLabel,
  ...rest
}: ActionButtonProps) {
  const { colors } = useTheme();
  const isDisabled = Boolean(disabled) || loading;
  const palette = getButtonPalette(variant, colors);

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      hitSlop={dense ? spacing.micro : undefined}
      pressRetentionOffset={spacing.s2}
      disabled={isDisabled}
      {...rest}
      style={({ pressed }) => [
        styles.button,
        dense && styles.denseButton,
        { borderRadius: corner, backgroundColor: pressed ? palette.pressed : palette.bg },
        pressed && !isDisabled && styles.pressed,
        isDisabled && !loading && styles.disabled,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator size={layout.iconSm} color={palette.ink} />
      ) : Icon ? (
        <Icon size={layout.iconSm} strokeWidth={1.75} color={palette.ink} />
      ) : null}
      <ThemedText strong color={palette.ink} style={styles.label}>
        {label}
      </ThemedText>
    </Pressable>
  );
}

function AnimatedActionButton({
  label,
  variant = 'primary',
  icon: Icon,
  loading = false,
  disabled,
  corner = radius.md,
  style,
  onPressIn,
  onPressOut,
  accessibilityLabel,
  ...rest
}: Omit<ActionButtonProps, 'dense'>) {
  const { colors } = useTheme();
  const scale = useSharedValue(1);
  const isDisabled = Boolean(disabled) || loading;
  const animated = useAnimatedStyle(() => ({ transform: [{ scale: scale.get() }] }));
  const press = (to: number) =>
    scale.set(withTiming(to, { duration: durations.press, easing: easings.uiOut }));
  const palette = getButtonPalette(variant, colors);

  return (
    <Animated.View style={[animated, style]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? label}
        accessibilityState={{ disabled: isDisabled, busy: loading }}
        pressRetentionOffset={spacing.s2}
        disabled={isDisabled}
        onPressIn={(e) => {
          press(0.97);
          onPressIn?.(e);
        }}
        onPressOut={(e) => {
          press(1);
          onPressOut?.(e);
        }}
        {...rest}
        style={({ pressed }) => [
          styles.button,
          { borderRadius: corner, backgroundColor: pressed ? palette.pressed : palette.bg },
          isDisabled && !loading && styles.disabled,
        ]}
      >
        {loading ? (
          <ActivityIndicator size={layout.iconSm} color={palette.ink} />
        ) : Icon ? (
          <Icon size={layout.iconSm} strokeWidth={1.75} color={palette.ink} />
        ) : null}
        <ThemedText strong color={palette.ink} style={styles.label}>
          {label}
        </ThemedText>
      </Pressable>
    </Animated.View>
  );
}

export function ActionButton({ dense = false, ...props }: ActionButtonProps) {
  return dense || Platform.OS === 'android' ? (
    <DenseActionButton dense={dense} {...props} />
  ) : (
    <AnimatedActionButton {...props} />
  );
}

const styles = StyleSheet.create({
  button: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.s1,
    borderCurve: BORDER_CURVE,
  },
  denseButton: {
    minHeight: layout.pillVisualHeight,
    paddingHorizontal: spacing.s1 + spacing.micro,
    paddingVertical: spacing.micro,
  },
  label: { textAlign: 'center', flexShrink: 1 },
  pressed: { opacity: 0.86 },
  disabled: { opacity: 0.48 },
});
