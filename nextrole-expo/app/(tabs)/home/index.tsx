import { router } from 'expo-router';
import { BarChart3, ClipboardCheck, MessageSquare, PauseCircle, Scale, ShieldAlert, Activity } from 'lucide-react-native';
import React from 'react';
import { StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  QuotaRing,
  runDetailHref,
  ScreenScroll,
  ShimmerSkeleton,
  ThemedText,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { DataAdapterMode } from '@/types';
import { formatClockTime, formatPercent } from '@/utils';

import { ChipRow, DataGate, RUN_STATUS_WORD, useHasData } from './_layout';

const STATES: ReadonlyArray<{ value: DataAdapterMode; label: string }> = [
  { value: 'content', label: 'Content' },
  { value: 'loading', label: 'Loading' },
  { value: 'empty', label: 'Empty' },
  { value: 'stale', label: 'Stale' },
  { value: 'error', label: 'Error' },
];

export default function HomeScreen() {
  const {
    adapterMode,
    setAdapterMode,
    lastSyncedAt,
    automationStatus,
    todaySummary,
    pausedServices,
    attentionItems,
    pendingReviewCount,
    waitingDecisions,
    unreadRepliesCount,
    runs,
  } = useAppStore();
  const hasData = useHasData();

  const attention = attentionItems.filter((a) => a.status === 'open').length;
  const decisions = waitingDecisions.unsure_messages.length + waitingDecisions.outage_jobs.length;
  const needs = [
    { title: 'Attention', subtitle: 'Codes, sign-ins and human checks', count: attention, icon: ShieldAlert, path: '/attention' },
    { title: 'Review', subtitle: 'Jobs to confirm or unblock', count: pendingReviewCount, icon: ClipboardCheck, path: '/(tabs)/home/review' },
    { title: 'Decisions', subtitle: 'Unsure messages and outage jobs', count: decisions, icon: Scale, path: '/(tabs)/home/decisions' },
    { title: 'Replies', subtitle: 'Recruiter drafts to check', count: unreadRepliesCount, icon: MessageSquare, path: '/(tabs)/jobs/replies' },
  ];
  const total = needs.reduce((sum, item) => sum + item.count, 0);
  const { emails_today: emails, emails_limit: emailLimit } = todaySummary;

  const subtitle = !hasData
    ? undefined
    : adapterMode === 'stale'
      ? `Last seen ${formatClockTime(lastSyncedAt)}`
      : `Automation: ${automationStatus.state}`;

  return (
    <ScreenScroll
      header={
        <HeroHeader title="Today" subtitle={subtitle}>
          {hasData ? (
            <View style={styles.hero}>
              <QuotaRing
                label="Applications today"
                value={todaySummary.applications_today}
                limit={todaySummary.applications_limit}
              />
              <View style={styles.telemetry}>
                <Metric label="Average match" value={formatPercent(todaySummary.avg_match_score)} large />
                <Metric label="Strong matches" value={String(todaySummary.strong_matches_today)} />
                <Metric label="Emails today" value={emailLimit === null ? String(emails) : `${emails}/${emailLimit}`} />
                <Metric label="Replies today" value={String(todaySummary.replies_today)} />
              </View>
            </View>
          ) : adapterMode === 'loading' ? (
            <ShimmerSkeleton preset="hero" />
          ) : null}
        </HeroHeader>
      }
    >
      {__DEV__ ? (
        <View style={styles.devSwitch}>
          <ThemedText variant="caption" tone="tertiary">
            Preview data state (development)
          </ThemedText>
          <ChipRow options={STATES} selected={[adapterMode]} onPress={setAdapterMode} />
        </View>
      ) : null}

      <DataGate emptyTitle="Nothing to report yet" emptyMessage="Runs and alerts show here after your first search.">
        {pausedServices.length > 0 ? (
          <HairlineGroup title="Paused services">
            {pausedServices.map((service) => (
              <HairlineRow
                key={service.service}
                icon={PauseCircle}
                title={service.label}
                subtitle={
                  service.open_until
                    ? `${service.reason} Resumes around ${formatClockTime(service.open_until)}.`
                    : service.reason
                }
              />
            ))}
          </HairlineGroup>
        ) : null}

        <HairlineGroup title={total > 0 ? `Needs you (${total})` : 'Nothing needs you'}>
          {needs.map((item) => (
            <HairlineRow
              key={item.title}
              icon={item.icon}
              title={item.title}
              subtitle={item.subtitle}
              value={String(item.count)}
              tnum
              onPress={() => router.push(asHref(item.path))}
            />
          ))}
        </HairlineGroup>

        <HairlineGroup title="Recent runs">
          {runs.slice(0, 3).map((run) => (
            <HairlineRow
              key={run.run_id}
              title={run.title}
              subtitle={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' in practice' : ''}`}
              value={`${run.done}/${run.total}`}
              tnum
              onPress={() => router.push(runDetailHref(run.run_id))}
            />
          ))}
        </HairlineGroup>

        <View style={styles.links}>
          <ActionButton
            label="All runs"
            icon={Activity}
            variant="secondary"
            onPress={() => router.push(asHref('/(tabs)/home/runs'))}
          />
          <ActionButton
            label="Analytics"
            icon={BarChart3}
            variant="secondary"
            onPress={() => router.push(asHref('/(tabs)/home/analytics'))}
          />
        </View>
      </DataGate>
    </ScreenScroll>
  );
}

function Metric({ label, value, large }: { label: string; value: string; large?: boolean }) {
  return (
    <View accessible accessibilityLabel={`${label}: ${value}`}>
      <ThemedText variant={large ? 'display' : 'body'} strong tnum>
        {value}
      </ThemedText>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.s3 },
  telemetry: { flex: 1, minWidth: spacing.s8 * 2, gap: spacing.s1 },
  devSwitch: { gap: spacing.s1 },
  links: { gap: spacing.s1 },
});
