import { FlashList } from '@shopify/flash-list';
import { router, useFocusEffect } from 'expo-router';
import { SkipForward } from 'lucide-react-native';
import React, { memo, useCallback, useEffect, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  ActionButton,
  asHref,
  HeroHeader,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { AttentionItem, AttentionKind } from '@/types';

import { goBack, timeLeft } from '../(tabs)/agent/_layout';

const KIND: Record<AttentionKind, { label: string; action: string }> = {
  otp: { label: 'Code needed', action: 'Enter code' },
  question: { label: 'Question', action: 'Answer question' },
  login: { label: 'Sign-in needed', action: 'Sign in' },
  human_check: { label: 'Human check', action: 'Solve check' },
};

export default function AttentionQueueScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { attentionItems, skipAttention } = useStoreSelector(
    (s) => ({ attentionItems: s.attentionItems, skipAttention: s.skipAttention }),
    shallowEqual
  );
  const [isFocused, setIsFocused] = useState(true);

  // Stop every per-row timer immediately when this screen loses focus.
  useFocusEffect(
    useCallback(() => {
      setIsFocused(true);
      return () => setIsFocused(false);
    }, [])
  );

  const open = useMemo(
    () =>
      attentionItems
        .filter((a) => a.status === 'open')
        .sort((a, b) => a.expires_at.localeCompare(b.expires_at)),
    [attentionItems]
  );

  const renderItem = useCallback(
    ({ item }: { item: AttentionItem }) => (
      <AttentionRow item={item} isFocused={isFocused} onSkip={skipAttention} />
    ),
    [isFocused, skipAttention]
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={open}
        keyExtractor={(item) => String(item.id)}
        estimatedItemSize={188}
        contentContainerStyle={{ paddingBottom: insets.bottom + spacing.s3 }}
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader
              title="Needs you"
              subtitle={open.length > 0 ? `${open.length} waiting · Soonest to expire first` : 'Soonest to expire first'}
              onBack={goBack}
            />
          </View>
        }
        renderItem={renderItem}
        ListEmptyComponent={
          <View style={styles.emptyWrap}>
            <StateView
              state="empty"
              title="Nothing is waiting on you"
              actionLabel="Go back"
              onAction={goBack}
            />
          </View>
        }
      />
      <StatusBarScrim tone="panel" />
    </View>
  );
}

/** Isolated per-row timer so only this tiny chip re-renders as time ticks. */
const ExpiryChip = memo(function ExpiryChip({
  expiresAt,
  minutesLeft,
  isFocused,
  onExpired,
}: {
  expiresAt: string;
  minutesLeft?: number;
  isFocused: boolean;
  onExpired: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  const expiryMs = useMemo(() => new Date(expiresAt).getTime(), [expiresAt]);

  useEffect(() => {
    if (!isFocused) return;
    const current = Date.now();
    setNow(current);
    if (expiryMs <= current) {
      onExpired();
      return;
    }
    const intervalMs = minutesLeft === undefined ? 1000 : 15_000;
    const id = setInterval(() => {
      const tick = Date.now();
      setNow(tick);
      if (expiryMs <= tick) {
        onExpired();
        clearInterval(id);
      }
    }, intervalMs);
    return () => clearInterval(id);
  }, [isFocused, expiryMs, minutesLeft, onExpired]);

  const expired = expiryMs <= now;
  return (
    <StatusChip
      tone={expired ? 'danger' : 'neutral'}
      tnum
      label={timeLeft({ expires_at: expiresAt, minutes_left: minutesLeft }, now)}
    />
  );
});

const AttentionRow = memo(function AttentionRow({
  item,
  isFocused,
  onSkip,
}: {
  item: AttentionItem;
  isFocused: boolean;
  onSkip: (id: number) => void;
}) {
  const { colors } = useTheme();
  const [expired, setExpired] = useState(() => new Date(item.expires_at).getTime() <= Date.now());

  useEffect(() => {
    setExpired(new Date(item.expires_at).getTime() <= Date.now());
  }, [item.expires_at]);

  const handleExpired = useCallback(() => setExpired(true), []);
  const handleOpen = useCallback(() => router.push(asHref(`/attention/${item.id}`)), [item.id]);
  const handleSkip = useCallback(() => onSkip(item.id), [onSkip, item.id]);
  const kindMeta = KIND[item.kind];

  return (
    <View style={styles.rowOuter}>
      <View
        style={[
          styles.card,
          { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop, borderColor: colors.borderSubtle },
        ]}
      >
        <View style={styles.chips}>
          <StatusChip tone="attention" label={kindMeta.label} />
          <ExpiryChip
            expiresAt={item.expires_at}
            minutesLeft={item.minutes_left}
            isFocused={isFocused}
            onExpired={handleExpired}
          />
        </View>
        <ThemedText strong>{item.company ?? item.site}</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          {[item.job_title, item.site].filter(Boolean).join(' · ')}
        </ThemedText>
        <ThemedText>{item.reason}</ThemedText>
        <View style={styles.actions}>
          <ActionButton
            label={kindMeta.action}
            dense
            disabled={expired}
            onPress={handleOpen}
            style={styles.flex}
          />
          <ActionButton
            label="Skip"
            variant="quiet"
            dense
            icon={SkipForward}
            onPress={handleSkip}
          />
        </View>
      </View>
    </View>
  );
});

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { paddingBottom: spacing.s2 },
  rowOuter: {
    width: '100%',
    maxWidth: layout.readingMaxWidth,
    alignSelf: 'center',
    paddingHorizontal: spacing.s2,
    paddingBottom: spacing.s2,
  },
  emptyWrap: {
    paddingHorizontal: spacing.s2,
    paddingTop: spacing.s2,
  },
  card: {
    gap: spacing.s1 + 2,
    padding: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
