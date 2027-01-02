import { Stack } from 'expo-router';
import React, { useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { canApply } from '@/api/mappers';
import { ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme, useThemeColors } from '@/theme';
import type { Job } from '@/types';
import { platformLabel } from '@/utils';

import { useIsLive } from '../home/_layout';

export const unstable_settings = { initialRouteName: 'index' };

export default function JobsLayout() {
  const colors = useThemeColors();
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }} />;
}

// Helpers shared by the Jobs screens.

export { canApply };

/** "Applied" and "Emailed" wording needs server proof. */
export function jobStatusLabel(job: Job): string {
  const claimsDone = job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed';
  return claimsDone && job.submission_confirmed !== true ? 'Not confirmed' : job.display.label;
}

export function useApplyReceipt() {
  const { openReceipt, todaySummary } = useAppStore();
  const live = useIsLive();

  return (job: Job) => {
    const limit = todaySummary.applications_limit;
    openReceipt({
      id: `apply_jobs:${job.id}`,
      title: `Apply to ${job.company}`,
      subtitle: live
        ? 'This submits on the employer site and cannot be withdrawn here.'
        : 'Practice run. Nothing is submitted to the employer.',
      slideLabel: 'Slide to apply',
      fallbackButtonLabel: `Apply to ${job.company}`,
      verifiedTitle: 'Application confirmed',
      tone: 'accent',
      details: [
        { label: 'Role', value: job.title },
        { label: 'Platform', value: platformLabel(job.platform) },
        { label: 'Mode', value: live ? 'Live send' : 'Practice', tone: live ? 'danger' : 'default' },
        {
          label: 'Daily cap left',
          value: limit === null ? 'No cap' : String(Math.max(0, limit - todaySummary.applications_today)),
          tnum: true,
        },
      ],
      warningNote: 'A job counts as applied only after the server confirms the submission.',
      onConfirm: async () => ({
        status: 'queued',
        title: 'Queued — waiting for proof',
        message: live ? 'Waiting for the server to confirm the submission.' : 'Practice run queued. Nothing is submitted.',
        ctaLabel: 'Done',
      }),
    });
  };
}

export function TextField({ label, style, multiline, editable = true, ...rest }: TextInputProps & { label: string }) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.field}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={colors.inkTertiary}
        multiline={multiline}
        editable={editable}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        {...rest}
        style={[
          textVariants.body,
          !fontsLoaded && styles.systemFont,
          styles.input,
          multiline && styles.multiline,
          {
            color: editable ? colors.inkPrimary : colors.inkSecondary,
            backgroundColor: colors.canvasSunken,
            borderColor: focused ? colors.accent : colors.borderStrong,
          },
          style,
        ]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: spacing.micro },
  input: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    borderWidth: 1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  multiline: { minHeight: spacing.s8 * 3, paddingVertical: spacing.s2, textAlignVertical: 'top' },
  systemFont: { fontFamily: undefined },
});
