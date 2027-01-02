import React from 'react';
import { StyleSheet, View } from 'react-native';

import { HairlineGroup, HairlineRow, HeroHeader, ScreenScroll, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { radius, spacing, useTheme } from '@/theme';
import type { AnalyticsFunnel } from '@/types';
import { formatPercent, formatRelativeTime, platformLabel } from '@/utils';

import { DataGate, goBack, Panel } from './_layout';

const FUNNEL_STEPS: Array<{ key: Exclude<keyof AnalyticsFunnel, 'updated_at'>; label: string }> = [
  { key: 'discovered', label: 'Discovered' },
  { key: 'matched_70_plus', label: 'Matched 70% or more' },
  { key: 'attempted', label: 'Attempted' },
  { key: 'submission_confirmed', label: 'Submission confirmed' },
  { key: 'emailed_hr', label: 'Emailed HR' },
  { key: 'replies_received', label: 'Replies' },
  { key: 'interviews', label: 'Interviews' },
];

export default function AnalyticsScreen() {
  const { analyticsFunnel, conversionReport, answerSourcesReport, liveApi } = useAppStore();
  // The server counts high fit from 65 and reports no interviews.
  const steps = liveApi
    ? FUNNEL_STEPS.filter((s) => s.key !== 'interviews').map((s) =>
        s.key === 'matched_70_plus' ? { ...s, label: 'High fit (65+)' } : s
      )
    : FUNNEL_STEPS;
  const max = Math.max(1, ...FUNNEL_STEPS.map((s) => analyticsFunnel[s.key]));

  return (
    <ScreenScroll header={<HeroHeader title="Analytics" subtitle="Counts only, no personal data" onBack={goBack} />}>
      <DataGate emptyTitle="No numbers yet" emptyMessage="Run a search to start the funnel.">
        <View style={styles.section}>
          <ThemedText variant="title">Funnel</ThemedText>
          <Panel>
            {steps.map((step) => (
              <Bar key={step.key} label={step.label} value={String(analyticsFunnel[step.key])} fraction={analyticsFunnel[step.key] / max} />
            ))}
          </Panel>
          <ThemedText variant="caption" tone="tertiary" tnum>
            {`Updated ${formatRelativeTime(analyticsFunnel.updated_at)}`}
          </ThemedText>
        </View>

        <HairlineGroup
          title="Conversion by platform"
          footer={`Phone handoffs: ${conversionReport.phone_handoffs_completed} completed of ${conversionReport.phone_handoffs_opened} opened`}
        >
          {conversionReport.platforms.map((row) => (
            <HairlineRow
              key={row.platform}
              title={platformLabel(row.platform)}
              subtitle={
                liveApi
                  ? `${row.confirmed} applied of ${row.attempted} jobs found`
                  : `${row.confirmed} of ${row.attempted} confirmed, ${row.needs_owner} need you, ${row.failed} failed`
              }
              value={formatPercent(row.conversion_pct)}
              tnum
            />
          ))}
        </HairlineGroup>

        <View style={styles.section}>
          <ThemedText variant="title">Answer sources</ThemedText>
          <ThemedText variant="caption" tone="secondary" tnum>
            {`Last ${answerSourcesReport.days} days: ${answerSourcesReport.total} answers across ${answerSourcesReport.jobs} jobs`}
          </ThemedText>
          <Panel>
            {answerSourcesReport.sources.map((row) => (
              <Bar
                key={row.source}
                label={row.label}
                value={`${row.count} (${formatPercent(row.percent)})`}
                fraction={row.percent / 100}
              />
            ))}
          </Panel>
        </View>

        <HairlineGroup title="Asked most">
          {answerSourcesReport.asked_most.map((row) => (
            <HairlineRow key={row.topic} title={row.topic.replace(/_/g, ' ')} value={String(row.count)} tnum />
          ))}
        </HairlineGroup>
      </DataGate>
    </ScreenScroll>
  );
}

function Bar({ label, value, fraction }: { label: string; value: string; fraction: number }) {
  const { colors } = useTheme();
  return (
    <View accessible accessibilityLabel={`${label}: ${value}`} style={styles.bar}>
      <View style={styles.barHead}>
        <ThemedText variant="caption" tone="secondary" style={styles.flex}>
          {label}
        </ThemedText>
        <ThemedText variant="caption" tnum>
          {value}
        </ThemedText>
      </View>
      <View style={[styles.track, { backgroundColor: colors.canvasSunken }]}>
        <View style={[styles.fill, { backgroundColor: colors.accent, width: `${Math.min(100, fraction * 100)}%` }]} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s1 },
  bar: { gap: spacing.micro },
  barHead: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
  track: { height: spacing.s1, borderRadius: radius.full, overflow: 'hidden' },
  fill: { height: '100%', borderRadius: radius.full },
});
