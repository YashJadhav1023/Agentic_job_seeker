import { Clock, Inbox, XCircle } from 'lucide-react-native';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';

import { ActionButton } from './ActionButton';
import { ShimmerSkeleton, type SkeletonPreset } from './ShimmerSkeleton';
import { ThemedText } from './ThemedText';

export type StateViewProps =
  | { state: 'loading'; skeleton?: SkeletonPreset }
  | {
      state: 'empty' | 'error' | 'stale';
      title: string;
      message?: string;
      /** Verb-first, e.g. "Clear filters". */
      actionLabel: string;
      onAction: () => void;
    };

export function StateView(props: StateViewProps) {
  const { colors } = useTheme();
  if (props.state === 'loading') return <ShimmerSkeleton preset={props.skeleton ?? 'list'} />;

  const { state, title, message, actionLabel, onAction } = props;
  const Icon = { empty: Inbox, error: XCircle, stale: Clock }[state];
  const ink = { empty: colors.inkSecondary, error: colors.dangerInk, stale: colors.attentionInk }[state];

  return (
    <View
      accessibilityLiveRegion={state === 'error' ? 'assertive' : 'polite'}
      style={[styles.card, { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop }]}
    >
      <Icon size={layout.iconMd} strokeWidth={1.75} color={ink} />
      <ThemedText variant="title" style={styles.center}>
        {title}
      </ThemedText>
      {message ? (
        <ThemedText tone="secondary" selectable={state === 'error'} style={styles.center}>
          {message}
        </ThemedText>
      ) : null}
      <ActionButton label={actionLabel} onPress={onAction} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    alignItems: 'center',
    gap: spacing.s2,
    padding: spacing.s4,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  center: { textAlign: 'center' },
});
