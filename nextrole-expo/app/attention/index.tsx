import { router } from 'expo-router';
import { SkipForward } from 'lucide-react-native';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, asHref, StateView, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { AttentionKind } from '@/types';

import { Card, goBack, Screen, timeLeft, useNow } from '../(tabs)/agent/_layout';

const KIND: Record<AttentionKind, { label: string; action: string }> = {
  otp: { label: 'Code needed', action: 'Enter code' },
  question: { label: 'Question', action: 'Answer question' },
  login: { label: 'Sign-in needed', action: 'Sign in' },
  human_check: { label: 'Human check', action: 'Solve check' },
};

export default function AttentionQueueScreen() {
  const { attentionItems, skipAttention } = useAppStore();
  const now = useNow();
  const open = attentionItems
    .filter((a) => a.status === 'open')
    .sort((a, b) => a.expires_at.localeCompare(b.expires_at));

  return (
    <Screen title="Needs you" subtitle="Soonest to expire first" emptyTitle="Nothing is waiting on you">
      {open.length === 0 ? (
        <StateView state="empty" title="Nothing is waiting on you" actionLabel="Go back" onAction={goBack} />
      ) : null}
      {open.map((item) => {
        const expired = new Date(item.expires_at).getTime() <= now;
        return (
          <Card key={item.id}>
            <View style={styles.chips}>
              <StatusChip tone="attention" label={KIND[item.kind].label} />
              <StatusChip tone={expired ? 'danger' : 'neutral'} tnum label={timeLeft(item, now)} />
            </View>
            <ThemedText strong>{item.company ?? item.site}</ThemedText>
            <ThemedText variant="caption" tone="secondary">
              {[item.job_title, item.site].filter(Boolean).join('  ')}
            </ThemedText>
            <ThemedText>{item.reason}</ThemedText>
            <View style={styles.actions}>
              <ActionButton
                label={KIND[item.kind].action}
                disabled={expired}
                onPress={() => router.push(asHref(`/attention/${item.id}`))}
                style={styles.flex}
              />
              <ActionButton label="Skip" variant="quiet" icon={SkipForward} onPress={() => skipAttention(item.id)} />
            </View>
          </Card>
        );
      })}
    </Screen>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
