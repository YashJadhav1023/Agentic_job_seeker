import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import {
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  runDetailHref,
  StateView,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { RunSummary } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, RUN_STATUS_WORD, useGutter, useHasData } from '../_layout';

export default function RunsScreen() {
  const { colors } = useTheme();
  const { runs, queueSnapshot } = useAppStore();
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();

  const queue = [...queueSnapshot.running, ...queueSnapshot.queued];
  const history = runs.filter((r) => r.status !== 'running' && r.status !== 'queued');

  const row = (run: RunSummary) => (
    <HairlineRow
      key={run.run_id}
      title={run.title}
      subtitle={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' in practice' : ''}, ${formatRelativeTime(run.updated_at)}`}
      value={`${run.done}/${run.total}`}
      tnum
      onPress={() => router.push(runDetailHref(run.run_id))}
    />
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={hasData ? history : []}
        keyExtractor={(run) => run.run_id}
        estimatedItemSize={spacing.s8}
        contentContainerStyle={{ paddingBottom: bottom }}
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader title="Runs and queue" onBack={goBack} />
            <View style={[gutter, styles.body]}>
              <DataGate emptyTitle="No runs yet" emptyMessage="Searches and applications show here.">
                <HairlineGroup
                  title="Active queue"
                  footer={`${queueSnapshot.running.length} of ${queueSnapshot.max_parallel} parallel slots in use`}
                >
                  {queue.length > 0 ? queue.map(row) : <HairlineRow title="No active runs" />}
                </HairlineGroup>
                <ThemedText variant="title" accessibilityRole="header">
                  History
                </ThemedText>
              </DataGate>
            </View>
          </View>
        }
        renderItem={({ item }) => <View style={gutter}>{row(item)}</View>}
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No finished runs"
                message="Finished runs move here."
                actionLabel="Search jobs"
                onAction={() => router.push(asHref('/(tabs)/jobs/search'))}
              />
            </View>
          ) : null
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s3, paddingBottom: spacing.s1 },
  body: { gap: spacing.s3 },
});
