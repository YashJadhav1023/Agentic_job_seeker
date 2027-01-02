import { router } from 'expo-router';
import {
  Activity,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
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
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { DataAdapterMode, RunSummary } from '@/types';
import { formatClockTime, formatPercent, platformLabel } from '@/utils';

import { ChipRow, DataGate, RUN_STATUS_WORD, useHasData } from './_layout';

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
  } = useStoreSelector(
    (s) => ({
      adapterMode: s.adapterMode,
      setAdapterMode: s.setAdapterMode,
      lastSyncedAt: s.lastSyncedAt,
      paired: s.paired,
      profile: s.profile,
      resumeMeta: s.resumeMeta,
      accountsOverview: s.accountsOverview,
      automationStatus: s.automationStatus,
      setAutopilotStopped: s.setAutopilotStopped,
      todaySummary: s.todaySummary,
      pausedServices: s.pausedServices,
      attentionItems: s.attentionItems,
      pendingReviewCount: s.pendingReviewCount,
      waitingDecisions: s.waitingDecisions,
      unreadRepliesCount: s.unreadRepliesCount,
      runs: s.runs,
      queueSnapshot: s.queueSnapshot,
      applications: s.applications,
      recruiterReplies: s.recruiterReplies,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
      openReceipt: s.openReceipt,
      cancelRun: s.cancelRun,
      connectionMode: s.connectionMode,
    }),
    shallowEqual
  );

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

  const todaySheetOpen = todaySheetTab !== null;

  useEffect(() => {
    if (todaySheetOpen && liveApi) {
      void loadTodayActivity();
    }
  }, [todaySheetOpen, liveApi, loadTodayActivity]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const attention = useMemo(
    () => attentionItems.filter((a) => a.status === 'open').length,
    [attentionItems]
  );
  const decisions = waitingDecisions.unsure_messages.length + waitingDecisions.outage_jobs.length;
  const needs = useMemo(
    () => [
      { title: 'Attention', subtitle: 'Codes & sign-ins', count: attention, icon: ShieldAlert, path: '/attention' },
      { title: 'Review', subtitle: 'Jobs to confirm', count: pendingReviewCount, icon: ClipboardCheck, path: '/(tabs)/home/review' },
      { title: 'Decisions', subtitle: 'Unsure & outages', count: decisions, icon: Scale, path: '/(tabs)/home/decisions' },
      { title: 'Replies', subtitle: 'Recruiter drafts', count: unreadRepliesCount, icon: MessageSquare, path: '/replies' },
    ],
    [attention, pendingReviewCount, decisions, unreadRepliesCount]
  );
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

  const stopRun = useCallback(
    (run: RunSummary) => {
      openReceipt({
        id: `cancel_run:${run.run_id}`,
        title: `Stop ${run.title}`,
        subtitle: 'Remaining items will not run. Anything already sent stays sent.',
        slideLabel: 'Slide to stop run',
        fallbackButtonLabel: 'Stop this run',
        verifiedTitle: 'Run stopped',
        tone: 'danger',
        details: [
          { label: 'Run ID', value: run.run_id, mono: true, selectable: true },
          { label: 'Progress', value: `${run.done}/${run.total}`, tnum: true },
        ],
        onConfirm: async () => {
          void cancelRun(run.run_id);
          return { status: 'verified', title: 'Run stopped', message: 'Confirmed by server response.', ctaLabel: 'Done' };
        },
      });
    },
    [openReceipt, cancelRun]
  );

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
  const modeLabel = automationStatus.dry_run ? 'Practice' : automationStatus.real_actions_allowed ? 'Live' : 'Blocked';
  const rawState = !autoOn ? 'Paused' : activeRun ? 'Running' : automationStatus.state?.trim() || 'Idle';
  const stateLabel = rawState.charAt(0).toUpperCase() + rawState.slice(1);
  const subtitle = !hasData
    ? undefined
    : adapterMode === 'stale'
      ? `Last seen ${formatClockTime(lastSyncedAt)}`
      : `${modeLabel} · ${stateLabel}`;

  const appliedA11y = `Applied today: ${appliedCount}${appliedLimit === null ? '' : ` of ${appliedLimit}`}. Tap to view list.`;
  const emailsA11y = `Emails today: ${emailsCount}${emailLimit === null ? '' : ` of ${emailLimit}`}. Tap to view list.`;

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
              onPress={() => router.push(asHref('/server-status'))}
              hitSlop={spacing.micro}
              style={({ pressed }) => [
                styles.statusBtn,
                {
                  backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated,
                  borderColor: colors.borderSubtle,
                },
              ]}
            >
              <Server size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
            </Pressable>
          }
        >
          {hasData ? (
            <View style={styles.heroRow}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={appliedA11y}
                onPress={() => setTodaySheetTab('applied')}
                style={({ pressed }) => [styles.ringTap, pressed && styles.pressedFade]}
              >
                <QuotaRing
                  size={80}
                  label="Applied"
                  value={appliedCount}
                  limit={appliedLimit}
                />
              </Pressable>
              <View style={styles.metricGrid}>
                <View style={styles.metricLine}>
                  <MiniMetric
                    label="Match %"
                    value={formatPercent(todaySummary.avg_match_score)}
                    onPress={() => router.push(asHref('/(tabs)/home/analytics'))}
                  />
                  <MiniMetric
                    label="Strong"
                    value={String(todaySummary.strong_matches_today)}
                    onPress={() => router.push(asHref('/(tabs)/jobs'))}
                  />
                </View>
                <View style={styles.metricLine}>
                  <MiniMetric
                    label="Emails"
                    value={String(emailsCount)}
                    accessibilityLabel={emailsA11y}
                    onPress={() => setTodaySheetTab('emails')}
                  />
                  <MiniMetric
                    label="Replies"
                    value={String(todaySummary.replies_today)}
                    onPress={() => router.push(asHref('/replies'))}
                  />
                </View>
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
          <HairlineGroup title="First steps" footer="Finish these once to start matching jobs.">
            <HairlineRow
              icon={paired ? CheckCircle2 : Server}
              title={paired ? 'Hub connected' : 'Connect your hub'}
              subtitle={paired ? 'Ready to sync' : 'Server address and token'}
              onPress={paired ? undefined : () => router.push(asHref('/(auth)/pair'))}
            />
            <HairlineRow
              icon={hasResume ? CheckCircle2 : FileText}
              title={hasResume ? resumeMeta.filename : 'Add your resume'}
              subtitle={hasResume ? 'Saved on server' : 'Upload a PDF to match skills'}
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

        {!activeRun ? (
          <View
            style={[
              styles.idleBar,
              {
                backgroundColor: colors.surfacePanel,
                borderColor: colors.borderSubtle,
                borderTopColor: colors.specularTop,
              },
            ]}
          >
            <ThemedText variant="caption" strong tone="secondary" numberOfLines={1} style={styles.idleLabel}>
              Nothing running
            </ThemedText>
            <View style={styles.idleActions}>
              <ActionButton
                label="Find jobs"
                icon={Search}
                dense
                onPress={() => router.push(asHref('/(tabs)/search'))}
              />
              <ActionButton
                label="Alarms"
                icon={CalendarClock}
                variant="secondary"
                dense
                onPress={() => router.push(asHref('/(tabs)/runs?view=alarms'))}
              />
            </View>
          </View>
        ) : null}

        {hasData ? (
          <View
            accessibilityLabel="Workflow steps"
            style={[
              styles.flowStrip,
              {
                backgroundColor: colors.surfacePanel,
                borderColor: colors.borderSubtle,
                borderTopColor: colors.specularTop,
              },
            ]}
          >
            <FlowStep label="1 Search" onPress={() => router.push(asHref('/(tabs)/search'))} />
            <ChevronRight size={14} strokeWidth={1.75} color={colors.inkTertiary} />
            <FlowStep label="2 Jobs" onPress={() => router.push(asHref('/(tabs)/jobs'))} />
            <ChevronRight size={14} strokeWidth={1.75} color={colors.inkTertiary} />
            <FlowStep label="3 Replies" onPress={() => router.push(asHref('/replies'))} />
          </View>
        ) : null}

        {pausedServices.length > 0 ? (
          <HairlineGroup title="Paused services">
            {pausedServices.map((service) => (
              <HairlineRow
                key={service.service}
                icon={PauseCircle}
                title={service.label}
                subtitle={
                  service.open_until
                    ? `${service.reason} Resumes ${formatClockTime(service.open_until)}`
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
            <View style={[styles.iconWell, { backgroundColor: colors.canvasSunken }]}>
              <CalendarClock size={layout.iconSm} strokeWidth={1.75} color={autoOn ? colors.accent : colors.inkTertiary} />
            </View>
            <View style={styles.flex}>
              <ThemedText strong>Automatic mode</ThemedText>
              <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
                {autoOn ? 'Scheduled runs enabled' : 'Paused · tap to resume'}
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
                ? 'Safety rules · Practice'
                : automationStatus.real_actions_allowed
                  ? 'Safety rules · Live'
                  : 'Safety rules · Blocked'
            }
            subtitle={
              automationStatus.dry_run
                ? 'Nothing is sent'
                : automationStatus.real_actions_allowed
                  ? 'Applications and emails send for real'
                  : 'Update rules before live runs'
            }
            onPress={() => router.push(asHref('/(tabs)/profile/rules'))}
          />
        </HairlineGroup>

        <HairlineGroup title="Recent runs">
          {runs.length === 0 ? (
            <HairlineRow title="No runs yet" subtitle="Searches and applies show here." />
          ) : (
            runs.slice(0, 3).map((run) => {
              const showStop = run.status === 'running' && run.can_stop;
              return (
                <HairlineRow
                  key={run.run_id}
                  icon={run.status === 'running' ? Play : Activity}
                  title={run.title}
                  subtitle={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' · Practice' : ''}`}
                  trailing={
                    <View style={styles.runTrailing}>
                      <ThemedText variant="caption" tone="secondary" tnum>
                        {`${run.done}/${run.total}`}
                      </ThemedText>
                      {showStop ? (
                        <Pressable
                          accessibilityRole="button"
                          accessibilityLabel={`Stop ${run.title}`}
                          hitSlop={spacing.s1}
                          onPress={() => stopRun(run)}
                          style={({ pressed }) => [
                            styles.stopLink,
                            { backgroundColor: pressed ? colors.dangerSoft : 'transparent' },
                          ]}
                        >
                          <Square size={12} strokeWidth={2} color={colors.dangerInk} />
                          <ThemedText variant="caption" strong color={colors.dangerInk}>
                            Stop
                          </ThemedText>
                        </Pressable>
                      ) : null}
                      <ChevronRight size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
                    </View>
                  }
                  onPress={() => router.push(runDetailHref(run.run_id))}
                />
              );
            })
          )}
        </HairlineGroup>

        <View style={styles.quickRow}>
          <ActionButton
            label="Runs"
            icon={Activity}
            variant="secondary"
            dense
            onPress={() => router.push(asHref('/(tabs)/runs'))}
            style={styles.flex}
          />
          <ActionButton
            label="Analytics"
            icon={BarChart3}
            variant="secondary"
            dense
            onPress={() => router.push(asHref('/(tabs)/home/analytics'))}
            style={styles.flex}
          />
          <ActionButton
            label="Status"
            icon={Server}
            variant="secondary"
            dense
            onPress={() => router.push(asHref('/server-status'))}
            style={styles.flex}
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
            dense
            onPress={() => setTodaySheetTab('applied')}
            style={styles.flex}
          />
          <ActionButton
            label={`Emails (${emailRows.length})`}
            variant={todaySheetTab === 'emails' ? 'primary' : 'secondary'}
            dense
            onPress={() => setTodaySheetTab('emails')}
            style={styles.flex}
          />
        </View>

        {todaySheetTab === 'applied' ? (
          <ActionButton
            label="Change the daily limit"
            variant="quiet"
            dense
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

function FlowStep({ label, onPress }: { label: string; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={spacing.micro}
      onPress={onPress}
      style={({ pressed }) => [
        styles.flowStep,
        { backgroundColor: pressed ? colors.surfacePressed : 'transparent' },
      ]}
    >
      <ThemedText variant="caption" strong color={colors.accentInk} numberOfLines={1}>
        {label}
      </ThemedText>
    </Pressable>
  );
}

function MiniMetric({
  label,
  value,
  accessibilityLabel,
  onPress,
}: {
  label: string;
  value: string;
  accessibilityLabel?: string;
  onPress: () => void;
}) {
  const { colors } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? `${label}: ${value}`}
      onPress={onPress}
      style={({ pressed }) => [
        styles.metricTile,
        {
          backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated,
          borderColor: colors.borderSubtle,
          borderTopColor: colors.specularTop,
        },
      ]}
    >
      <ThemedText variant="title" strong tnum numberOfLines={1}>
        {value}
      </ThemedText>
      <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
        {label}
      </ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  heroRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  ringTap: { borderRadius: radius.lg },
  pressedFade: { opacity: 0.78 },
  metricGrid: { flex: 1, minWidth: 0, gap: spacing.s1 },
  metricLine: { flexDirection: 'row', gap: spacing.s1 },
  metricTile: {
    flex: 1,
    minWidth: 0,
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    justifyContent: 'center',
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  statusBtn: {
    width: layout.pillVisualHeight,
    height: layout.pillVisualHeight,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
    alignItems: 'center',
    justifyContent: 'center',
  },
  idleBar: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  idleLabel: { flexShrink: 1 },
  idleActions: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  flowStrip: {
    minHeight: layout.pillVisualHeight,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  flowStep: {
    flex: 1,
    minHeight: layout.pillVisualHeight - spacing.s1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  switchRow: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingVertical: spacing.micro,
    paddingStart: spacing.micro,
    paddingEnd: spacing.s1,
  },
  iconWell: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  runTrailing: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  stopLink: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  quickRow: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1, minWidth: 0 },
  devSwitch: { gap: spacing.s1 },
  sheetHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  sheetTabs: { flexDirection: 'row', gap: spacing.s1 },
});
