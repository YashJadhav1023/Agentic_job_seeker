import { router } from 'expo-router';
import {
  Activity,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  LogIn,
  Mail,
  MessageSquare,
  PauseCircle,
  Play,
  RefreshCw,
  Scale,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
  Square,
} from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Linking, Pressable, RefreshControl, StyleSheet, Switch, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  QuotaRing,
  RecessedBottomSheet,
  runDetailHref,
  ScreenScroll,
  ShimmerSkeleton,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { DataAdapterMode } from '@/types';
import { formatClockTime, formatPercent, platformLabel } from '@/utils';

import { ChipRow, DataGate, Panel, RUN_STATUS_WORD, useHasData } from './_layout';

const STATES: ReadonlyArray<{ value: DataAdapterMode; label: string }> = [
  { value: 'content', label: 'Content' },
  { value: 'loading', label: 'Loading' },
  { value: 'empty', label: 'Empty' },
  { value: 'stale', label: 'Stale' },
  { value: 'error', label: 'Error' },
];

type TodayTab = 'applied' | 'emails';

interface TodayActivityItem {
  id: string;
  title: string;
  subtitle: string;
  time: string;
  url?: string;
}

function greetingFor(fullName: string, paired: boolean): string {
  if (!paired) return 'Welcome';
  const trimmed = fullName.trim();
  if (!trimmed || trimmed.toLowerCase() === 'your name') return 'Hi there';
  const first = trimmed.split(/\s+/)[0] ?? '';
  return first ? `Hi ${first}` : 'Hi there';
}

function asRecords(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)
    : [];
}

function textOf(value: unknown, fallback = ''): string {
  return typeof value === 'string' && value.trim() ? value.trim() : fallback;
}

function safeWebUrl(raw: string | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!/^https?:\/\//i.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export default function HomeScreen() {
  const { colors } = useTheme();
  const {
    adapterMode,
    setAdapterMode,
    lastSyncedAt,
    paired,
    profile,
    resumeMeta,
    accountsOverview,
    automationStatus,
    setAutopilotStopped,
    todaySummary,
    pausedServices,
    attentionItems,
    pendingReviewCount,
    waitingDecisions,
    unreadRepliesCount,
    runs,
    queueSnapshot,
    applications,
    recruiterReplies,
    liveApi,
    syncNow,
    openReceipt,
    cancelRun,
    connectionMode,
  } = useAppStore();

  const hasData = useHasData();
  const [refreshing, setRefreshing] = useState(false);
  const [todaySheetTab, setTodaySheetTab] = useState<TodayTab | null>(null);
  const [liveTodayPayload, setLiveTodayPayload] = useState<Record<string, unknown> | null>(null);
  const [todayLoading, setTodayLoading] = useState(false);
  const [todayError, setTodayError] = useState<string | null>(null);
  const [togglingAuto, setTogglingAuto] = useState(false);

  const loadTodayActivity = useCallback(async () => {
    if (!liveApi) {
      setLiveTodayPayload(null);
      setTodayError(null);
      return;
    }
    setTodayLoading(true);
    setTodayError(null);
    try {
      const data = await liveApi.today();
      setLiveTodayPayload(data);
    } catch (error) {
      setTodayError(error instanceof Error ? error.message : 'Today’s list did not load.');
    } finally {
      setTodayLoading(false);
    }
  }, [liveApi]);

  useEffect(() => {
    if (todaySheetTab !== null && liveApi) {
      void loadTodayActivity();
    }
  }, [todaySheetTab, liveApi, loadTodayActivity]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const attention = attentionItems.filter((a) => a.status === 'open').length;
  const decisions = waitingDecisions.unsure_messages.length + waitingDecisions.outage_jobs.length;
  const needs = [
    { title: 'Attention', subtitle: 'Codes, sign-ins and human checks', count: attention, icon: ShieldAlert, path: '/attention' },
    { title: 'Review', subtitle: 'Jobs to confirm or unblock', count: pendingReviewCount, icon: ClipboardCheck, path: '/(tabs)/home/review' },
    { title: 'Decisions', subtitle: 'Unsure messages and outage jobs', count: decisions, icon: Scale, path: '/(tabs)/home/decisions' },
    { title: 'Replies', subtitle: 'Recruiter drafts to check', count: unreadRepliesCount, icon: MessageSquare, path: '/(tabs)/jobs/replies' },
  ];
  const totalNeeds = needs.reduce((sum, item) => sum + item.count, 0);

  const hasResume = Boolean(resumeMeta.filename);
  const linkedSites = (['linkedin', 'naukri', 'indeed'] as const).filter((k) => accountsOverview.platforms[k]);
  const setupIncomplete = !paired || (!hasResume && connectionMode === 'live') || (linkedSites.length === 0 && connectionMode === 'live');
  const activeRun = queueSnapshot.running[0] ?? queueSnapshot.queued[0] ?? null;

  const autoOn = !automationStatus.autopilot_stopped;
  const handleAutopilotToggle = (nextOn: boolean) => {
    if (togglingAuto) return;
    if (!nextOn) {
      Alert.alert(
        'Stop automatic mode?',
        'Scheduled runs and automatic applying pause right away until you turn it back on. Anything already sent stays sent.',
        [
          { text: 'Keep on', style: 'cancel' },
          {
            text: 'Stop automatic mode',
            style: 'destructive',
            onPress: () => {
              setTogglingAuto(true);
              Promise.resolve(setAutopilotStopped(true)).finally(() => setTogglingAuto(false));
            },
          },
        ]
      );
      return;
    }
    setTogglingAuto(true);
    Promise.resolve(setAutopilotStopped(false)).finally(() => setTogglingAuto(false));
  };

  const stopActiveRun = () => {
    if (!activeRun) return;
    openReceipt({
      id: `cancel_run:${activeRun.run_id}`,
      title: `Stop ${activeRun.title}`,
      subtitle: 'Remaining items will not run. Anything already sent stays sent.',
      slideLabel: 'Slide to stop run',
      fallbackButtonLabel: 'Stop this run',
      verifiedTitle: 'Run stopped',
      tone: 'danger',
      details: [
        { label: 'Run ID', value: activeRun.run_id, mono: true, selectable: true },
        { label: 'Progress', value: `${activeRun.done}/${activeRun.total}`, tnum: true },
      ],
      onConfirm: async () => {
        void cancelRun(activeRun.run_id);
        return { status: 'verified', title: 'Run stopped', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });
  };

  const appliedRows = useMemo<TodayActivityItem[]>(() => {
    if (liveApi && liveTodayPayload) {
      return asRecords(liveTodayPayload.applications).map((row, idx) => {
        const safeUrl = safeWebUrl(textOf(row.url)) ?? undefined;
        return {
          id: `live-app-${idx}-${textOf(row.title)}`,
          title: textOf(row.title, 'Untitled role'),
          subtitle: [textOf(row.company), textOf(row.platform)].filter(Boolean).join(' · '),
          time: row.at ? formatClockTime(String(row.at)) : '',
          url: safeUrl,
        };
      });
    }
    const todayPrefix = new Date().toISOString().slice(0, 10);
    return applications
      .filter((a) => (a.state === 'applied' || a.state === 'already_applied') && a.updated_at.startsWith(todayPrefix))
      .map((a) => ({
        id: `demo-app-${a.id}`,
        title: a.job_title,
        subtitle: `${a.company} · ${platformLabel(a.platform)}`,
        time: formatClockTime(a.updated_at),
      }));
  }, [liveApi, liveTodayPayload, applications]);

  const emailRows = useMemo<TodayActivityItem[]>(() => {
    if (liveApi && liveTodayPayload) {
      return asRecords(liveTodayPayload.emails_sent).map((row, idx) => ({
        id: `live-email-${idx}-${textOf(row.to_email)}`,
        title: textOf(row.subject, '(no subject)'),
        subtitle: textOf(row.to_email, textOf(row.domain)),
        time: row.sent_at ? formatClockTime(String(row.sent_at)) : '',
      }));
    }
    return recruiterReplies
      .filter((r) => r.status === 'sent')
      .map((r) => ({
        id: `demo-email-${r.id}`,
        title: r.subject,
        subtitle: `${r.from_email} · ${r.company}`,
        time: formatClockTime(r.received_at),
      }));
  }, [liveApi, liveTodayPayload, recruiterReplies]);

  const { applications_today: appliedCount, applications_limit: appliedLimit, emails_today: emailsCount, emails_limit: emailLimit } =
    todaySummary;

  const greeting = greetingFor(profile.full_name, paired);
  const subtitle = !hasData
    ? undefined
    : adapterMode === 'stale'
      ? `Last seen ${formatClockTime(lastSyncedAt)}`
      : `${automationStatus.dry_run ? 'Practice mode' : automationStatus.real_actions_allowed ? 'Live sending on' : 'Sending blocked'} · ${autoOn ? automationStatus.state : 'Paused'}`;

  return (
    <ScreenScroll
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
      }
      header={
        <HeroHeader
          title={greeting}
          subtitle={subtitle}
          trailing={
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Server status"
              onPress={() => router.push(asHref('/(tabs)/home/status'))}
              hitSlop={spacing.s1}
              style={[styles.statusBtn, { backgroundColor: colors.surfaceElevated }]}
            >
              <Server size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
            </Pressable>
          }
        >
          {hasData ? (
            <View style={styles.hero}>
              <QuotaRing
                label="Applications today"
                value={appliedCount}
                limit={appliedLimit}
              />
              <View style={styles.telemetry}>
                <Metric label="Average match" value={formatPercent(todaySummary.avg_match_score)} large />
                <Metric label="Strong matches" value={String(todaySummary.strong_matches_today)} />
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
        {setupIncomplete ? (
          <HairlineGroup title="First steps" footer="Finish these once so NextRole can find and match jobs for you.">
            <HairlineRow
              icon={paired ? CheckCircle2 : Server}
              title={paired ? 'Hub connected' : 'Connect your hub'}
              subtitle={paired ? 'Ready to sync' : 'Enter your server address and token'}
              onPress={paired ? undefined : () => router.push(asHref('/(auth)/pair'))}
            />
            <HairlineRow
              icon={hasResume ? CheckCircle2 : FileText}
              title={hasResume ? resumeMeta.filename : 'Add your resume'}
              subtitle={hasResume ? 'Saved on your server' : 'Upload a PDF so jobs match your skills'}
              onPress={() => router.push(asHref('/(tabs)/profile/resume'))}
            />
            <HairlineRow
              icon={linkedSites.length > 0 ? CheckCircle2 : LogIn}
              title={linkedSites.length > 0 ? `Signed in: ${linkedSites.join(', ')}` : 'Sign in to a job site'}
              subtitle="LinkedIn, Naukri or Indeed"
              onPress={() => router.push(asHref('/(tabs)/profile/accounts'))}
            />
          </HairlineGroup>
        ) : null}

        {hasData ? (
          <View style={styles.todayPair}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Applied today: ${appliedCount}. Tap to view list.`}
              onPress={() => setTodaySheetTab('applied')}
              style={({ pressed }) => [
                styles.todayTile,
                {
                  backgroundColor: pressed ? colors.surfacePressed : colors.surfacePanel,
                  borderColor: colors.borderSubtle,
                },
              ]}
            >
              <ThemedText variant="display" strong tnum>
                {String(appliedCount)}
              </ThemedText>
              <ThemedText variant="caption" tone="secondary">
                {appliedLimit === null ? 'Applied today' : `Applied today · of ${appliedLimit}`}
              </ThemedText>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Emails today: ${emailsCount}. Tap to view list.`}
              onPress={() => setTodaySheetTab('emails')}
              style={({ pressed }) => [
                styles.todayTile,
                {
                  backgroundColor: pressed ? colors.surfacePressed : colors.surfacePanel,
                  borderColor: colors.borderSubtle,
                },
              ]}
            >
              <ThemedText variant="display" strong tnum>
                {String(emailsCount)}
              </ThemedText>
              <ThemedText variant="caption" tone="secondary">
                {emailLimit === null ? 'Emails today' : `Emails today · of ${emailLimit}`}
              </ThemedText>
            </Pressable>
          </View>
        ) : null}

        {activeRun ? (
          <Panel>
            <View style={styles.runHead}>
              <View style={styles.flex}>
                <StatusChip
                  tone={activeRun.dry_run ? 'neutral' : 'accent'}
                  label={activeRun.status === 'queued' ? 'Queued' : activeRun.dry_run ? 'Running (practice)' : 'Running now'}
                />
                <ThemedText variant="title">{activeRun.title}</ThemedText>
                <ThemedText variant="caption" tone="secondary" tnum>
                  {`${activeRun.done}/${activeRun.total} · Updated ${formatClockTime(activeRun.updated_at)}`}
                </ThemedText>
              </View>
            </View>
            <View style={styles.rowActions}>
              <ActionButton
                label="View run"
                variant="secondary"
                onPress={() => router.push(runDetailHref(activeRun.run_id))}
                style={styles.flex}
              />
              {activeRun.can_stop ? (
                <ActionButton label="Stop" icon={Square} variant="danger" onPress={stopActiveRun} />
              ) : null}
            </View>
          </Panel>
        ) : (
          <Panel>
            <ThemedText variant="title">Nothing is running</ThemedText>
            <ThemedText variant="caption" tone="secondary">
              Search boards for fresh matches or inspect your scheduled runs.
            </ThemedText>
            <View style={styles.rowActions}>
              <ActionButton
                label="Find jobs"
                icon={Search}
                onPress={() => router.push(asHref('/(tabs)/search'))}
                style={styles.flex}
              />
              <ActionButton
                label="Start times"
                icon={CalendarClock}
                variant="secondary"
                onPress={() => router.push(asHref('/(tabs)/runs?view=alarms'))}
              />
            </View>
          </Panel>
        )}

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

        <HairlineGroup title={totalNeeds > 0 ? `Needs you (${totalNeeds})` : 'Nothing needs you'}>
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

        <HairlineGroup title="Automation">
          <Pressable
            accessibilityRole="switch"
            accessibilityState={{ checked: autoOn, disabled: togglingAuto }}
            accessibilityLabel="Automatic mode"
            disabled={togglingAuto}
            onPress={() => handleAutopilotToggle(!autoOn)}
            style={styles.switchRow}
          >
            <CalendarClock size={layout.iconSm} strokeWidth={1.75} color={autoOn ? colors.accent : colors.inkTertiary} />
            <View style={styles.flex}>
              <ThemedText strong>Automatic mode</ThemedText>
              <ThemedText variant="caption" tone="secondary">
                {autoOn ? 'Scheduled runs can start by themselves.' : 'Paused. Tap to turn back on.'}
              </ThemedText>
            </View>
            <Switch
              value={autoOn}
              disabled={togglingAuto}
              onValueChange={handleAutopilotToggle}
              importantForAccessibility="no-hide-descendants"
              trackColor={{ false: colors.borderStrong, true: colors.accent }}
              thumbColor={colors.surface}
            />
          </Pressable>
          <HairlineRow
            icon={ShieldCheck}
            title={
              automationStatus.dry_run
                ? 'Practice mode'
                : automationStatus.real_actions_allowed
                  ? 'Sending for real'
                  : 'Real sending blocked'
            }
            subtitle={
              automationStatus.dry_run
                ? 'Nothing is sent. Tap to adjust safety rules.'
                : automationStatus.real_actions_allowed
                  ? 'Applications and emails really go out.'
                  : 'Update safety settings before live runs.'
            }
            onPress={() => router.push(asHref('/(tabs)/profile/rules'))}
          />
        </HairlineGroup>

        <HairlineGroup title="Recent runs">
          {runs.length === 0 ? (
            <HairlineRow title="No runs yet" subtitle="Searches and applies show here." />
          ) : (
            runs.slice(0, 3).map((run) => (
              <HairlineRow
                key={run.run_id}
                icon={run.status === 'running' ? Play : Activity}
                title={run.title}
                subtitle={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' in practice' : ''}`}
                value={`${run.done}/${run.total}`}
                tnum
                onPress={() => router.push(runDetailHref(run.run_id))}
              />
            ))
          )}
        </HairlineGroup>

        <View style={styles.links}>
          <ActionButton
            label="All runs"
            icon={Activity}
            variant="secondary"
            onPress={() => router.push(asHref('/(tabs)/runs'))}
          />
          <ActionButton
            label="Analytics"
            icon={BarChart3}
            variant="secondary"
            onPress={() => router.push(asHref('/(tabs)/home/analytics'))}
          />
          <ActionButton
            label="Server status"
            icon={Server}
            variant="secondary"
            onPress={() => router.push(asHref('/(tabs)/home/status'))}
          />
        </View>
      </DataGate>

      <RecessedBottomSheet
        visible={todaySheetTab !== null}
        onClose={() => setTodaySheetTab(null)}
        snapPoints={['72%']}
      >
        <View style={styles.sheetHead}>
          <ThemedText variant="title" style={styles.flex}>
            Today
          </ThemedText>
          {liveApi ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Refresh today list"
              onPress={() => void loadTodayActivity()}
              hitSlop={spacing.s1}
            >
              <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
            </Pressable>
          ) : null}
        </View>

        <View style={styles.sheetTabs}>
          <ActionButton
            label={`Applied (${appliedRows.length})`}
            variant={todaySheetTab === 'applied' ? 'primary' : 'secondary'}
            onPress={() => setTodaySheetTab('applied')}
            style={styles.flex}
          />
          <ActionButton
            label={`Emails (${emailRows.length})`}
            variant={todaySheetTab === 'emails' ? 'primary' : 'secondary'}
            onPress={() => setTodaySheetTab('emails')}
            style={styles.flex}
          />
        </View>

        {todaySheetTab === 'applied' ? (
          <ActionButton
            label="Change the daily limit"
            variant="quiet"
            onPress={() => {
              setTodaySheetTab(null);
              router.push(asHref('/(tabs)/profile/editor'));
            }}
          />
        ) : null}

        {todayLoading ? (
          <ShimmerSkeleton preset="list" />
        ) : todayError ? (
          <StateView
            state="error"
            title="Today’s list did not load"
            message={todayError}
            actionLabel="Try again"
            onAction={() => void loadTodayActivity()}
          />
        ) : (todaySheetTab === 'applied' ? appliedRows : emailRows).length === 0 ? (
          <StateView
            state="empty"
            title={todaySheetTab === 'applied' ? 'No applications yet today' : 'No emails sent yet today'}
            message={
              todaySheetTab === 'applied'
                ? 'Each one shows up here once it is confirmed.'
                : 'Recruiter emails show up here once sent.'
            }
            actionLabel="Close"
            onAction={() => setTodaySheetTab(null)}
          />
        ) : (
          <HairlineGroup>
            {(todaySheetTab === 'applied' ? appliedRows : emailRows).map((item) => (
              <HairlineRow
                key={item.id}
                icon={todaySheetTab === 'applied' ? ClipboardCheck : Mail}
                title={item.title}
                subtitle={item.subtitle}
                value={item.time}
                tnum
                onPress={
                  item.url
                    ? () => {
                        const target = safeWebUrl(item.url);
                        if (target) void Linking.openURL(target).catch(() => {});
                      }
                    : undefined
                }
              />
            ))}
          </HairlineGroup>
        )}
      </RecessedBottomSheet>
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
  statusBtn: {
    width: layout.minTouchTarget - spacing.s1,
    height: layout.minTouchTarget - spacing.s1,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  todayPair: { flexDirection: 'row', gap: spacing.s1 + 2 },
  todayTile: {
    flex: 1,
    minHeight: spacing.s8 + spacing.s2,
    padding: spacing.s2,
    justifyContent: 'center',
    gap: spacing.micro,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  runHead: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  rowActions: { flexDirection: 'row', gap: spacing.s1 },
  switchRow: {
    minHeight: layout.minTouchTarget + spacing.s1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1 + 2,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
  },
  flex: { flex: 1, gap: spacing.micro / 2 },
  devSwitch: { gap: spacing.s1 },
  links: { gap: spacing.s1 },
  sheetHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  sheetTabs: { flexDirection: 'row', gap: spacing.s1 },
});
