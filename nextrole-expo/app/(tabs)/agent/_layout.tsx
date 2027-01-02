// Agent stack. The named exports are the form/screen primitives shared by the Agent, Profile,
// Attention, Remote View and Copilot routes. Expo Router only treats the default export as a route.
import { router, Stack } from 'expo-router';
import { AlertTriangle, Info, ShieldAlert } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import {
  Pressable,
  StyleSheet,
  Switch,
  TextInput,
  View,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
} from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  ScreenScroll,
  StateView,
  ThemedText,
  type SkeletonPreset,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import {
  BORDER_CURVE,
  fallbackWeightFamilies,
  layout,
  radius,
  spacing,
  textVariants,
  useTheme,
  variantWeightFamilies,
} from '@/theme';
import type { ReceiptResultPayload } from '@/types';
import { codePointLength, formatClockTime, hapticSelection } from '@/utils';

export default function AgentLayout() {
  const { colors } = useTheme();
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }} />;
}

export function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/(tabs)/home'));
}

export function verified(title: string, message: string): ReceiptResultPayload {
  return { status: 'verified', title, message, ctaLabel: 'Done' };
}

export function queued(message: string): ReceiptResultPayload {
  return { status: 'queued', title: 'Queued — waiting for proof', message, ctaLabel: 'Close' };
}

/** Re-renders on an interval so countdowns stay current. */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

export function countdown(toIso: string, now: number): string {
  const seconds = Math.max(0, Math.floor((new Date(toIso).getTime() - now) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

/** The server reports whole minutes rounded down, so those requests get no seconds countdown. */
export function timeLeft(item: { expires_at: string; minutes_left?: number }, now: number): string {
  if (new Date(item.expires_at).getTime() <= now) return 'Expired';
  if (item.minutes_left === undefined) return `${countdown(item.expires_at, now)} left`;
  return item.minutes_left === 0 ? 'Under 1 min left' : `About ${item.minutes_left} min left`;
}

export interface ScreenProps {
  title: string;
  subtitle?: string;
  back?: boolean;
  trailing?: React.ReactNode;
  /** false keeps content visible in every adapter state. */
  gate?: boolean;
  skeleton?: SkeletonPreset;
  emptyTitle?: string;
  emptyMessage?: string;
  children: React.ReactNode;
}

export function Screen({
  title,
  subtitle,
  back = true,
  trailing,
  gate = true,
  skeleton = 'list',
  emptyTitle = 'Nothing here yet',
  emptyMessage,
  children,
}: ScreenProps) {
  const { adapterMode, setAdapterMode, lastSyncedAt, lastErrorBanner, clearErrorBanner } = useStoreSelector(
    (s) => ({
      adapterMode: s.adapterMode,
      setAdapterMode: s.setAdapterMode,
      lastSyncedAt: s.lastSyncedAt,
      lastErrorBanner: s.lastErrorBanner,
      clearErrorBanner: s.clearErrorBanner,
    }),
    shallowEqual
  );
  const reload = () => setAdapterMode('content');

  let body: React.ReactNode = children;
  if (gate && adapterMode === 'loading') body = <StateView state="loading" skeleton={skeleton} />;
  else if (gate && adapterMode === 'empty') {
    body = <StateView state="empty" title={emptyTitle} message={emptyMessage} actionLabel="Reload" onAction={reload} />;
  } else if (gate && adapterMode === 'error') {
    body = (
      <StateView
        state="error"
        title="Could not load this screen"
        message="The server did not answer. Your data is unchanged."
        actionLabel="Try again"
        onAction={reload}
      />
    );
  }

  return (
    <ScreenScroll
      header={<HeroHeader title={title} subtitle={subtitle} onBack={back ? goBack : undefined} trailing={trailing} />}
    >
      {lastErrorBanner ? (
        <View style={styles.block}>
          <Notice tone="danger" text={lastErrorBanner} />
          <ActionButton label="Dismiss error" variant="quiet" onPress={clearErrorBanner} />
        </View>
      ) : null}
      {gate && adapterMode === 'stale' ? (
        <StateView
          state="stale"
          title="Showing saved data"
          message={`Last synced ${formatClockTime(lastSyncedAt)}.`}
          actionLabel="Refresh"
          onAction={reload}
        />
      ) : null}
      {body}
    </ScreenScroll>
  );
}

export interface FieldProps extends Omit<TextInputProps, 'style'> {
  label: string;
  error?: string;
  mono?: boolean;
  /** Shows a Unicode code-point counter. Never truncates. */
  max?: number;
  /** Minimum height for multiline editors. */
  height?: number;
}

export function Field({ label, error, mono, max, height, multiline, value, onFocus, onBlur, ...rest }: FieldProps) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);
  const family = mono ? 'mono' : 'sans';
  const length = max ? codePointLength(value ?? '') : 0;

  return (
    <View style={styles.field}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      <TextInput
        autoCorrect={!mono}
        autoCapitalize={mono ? 'none' : 'sentences'}
        placeholderTextColor={colors.inkTertiary}
        accessibilityLabel={label}
        {...rest}
        value={value}
        multiline={multiline}
        onFocus={(e) => {
          setFocused(true);
          onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          onBlur?.(e);
        }}
        style={[
          mono ? textVariants.caption : textVariants.body,
          {
            fontFamily: fontsLoaded
              ? variantWeightFamilies[family].regular
              : fallbackWeightFamilies[family].fontFamily,
          },
          styles.input,
          multiline && { minHeight: height ?? spacing.s8 * 2, textAlignVertical: 'top' },
          {
            color: colors.inkPrimary,
            backgroundColor: colors.canvasSunken,
            borderColor: error ? colors.danger : focused ? colors.accent : colors.borderStrong,
            borderWidth: error || focused ? spacing.micro / 2 : StyleSheet.hairlineWidth,
          },
        ]}
      />
      {max ? (
        <ThemedText variant="caption" tnum tone={length > max ? 'danger' : 'tertiary'} style={styles.counter}>
          {`${length} / ${max}`}
        </ThemedText>
      ) : null}
      {error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : null}
    </View>
  );
}

export interface ChipOption<T extends string> {
  value: T;
  label: string;
  count?: number;
}

export interface ChipsProps<T extends string> {
  label?: string;
  options: ReadonlyArray<ChipOption<T>>;
  /** Selected value, or a list for multi-select. */
  value: T | ReadonlyArray<T> | undefined;
  onChange: (value: T) => void;
  style?: StyleProp<ViewStyle>;
}

export function Chips<T extends string>({ label, options, value, onChange, style }: ChipsProps<T>) {
  const { colors } = useTheme();
  const isMulti = Array.isArray(value);

  return (
    <View style={[styles.field, style]}>
      {label ? (
        <ThemedText variant="caption" tone="secondary">
          {label}
        </ThemedText>
      ) : null}
      <View style={styles.chips}>
        {options.map((option) => {
          const selected = isMulti ? (value as ReadonlyArray<T>).includes(option.value) : value === option.value;
          return (
            <Pressable
              key={option.value}
              accessibilityRole={isMulti ? 'checkbox' : 'radio'}
              accessibilityState={{ checked: selected }}
              accessibilityLabel={[label, option.label, option.count].filter((p) => p !== undefined).join(', ')}
              onPress={() => {
                hapticSelection();
                onChange(option.value);
              }}
              style={[
                styles.chip,
                {
                  backgroundColor: selected ? colors.accentSoft : colors.surfaceElevated,
                  borderColor: selected ? colors.accent : colors.borderSubtle,
                },
              ]}
            >
              <ThemedText variant="caption" tone={selected ? 'accent' : 'secondary'} tnum>
                {option.count === undefined ? option.label : `${option.label}  ${option.count}`}
              </ThemedText>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

export interface ToggleRowProps {
  title: string;
  subtitle?: string;
  value: boolean;
  onValueChange: (value: boolean) => void;
  disabled?: boolean;
}

export function ToggleRow({ title, subtitle, value, onValueChange, disabled }: ToggleRowProps) {
  const { colors } = useTheme();
  return (
    <Pressable
      accessibilityRole="switch"
      accessibilityState={{ checked: value, disabled }}
      accessibilityLabel={[title, subtitle].filter(Boolean).join(', ')}
      disabled={disabled}
      onPress={() => onValueChange(!value)}
      style={styles.toggle}
    >
      <View style={styles.flex}>
        <ThemedText strong>{title}</ThemedText>
        {subtitle ? (
          <ThemedText variant="caption" tone="secondary">
            {subtitle}
          </ThemedText>
        ) : null}
      </View>
      <Switch
        value={value}
        disabled={disabled}
        onValueChange={onValueChange}
        importantForAccessibility="no-hide-descendants"
        trackColor={{ false: colors.borderStrong, true: colors.accent }}
        thumbColor={colors.inkPrimary}
      />
    </Pressable>
  );
}

export function Card({ children, style }: { children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop }, style]}>
      {children}
    </View>
  );
}

export function MonoBlock({ text }: { text: string }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.mono, { backgroundColor: colors.canvasSunken }]}>
      <ThemedText variant="caption" mono selectable>
        {text}
      </ThemedText>
    </View>
  );
}

export function Notice({ text, tone = 'neutral' }: { text: string; tone?: 'neutral' | 'attention' | 'danger' }) {
  const { colors } = useTheme();
  const palette = {
    neutral: { bg: colors.practiceBg, ink: colors.practiceInk, Icon: Info },
    attention: { bg: colors.attentionSoft, ink: colors.attentionInk, Icon: AlertTriangle },
    danger: { bg: colors.dangerSoft, ink: colors.dangerInk, Icon: ShieldAlert },
  }[tone];

  return (
    <View accessibilityLiveRegion="polite" style={[styles.notice, { backgroundColor: palette.bg }]}>
      <palette.Icon size={layout.iconSm} strokeWidth={1.75} color={palette.ink} />
      <ThemedText variant="caption" color={palette.ink} style={styles.flex}>
        {text}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1, gap: spacing.micro },
  block: { gap: spacing.s1 },
  field: { gap: spacing.micro },
  input: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  counter: { textAlign: 'right' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  chip: {
    minHeight: layout.minTouchTarget,
    minWidth: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: spacing.s2,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
  },
  toggle: { minHeight: layout.minTouchTarget, flexDirection: 'row', alignItems: 'center', gap: spacing.s2, padding: spacing.s1 },
  card: {
    gap: spacing.s2,
    padding: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  mono: { padding: spacing.s2, borderRadius: radius.md, borderCurve: BORDER_CURVE },
  notice: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s1,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
});
