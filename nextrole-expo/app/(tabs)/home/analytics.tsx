import { router } from 'expo-router';
import { RefreshCw, Server } from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  MatchBadge,
  ScreenScroll,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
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

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

interface DayPoint {
  label: string;
  applied: number;
  emails: number;
  today: boolean;
}

function asObj(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {};
}

function asList(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value.map(asObj) : [];
}

function num(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? Math.round(value) : 0;
}

export default function AnalyticsScreen() {
  const { colors } = useTheme();
  const {
    analyticsFunnel,
    conversionReport,
    answerSourcesReport,
    todaySummary,
    jobs,
    hrContactsCount,
    runs,
    liveApi,
    syncNow,
  } = useStoreSelector(
    (s) => ({
      analyticsFunnel: s.analyticsFunnel,
      conversionReport: s.conversionReport,
      answerSourcesReport: s.answerSourcesReport,
      todaySummary: s.todaySummary,
      jobs: s.jobs,
      hrContactsCount: s.hrContacts.length,
      runs: s.runs,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );

  const [refreshing, setRefreshing] = useState(false);
  const [tracker, setTracker] = useState<Record<string, unknown> | null>(null);

  const loadTracker = useCallback(async () => {
    if (!liveApi) {
      setTracker(null);
      return;
    }
    try {
      const reply = await liveApi.callTool('tracker_report');
      setTracker(asObj(reply));
    } catch {
      // Keep cached store metrics when tracker_report is unavailable.
    }
  }, [liveApi]);

  useEffect(() => {
    void loadTracker();
  }, [loadTracker]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await Promise.all([syncNow(), loadTracker()]);
    } finally {
      setRefreshing(false);
    }
  }, [syncNow, loadTracker]);

  // The server counts high fit from 65 and reports no interviews.
  const steps = liveApi
    ? FUNNEL_STEPS.filter((s) => s.key !== 'interviews').map((s) =>
        s.key === 'matched_70_plus' ? { ...s, label: 'High fit (65+)' } : s
      )
    : FUNNEL_STEPS;
  // Compute max strictly over the filtered steps shown.
  const maxFunnel = Math.max(1, ...steps.map((s) => analyticsFunnel[s.key]));

  const last7Days = useMemo<DayPoint[]>(() => {
    const serverDays = asList(tracker?.last_7_days);
    if (serverDays.length > 0) {
      const todayIso = new Date().toISOString().slice(0, 10);
      return serverDays.map((d) => {
        const raw = typeof d.day === 'string' ? d.day : '';
        const parsed = raw ? new Date(raw) : null;
        const valid = parsed && !Number.isNaN(parsed.getTime());
        const isToday = raw.startsWith(todayIso);
        return {
          label: isToday ? 'Today' : valid ? WEEKDAYS[parsed.getDay()] ?? raw : raw,
          applied: num(d.applications),
          emails: num(d.emails),
          today: isToday,
        };
      });
    }
    const today = new Date();
    const bucket: DayPoint[] = [];
    for (let i = 6; i >= 0; i -= 1) {
      const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
      bucket.push({
        label: i === 0 ? 'Today' : WEEKDAYS[d.getDay()] ?? '',
        applied: 0,
        emails: 0,
        today: i === 0,
      });
    }
    for (const run of runs) {
      if (run.dry_run) continue;
      const d = new Date(run.started_at);
      if (Number.isNaN(d.getTime())) continue;
      const diff = Math.floor((new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime() - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86_400_000);
      if (diff >= 0 && diff < 7) {
        bucket[6 - diff].applied += run.done;
      }
    }
    bucket[6].applied = Math.max(bucket[6].applied, todaySummary.applications_today);
    bucket[6].emails = Math.max(bucket[6].emails, todaySummary.emails_today);
    return bucket;
  }, [tracker, runs, todaySummary.applications_today, todaySummary.emails_today]);

  const maxDayTotal = Math.max(1, ...last7Days.map((d) => Math.max(d.applied, d.emails)));

  const totals = asObj(tracker?.totals);
  const allTime = {
    jobs_found: tracker ? num(totals.jobs_found) : analyticsFunnel.discovered,
    applications: tracker ? num(totals.applications) : analyticsFunnel.submission_confirmed,
    emails_sent: tracker ? num(totals.emails_sent) : analyticsFunnel.emailed_hr,
    hr_contacts: tracker ? num(totals.hr_contacts) : hrContactsCount,
    emails_failed: tracker ? num(totals.emails_failed) : 0,
  };

  const matchBands = useMemo(() => {
    const bands = [
      { label: 'Strong match (80%+)', min: 80, max: 101 },
      { label: 'Good match (65–79%)', min: 65, max: 80 },
      { label: 'Fair match (50–64%)', min: 50, max: 65 },
      { label: 'Low match (<50%)', min: 0, max: 50 },
    ];
    return bands.map((band) => {
      const inBand = jobs.filter((j) => j.score >= band.min && j.score < band.max);
      const applied = inBand.filter((j) => j.status === 'applied' || j.status === 'already_applied').length;
      return { ...band, jobs: inBand.length, applied };
    });
  }, [jobs]);

  const waitingTopJobs = useMemo(() => {
    const serverWaiting = asList(tracker?.top_waiting_jobs);
    if (serverWaiting.length > 0) {
      return serverWaiting.slice(0, 5).map((j, idx) => ({
        id: num(j.id) || num(j.job_id) || idx,
        hasRoute: Boolean(num(j.id) || num(j.job_id)),
        title: typeof j.title === 'string' ? j.title : 'Untitled role',
        company: typeof j.company === 'string' ? j.company : '',
        score: num(j.score),
      }));
    }
    return jobs
      .filter((j) => j.status === 'new' || j.status === 'scored' || j.status === 'retryable')
      .sort((a, b) => b.score - a.score)
      .slice(0, 5)
      .map((j) => ({
        id: j.id,
        hasRoute: true,
        title: j.title,
        company: j.company,
        score: j.score,
      }));
  }, [tracker, jobs]);

  return (
    <ScreenScroll
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
      }
      header={
        <HeroHeader
          title="Analytics"
          subtitle="Counts only, no personal data"
          onBack={goBack}
          trailing={
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Refresh analytics"
              onPress={() => void onRefresh()}
              hitSlop={spacing.s1}
              style={[styles.iconBtn, { backgroundColor: colors.surfaceElevated }]}
            >
              <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
            </Pressable>
          }
        />
      }
    >
      <DataGate emptyTitle="No numbers yet" emptyMessage="Run a search to start the funnel.">
        <View style={styles.todayRow}>
          <TodayStat label="Applied today" value={todaySummary.applications_today} />
          <TodayStat label="Emails today" value={todaySummary.emails_today} />
          <TodayStat label="Replies today" value={todaySummary.replies_today} />
        </View>

        <View style={styles.section}>
          <ThemedText variant="title">Last 7 days</ThemedText>
          <Panel>
            <View style={styles.weekChart}>
              {last7Days.map((day, idx) => (
                <View key={`${day.label}-${idx}`} style={styles.dayCol} accessible accessibilityLabel={`${day.label}: ${day.applied} applied, ${day.emails} emails`}>
                  <View style={styles.dayBars}>
                    <View
                      style={[
                        styles.dayBar,
                        {
                          height: Math.max(4, (day.applied / maxDayTotal) * 84),
                          backgroundColor: day.today ? colors.accent : colors.accentSoft,
                          borderColor: colors.accent,
                          borderWidth: day.today ? 0 : StyleSheet.hairlineWidth,
                        },
                      ]}
                    />
                    <View
                      style={[
                        styles.dayBar,
                        {
                          height: Math.max(4, (day.emails / maxDayTotal) * 84),
                          backgroundColor: day.today ? colors.attention : colors.attentionSoft,
                          borderColor: colors.attention,
                          borderWidth: day.today ? 0 : StyleSheet.hairlineWidth,
                        },
                      ]}
                    />
                  </View>
                  <ThemedText variant="caption" strong={day.today} tone={day.today ? 'primary' : 'tertiary'}>
                    {day.label}
                  </ThemedText>
                </View>
              ))}
            </View>
            <View style={styles.legend}>
              <View style={styles.legendItem}>
                <View style={[styles.dot, { backgroundColor: colors.accent }]} />
                <ThemedText variant="caption" tone="secondary">
                  Applied
                </ThemedText>
              </View>
              <View style={styles.legendItem}>
                <View style={[styles.dot, { backgroundColor: colors.attention }]} />
                <ThemedText variant="caption" tone="secondary">
                  Emails
                </ThemedText>
              </View>
            </View>
          </Panel>
        </View>

        <HairlineGroup title="All time">
          <HairlineRow title="Jobs found" value={String(allTime.jobs_found)} tnum />
          <HairlineRow title="Applications" value={String(allTime.applications)} tnum />
          <HairlineRow title="Emails sent" value={String(allTime.emails_sent)} tnum />
          <HairlineRow title="HR contacts" value={String(allTime.hr_contacts)} tnum />
          <HairlineRow
            title="Emails that failed"
            value={String(allTime.emails_failed)}
            tnum
          />
        </HairlineGroup>

        <View style={styles.section}>
          <ThemedText variant="title">Funnel</ThemedText>
          <Panel>
            {steps.map((step) => (
              <Bar
                key={step.key}
                label={step.label}
                value={String(analyticsFunnel[step.key])}
                fraction={analyticsFunnel[step.key] / maxFunnel}
              />
            ))}
          </Panel>
          <ThemedText variant="caption" tone="tertiary" tnum>
            {`Updated ${formatRelativeTime(analyticsFunnel.updated_at)}`}
          </ThemedText>
        </View>

        <HairlineGroup
          title="By job site"
          footer={`Phone handoffs: ${conversionReport.phone_handoffs_completed} completed of ${conversionReport.phone_handoffs_opened} opened`}
        >
          {conversionReport.platforms.map((row) => {
            const recommendCopilot = row.platform === 'direct' || (row.attempted >= 3 && row.conversion_pct < 30);
            return (
              <HairlineRow
                key={row.platform}
                title={platformLabel(row.platform)}
                subtitle={
                  liveApi
                    ? `${row.confirmed} applied of ${row.attempted} jobs found`
                    : `${row.confirmed} of ${row.attempted} confirmed, ${row.needs_owner} need you, ${row.failed} failed`
                }
                trailing={
                  recommendCopilot ? (
                    <StatusChip tone="attention" label="Use Copilot" />
                  ) : (
                    <ThemedText variant="caption" strong tnum>
                      {formatPercent(row.conversion_pct)}
                    </ThemedText>
                  )
                }
              />
            );
          })}
        </HairlineGroup>

        <HairlineGroup title="By match">
          {matchBands.map((band) => (
            <HairlineRow
              key={band.label}
              title={band.label}
              subtitle={`${band.applied} applied`}
              value={`${band.jobs} ${band.jobs === 1 ? 'job' : 'jobs'}`}
              tnum
            />
          ))}
        </HairlineGroup>

        {waitingTopJobs.length > 0 ? (
          <HairlineGroup title="Best jobs waiting">
            {waitingTopJobs.map((job) => (
              <HairlineRow
                key={job.id}
                title={job.title}
                subtitle={job.company}
                trailing={<MatchBadge score={job.score} />}
                onPress={job.hasRoute ? () => router.push(asHref(`/(tabs)/jobs/${job.id}`)) : undefined}
              />
            ))}
          </HairlineGroup>
        ) : null}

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

        <ActionButton
          label="Server status"
          icon={Server}
          variant="secondary"
          onPress={() => router.push(asHref('/server-status'))}
        />
      </DataGate>
    </ScreenScroll>
  );
}

function TodayStat({ label, value }: { label: string; value: number }) {
  const { colors } = useTheme();
  return (
    <View
      accessible
      accessibilityLabel={`${label}: ${value}`}
      style={[styles.todayCard, { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle }]}
    >
      <ThemedText variant="title" strong tnum>
        {String(value)}
      </ThemedText>
      <ThemedText variant="caption" tone="secondary" numberOfLines={2}>
        {label}
      </ThemedText>
    </View>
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
        <View style={[styles.fill, { backgroundColor: colors.accent, width: `${Math.min(100, Math.max(0, fraction * 100))}%` }]} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s1 },
  iconBtn: {
    width: layout.minTouchTarget - spacing.s1,
    height: layout.minTouchTarget - spacing.s1,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  todayRow: { flexDirection: 'row', gap: spacing.s1 },
  todayCard: {
    flex: 1,
    padding: spacing.s1 + 4,
    gap: spacing.micro / 2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  weekChart: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-between',
    height: 112,
    gap: spacing.micro,
  },
  dayCol: { flex: 1, alignItems: 'center', gap: spacing.micro },
  dayBars: { flexDirection: 'row', alignItems: 'flex-end', gap: 3, height: 86 },
  dayBar: { width: 8, borderRadius: radius.sm / 2 },
  legend: { flexDirection: 'row', gap: spacing.s2 },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro },
  dot: { width: 8, height: 8, borderRadius: radius.full },
  bar: { gap: spacing.micro },
  barHead: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
  track: { height: spacing.s1, borderRadius: radius.full, overflow: 'hidden' },
  fill: { height: '100%', borderRadius: radius.full },
});
