import { FlashList } from '@shopify/flash-list';
import { router, useLocalSearchParams } from 'expo-router';
import {
  AlertTriangle,
  CalendarClock,
  Clock,
  Pencil,
  Play,
  Plus,
  Square,
  Trash2,
} from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Pressable, RefreshControl, StyleSheet, Switch, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  RecessedBottomSheet,
  runDetailHref,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { Alarm, AlarmDay, AlarmTask, RunSummary } from '@/types';
import { formatClockTime, formatRelativeTime, generateIdempotencyKey } from '@/utils';

import { Chips, Field, ToggleRow, verified } from '../agent/_layout';
import { DataGate, Panel, RUN_STATUS_WORD, useGutter, useHasData } from '../home/_layout';

type TabMode = 'history' | 'alarms';

const DAYS: AlarmDay[] = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const DAY_LABEL: Record<AlarmDay, string> = {
  mon: 'Mon',
  tue: 'Tue',
  wed: 'Wed',
  thu: 'Thu',
  fri: 'Fri',
  sat: 'Sat',
  sun: 'Sun',
};

const TASKS: AlarmTask[] = [
  'find_emails',
  'send_emails',
  'bulk_email',
  'linkedin_apply',
  'naukri_apply',
  'scan_posts',
  'global_search',
  'autopilot',
  'all',
];

interface AlarmPreset {
  id: string;
  label: string;
  title: string;
  description: string;
  tasks: AlarmTask[];
}

const PRESETS: AlarmPreset[] = [
  {
    id: 'discovery',
    label: 'Discovery-only',
    title: 'Find jobs and contacts',
    description: 'Finds HR emails and searches boards. Practice mode by default.',
    tasks: ['find_emails', 'global_search'],
  },
  {
    id: 'apply_backlog',
    label: 'Apply-backlog',
    title: 'Try saved jobs',
    description: 'Steps through LinkedIn and Naukri backlog. Practice mode by default.',
    tasks: ['linkedin_apply', 'naukri_apply'],
  },
  {
    id: 'hiring_posts_scan',
    label: 'Hiring-posts-scan',
    title: 'Check hiring posts',
    description: 'Scans public hiring posts for direct recruiter leads.',
    tasks: ['scan_posts'],
  },
];

const words = (value: string) => value.replace(/_/g, ' ');
const dayText = (days: AlarmDay[]) => (days.length === 0 ? 'Every day' : days.map((d) => DAY_LABEL[d]).join(', '));

function parseMinutes(hhmm: string): number | null {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(hhmm.trim());
  if (!match) return null;
  return Number(match[1]) * 60 + Number(match[2]);
}

function formatAlarm12h(hhmm: string): string {
  const mins = parseMinutes(hhmm);
  if (mins === null) return hhmm;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  const hour = h % 12 === 0 ? 12 : h % 12;
  return `${hour}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`;
}

function findAlarmConflicts(candidate: Alarm, existing: Alarm[], windowMinutes = 30): Array<{ alarm: Alarm; exact: boolean }> {
  const daySet = (a: Alarm) => new Set<AlarmDay>(a.days.length === 0 ? DAYS : a.days);
  const offsets = (a: Alarm, mins: number) =>
    Array.from(daySet(a)).map((d) => DAYS.indexOf(d) * 1440 + mins);
  const near = (xs: number[], ys: number[]) => {
    const week = 7 * 1440;
    return xs.some((x) =>
      ys.some((y) => {
        const diff = Math.abs(x - y);
        return diff < week && (diff <= windowMinutes || week - diff <= windowMinutes);
      })
    );
  };

  const cMin = parseMinutes(candidate.time);
  if (cMin === null) return [];
  const cDays = daySet(candidate);
  const cTasks = new Set(candidate.tasks);
  const out: Array<{ alarm: Alarm; exact: boolean }> = [];

  for (const e of existing) {
    if (e.id === candidate.id) continue;
    const eMin = parseMinutes(e.time);
    if (eMin === null) continue;
    const eDays = daySet(e);
    const sharedDays = Array.from(cDays).filter((d) => eDays.has(d));
    const sameTime = cMin === eMin && sharedDays.length > 0;
    const sharedTask = e.tasks.some((t) => cTasks.has(t));
    const close = sharedTask && near(offsets(candidate, cMin), offsets(e, eMin));
    if (!sameTime && !close) continue;
    const eTasks = new Set(e.tasks);
    const exact =
      sameTime &&
      cDays.size === eDays.size &&
      sharedDays.length === eDays.size &&
      cTasks.size === eTasks.size &&
      e.tasks.every((t) => cTasks.has(t));
    out.push({ alarm: e, exact });
  }
  return out;
}

const blankAlarm = (preset?: AlarmPreset): Alarm => ({
  id: `alarm-${generateIdempotencyKey().slice(0, 8)}`,
  label: preset?.label ?? '',
  time: '09:30',
  days: [],
  tasks: preset ? [...preset.tasks] : ['global_search'],
  enabled: true,
  dry_run: true,
  auto_apply: false,
  bulk_limit: 10,
});

function formatServerClock(tz: string, nowMs: number): string {
  try {
    return new Intl.DateTimeFormat('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      timeZone: tz,
    }).format(new Date(nowMs));
  } catch {
    return formatClockTime(new Date(nowMs));
  }
}

export default function RunsTabScreen() {
  const { view } = useLocalSearchParams<{ view?: string }>();
  const { colors } = useTheme();
  const {
    runs,
    queueSnapshot,
    alarms,
    schedulerStatus,
    addAlarm,
    deleteAlarm,
    toggleAlarm,
    openReceipt,
    cancelRun,
    liveApi,
    syncNow,
  } = useStoreSelector(
    (s) => ({
      runs: s.runs,
      queueSnapshot: s.queueSnapshot,
      alarms: s.alarms,
      schedulerStatus: s.schedulerStatus,
      addAlarm: s.addAlarm,
      deleteAlarm: s.deleteAlarm,
      toggleAlarm: s.toggleAlarm,
      openReceipt: s.openReceipt,
      cancelRun: s.cancelRun,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );

  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();

  const [tab, setTab] = useState<TabMode>(view === 'alarms' || view === 'schedule' ? 'alarms' : 'history');
  const [refreshing, setRefreshing] = useState(false);
  const [runningKey, setRunningKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState<Alarm | null>(null);
  const [limit, setLimit] = useState('10');
  const [errors, setErrors] = useState<{ label?: string; time?: string; limit?: string; tasks?: string }>({});
  const [clockNow, setClockNow] = useState(() => Date.now());

  useEffect(() => {
    if (view === 'alarms' || view === 'schedule') setTab('alarms');
    else if (view === 'history') setTab('history');
  }, [view]);

  useEffect(() => {
    if (tab !== 'alarms') return;
    setClockNow(Date.now());
    const id = setInterval(() => setClockNow(Date.now()), 15_000);
    return () => clearInterval(id);
  }, [tab]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const queue = useMemo(() => [...queueSnapshot.running, ...queueSnapshot.queued], [queueSnapshot]);
  const history = useMemo(
    () => runs.filter((r) => r.status !== 'running' && r.status !== 'queued'),
    [runs]
  );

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
          return verified('Run stopped', 'Confirmed by server response.');
        },
      });
    },
    [openReceipt, cancelRun]
  );

  const runNow = useCallback(
    (args: Record<string, unknown>, label: string, dryRun: boolean, key: string) => {
      if (runningKey) return;
      const execute = async () => {
        setRunningKey(key);
        setNotice(null);
        try {
          if (!liveApi) {
            setNotice(`Demo mode: queued practice run for “${label}”. Nothing was sent.`);
            return;
          }
          const reply = await liveApi.callTool('alarm_run_now', args);
          const started = Array.isArray((reply as Record<string, unknown>).started)
            ? ((reply as Record<string, unknown>).started as unknown[]).length
            : 0;
          setNotice(
            started > 0
              ? `Started ${started} ${started === 1 ? 'task' : 'tasks'} for “${label}”. Check History for progress.`
              : `Triggered “${label}”. Check History for updates.`
          );
          await syncNow().catch(() => {});
        } catch (err) {
          setNotice(err instanceof Error ? err.message : `Could not start “${label}”.`);
        } finally {
          setRunningKey(null);
        }
      };

      if (dryRun) {
        void execute();
        return;
      }
      Alert.alert(
        'Run for real?',
        `“${label}” will email contacts and apply on your accounts now, within your daily limits.`,
        [
          { text: 'Cancel', style: 'cancel' },
          { text: 'Run live', style: 'destructive', onPress: () => void execute() },
        ]
      );
    },
    [liveApi, runningKey, syncNow]
  );

  const openEditor = (alarm: Alarm) => {
    setErrors({});
    setLimit(String(alarm.bulk_limit));
    setEditing(alarm);
  };

  const patchEditing = (patch: Partial<Alarm>) => setEditing((cur) => (cur ? { ...cur, ...patch } : cur));

  const liveReceipt = (alarm: Alarm, commit: () => void) =>
    openReceipt({
      id: `alarm-set-${alarm.id}`,
      title: `Save live alarm ${alarm.label}`,
      subtitle: 'This alarm will send and apply for real on its schedule.',
      slideLabel: 'Slide to save live alarm',
      fallbackButtonLabel: 'Confirm: save live alarm',
      verifiedTitle: 'Alarm saved',
      tone: 'attention',
      details: [
        { label: 'Alarm', value: alarm.label },
        { label: 'Server-local time', value: alarm.time, tnum: true },
        { label: 'Days', value: dayText(alarm.days) },
        { label: 'Tasks', value: alarm.tasks.map(words).join(', ') },
        { label: 'Action cap', value: String(alarm.bulk_limit), tnum: true },
      ],
      payload: { alarm },
      warningNote: 'Live sends enabled.',
      onConfirm: async () => {
        commit();
        return verified('Alarm saved', `${alarm.label} runs at ${alarm.time}.`);
      },
    });

  const saveEditing = () => {
    if (!editing) return;
    const bulk = Number(limit);
    const next = {
      label: editing.label.trim() ? undefined : 'Name this alarm.',
      time: /^([01]\d|2[0-3]):[0-5]\d$/.test(editing.time) ? undefined : 'Use 24-hour HH:MM.',
      limit: Number.isInteger(bulk) && bulk >= 1 && bulk <= 100 ? undefined : 'Use a whole number from 1 to 100.',
      tasks: editing.tasks.length ? undefined : 'Pick at least one task.',
    };
    setErrors(next);
    if (next.label || next.time || next.limit || next.tasks) return;
    const alarm = { ...editing, label: editing.label.trim(), bulk_limit: bulk };
    const commit = () => {
      if (!liveApi) deleteAlarm(alarm.id);
      addAlarm(alarm);
    };
    setEditing(null);
    if (alarm.dry_run) commit();
    else liveReceipt(alarm, commit);
  };

  const removeAlarm = (alarm: Alarm) =>
    openReceipt({
      id: `alarm-delete-${alarm.id}`,
      title: `Delete alarm ${alarm.label}`,
      subtitle: 'The schedule is removed permanently.',
      slideLabel: 'Slide to delete alarm',
      fallbackButtonLabel: 'Confirm: delete alarm',
      verifiedTitle: 'Alarm deleted',
      tone: 'danger',
      details: [
        { label: 'Alarm', value: alarm.label },
        { label: 'Time', value: alarm.time, tnum: true },
      ],
      onConfirm: async () => {
        deleteAlarm(alarm.id);
        return verified('Alarm deleted', `${alarm.label} will not run again.`);
      },
    });

  const editingConflicts = useMemo(
    () => (editing ? findAlarmConflicts(editing, alarms) : []),
    [editing, alarms]
  );

  const serverClock = formatServerClock(schedulerStatus.server_timezone, clockNow);

  const renderRunItem = useCallback(
    ({ item: run }: { item: RunSummary }) => (
      <View style={[gutter, styles.item]}>
        <Panel>
          <View style={styles.runTop}>
            <View style={styles.flex}>
              <ThemedText strong>{run.title}</ThemedText>
              <ThemedText variant="caption" tone="secondary" tnum>
                {`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' · Practice' : ''} · ${formatRelativeTime(run.updated_at)}`}
              </ThemedText>
            </View>
            <StatusChip
              tone={
                run.status === 'failed'
                  ? 'danger'
                  : run.status === 'running'
                    ? 'accent'
                    : run.status === 'completed'
                      ? 'verified'
                      : 'neutral'
              }
              tnum
              label={`${run.done}/${run.total}`}
            />
          </View>
          {run.total > 0 ? (
            <View style={[styles.progressTrack, { backgroundColor: colors.canvasSunken }]}>
              <View
                style={[
                  styles.progressFill,
                  {
                    backgroundColor: run.status === 'failed' ? colors.danger : colors.accent,
                    width: `${Math.min(100, Math.round((run.done / run.total) * 100))}%`,
                  },
                ]}
              />
            </View>
          ) : null}
          <View style={styles.rowActions}>
            <ActionButton
              label="Open timeline"
              variant="secondary"
              dense
              onPress={() => router.push(runDetailHref(run.run_id))}
              style={styles.flex}
            />
            {run.can_stop ? (
              <ActionButton label="Stop" icon={Square} variant="danger" dense onPress={() => stopRun(run)} />
            ) : null}
          </View>
        </Panel>
      </View>
    ),
    [gutter, colors, stopRun]
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={tab === 'history' && hasData ? history : []}
        keyExtractor={(run) => run.run_id}
        estimatedItemSize={120}
        contentContainerStyle={{ paddingBottom: bottom }}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
        }
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader
              title="Runs"
              subtitle={
                tab === 'history'
                  ? `${queue.length} active · ${queueSnapshot.max_parallel} parallel slots`
                  : `Server clock: ${serverClock} (${schedulerStatus.server_timezone})`
              }
            >
              <View style={styles.segmentWrap}>
                <ActionButton
                  label="History"
                  variant={tab === 'history' ? 'primary' : 'secondary'}
                  dense
                  onPress={() => setTab('history')}
                  style={styles.flex}
                />
                <ActionButton
                  label="Start times"
                  variant={tab === 'alarms' ? 'primary' : 'secondary'}
                  dense
                  onPress={() => setTab('alarms')}
                  style={styles.flex}
                />
              </View>
            </HeroHeader>

            <View style={[gutter, styles.body]}>
              {notice ? (
                <View style={[styles.noticeCard, { backgroundColor: colors.accentSoft }]}>
                  <ThemedText variant="caption" color={colors.accentInk} accessibilityLiveRegion="polite">
                    {notice}
                  </ThemedText>
                </View>
              ) : null}

              <DataGate emptyTitle="No runs yet" emptyMessage="Searches and applications show here.">
                {tab === 'history' ? (
                  <>
                    <HairlineGroup
                      title="Active queue"
                      footer={`${queueSnapshot.running.length} of ${queueSnapshot.max_parallel} parallel slots in use`}
                    >
                      {queue.length > 0 ? (
                        queue.map((run) => (
                          <HairlineRow
                            key={run.run_id}
                            title={run.title}
                            subtitle={`${RUN_STATUS_WORD[run.status]}${run.dry_run ? ' · Practice' : ''} · ${formatRelativeTime(run.updated_at)}`}
                            trailing={
                              <View style={styles.queueTrailing}>
                                <ThemedText variant="caption" strong tnum>
                                  {`${run.done}/${run.total}`}
                                </ThemedText>
                                {run.can_stop ? (
                                  <Pressable
                                    accessibilityRole="button"
                                    accessibilityLabel={`Stop ${run.title}`}
                                    onPress={() => stopRun(run)}
                                    hitSlop={spacing.s1}
                                  >
                                    <Square size={16} strokeWidth={1.75} color={colors.danger} />
                                  </Pressable>
                                ) : null}
                              </View>
                            }
                            onPress={() => router.push(runDetailHref(run.run_id))}
                          />
                        ))
                      ) : (
                        <HairlineRow title="No active runs" subtitle="Started tasks appear here live." />
                      )}
                    </HairlineGroup>

                    <ThemedText variant="title" accessibilityRole="header">
                      History
                    </ThemedText>
                  </>
                ) : (
                  <View style={styles.alarmsBody}>
                    <Panel>
                      <View style={styles.clockRow}>
                        <Clock size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
                        <View style={styles.flex}>
                          <ThemedText variant="caption" tone="secondary">
                            Server clock
                          </ThemedText>
                          <ThemedText strong tnum>
                            {`${serverClock} · ${schedulerStatus.server_timezone}`}
                          </ThemedText>
                        </View>
                        <StatusChip
                          tone={schedulerStatus.thread_running ? 'verified' : 'danger'}
                          label={schedulerStatus.thread_running ? 'Running' : 'Offline'}
                        />
                      </View>
                      {schedulerStatus.next_fire_at ? (
                        <ThemedText variant="caption" tone="secondary" tnum>
                          {`Next scheduled run: ${new Date(schedulerStatus.next_fire_at).toLocaleString()}`}
                        </ThemedText>
                      ) : null}
                      <ActionButton
                        label={runningKey === 'all-daily' ? 'Starting…' : 'Run all daily tasks now'}
                        icon={Play}
                        loading={runningKey === 'all-daily'}
                        disabled={runningKey !== null}
                        onPress={() =>
                          runNow(
                            { tasks: ['all'], dry_run: true },
                            'All daily tasks',
                            true,
                            'all-daily'
                          )
                        }
                      />
                    </Panel>

                    <View style={styles.presets}>
                      <ThemedText variant="title">Quick presets</ThemedText>
                      <ThemedText variant="caption" tone="secondary">
                        Practice-only templates. Nothing sends until you turn practice mode off.
                      </ThemedText>
                      <View style={styles.presetList}>
                        {PRESETS.map((preset) => (
                          <Pressable
                            key={preset.id}
                            accessibilityRole="button"
                            onPress={() => openEditor(blankAlarm(preset))}
                            style={({ pressed }) => [
                              styles.presetCard,
                              {
                                backgroundColor: pressed ? colors.surfacePressed : colors.surfacePanel,
                                borderColor: colors.borderSubtle,
                              },
                            ]}
                          >
                            <CalendarClock size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
                            <View style={styles.flex}>
                              <ThemedText strong>{preset.title}</ThemedText>
                              <ThemedText variant="caption" tone="secondary">
                                {preset.description}
                              </ThemedText>
                            </View>
                          </Pressable>
                        ))}
                      </View>
                    </View>

                    <ActionButton label="Add alarm" icon={Plus} onPress={() => openEditor(blankAlarm())} />

                    {alarms.length === 0 ? (
                      <StateView
                        state="empty"
                        title="No alarms yet"
                        message="Pick a preset above or create a custom schedule."
                        actionLabel="Add alarm"
                        onAction={() => openEditor(blankAlarm())}
                      />
                    ) : (
                      alarms.map((alarm) => {
                        const clashes = findAlarmConflicts(alarm, alarms);
                        return (
                          <Panel key={alarm.id}>
                            <View style={styles.alarmHead}>
                              <View style={styles.flex}>
                                <ThemedText variant="display" tnum>
                                  {formatAlarm12h(alarm.time)}
                                </ThemedText>
                                <ThemedText strong>{alarm.label}</ThemedText>
                              </View>
                              <StatusChip
                                tone={alarm.dry_run ? 'neutral' : 'attention'}
                                label={alarm.dry_run ? 'Practice' : 'Live'}
                              />
                            </View>
                            <ThemedText variant="caption" tone="secondary" tnum>
                              {`${dayText(alarm.days)} · Cap ${alarm.bulk_limit}${alarm.last_run_at ? ` · Last ran ${formatRelativeTime(alarm.last_run_at)}` : ''}`}
                            </ThemedText>
                            <ThemedText variant="caption" tone="secondary">
                              {alarm.tasks.map(words).join(', ')}
                            </ThemedText>

                            {clashes.length > 0 ? (
                              <View style={[styles.conflictBox, { backgroundColor: colors.attentionSoft }]}>
                                <AlertTriangle size={16} strokeWidth={1.75} color={colors.attentionInk} />
                                <ThemedText variant="caption" color={colors.attentionInk} style={styles.flex}>
                                  {clashes[0].exact
                                    ? `Exact clash with “${clashes[0].alarm.label}”.`
                                    : `Overlaps within 30 min of “${clashes[0].alarm.label}”.`}
                                </ThemedText>
                              </View>
                            ) : null}

                            <Pressable
                              accessibilityRole="switch"
                              accessibilityState={{ checked: alarm.enabled }}
                              onPress={() => {
                                if (!alarm.enabled && !alarm.dry_run) {
                                  liveReceipt({ ...alarm, enabled: true }, () => toggleAlarm(alarm.id, true));
                                } else {
                                  toggleAlarm(alarm.id, !alarm.enabled);
                                }
                              }}
                              style={styles.switchRow}
                            >
                              <ThemedText strong style={styles.flex}>
                                Enabled
                              </ThemedText>
                              <Switch
                                value={alarm.enabled}
                                onValueChange={(on) => {
                                  if (on && !alarm.dry_run) {
                                    liveReceipt({ ...alarm, enabled: true }, () => toggleAlarm(alarm.id, true));
                                  } else {
                                    toggleAlarm(alarm.id, on);
                                  }
                                }}
                                importantForAccessibility="no-hide-descendants"
                                trackColor={{ false: colors.borderStrong, true: colors.accent }}
                                thumbColor={colors.surface}
                              />
                            </Pressable>

                            <View style={styles.rowActions}>
                              <ActionButton
                                label={runningKey === alarm.id ? 'Starting…' : 'Run now'}
                                icon={Play}
                                dense
                                loading={runningKey === alarm.id}
                                disabled={runningKey !== null}
                                onPress={() =>
                                  runNow(
                                    { id: alarm.id, dry_run: alarm.dry_run },
                                    alarm.label,
                                    alarm.dry_run,
                                    alarm.id
                                  )
                                }
                                style={styles.flex}
                              />
                              <ActionButton
                                label="Edit"
                                variant="secondary"
                                icon={Pencil}
                                dense
                                onPress={() => openEditor(alarm)}
                              />
                              <ActionButton
                                label="Delete"
                                variant="quiet"
                                icon={Trash2}
                                dense
                                onPress={() => removeAlarm(alarm)}
                              />
                            </View>
                          </Panel>
                        );
                      })
                    )}
                  </View>
                )}
              </DataGate>
            </View>
          </View>
        }
        renderItem={renderRunItem}
        ListEmptyComponent={
          tab === 'history' && hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No finished runs"
                message="Finished runs move here."
                actionLabel="Search jobs"
                onAction={() => router.push(asHref('/(tabs)/search'))}
              />
            </View>
          ) : null
        }
      />

      <RecessedBottomSheet visible={editing !== null} onClose={() => setEditing(null)} snapPoints={['90%']}>
        {editing ? (
          <>
            <ThemedText variant="title">Alarm</ThemedText>
            {editingConflicts.length > 0 ? (
              <View style={[styles.conflictBox, { backgroundColor: colors.attentionSoft }]}>
                <AlertTriangle size={16} strokeWidth={1.75} color={colors.attentionInk} />
                <ThemedText variant="caption" color={colors.attentionInk} style={styles.flex}>
                  {editingConflicts[0].exact
                    ? `Same time and tasks as “${editingConflicts[0].alarm.label}”.`
                    : `Shares a task within 30 min of “${editingConflicts[0].alarm.label}”.`}
                </ThemedText>
              </View>
            ) : null}
            <Field
              label="Name"
              placeholder="Morning search"
              value={editing.label}
              onChangeText={(label) => patchEditing({ label })}
              error={errors.label}
            />
            <Field
              label="Time (HH:MM, 24h)"
              placeholder="09:30"
              value={editing.time}
              onChangeText={(time) => patchEditing({ time })}
              error={errors.time}
            />
            <Chips<AlarmDay>
              label="Days (none selected means every day)"
              options={DAYS.map((d) => ({ value: d, label: DAY_LABEL[d] }))}
              value={editing.days}
              onChange={(d) =>
                patchEditing({
                  days: DAYS.filter((x) => (x === d ? !editing.days.includes(x) : editing.days.includes(x))),
                })
              }
            />
            <Chips<AlarmTask>
              label="Tasks"
              options={TASKS.map((t) => ({ value: t, label: words(t) }))}
              value={editing.tasks}
              onChange={(t) =>
                patchEditing({
                  tasks: editing.tasks.includes(t)
                    ? editing.tasks.filter((x) => x !== t)
                    : [...editing.tasks, t],
                })
              }
            />
            {errors.tasks ? (
              <ThemedText variant="caption" tone="danger">
                {errors.tasks}
              </ThemedText>
            ) : null}
            <Field
              label="Action cap (1 to 100)"
              value={limit}
              onChangeText={setLimit}
              keyboardType="number-pad"
              error={errors.limit}
            />
            <ToggleRow
              title="Practice mode"
              subtitle="Nothing is sent"
              value={editing.dry_run}
              onValueChange={(dry_run) => patchEditing({ dry_run })}
            />
            <ToggleRow
              title="Apply to matches automatically"
              value={editing.auto_apply}
              onValueChange={(auto_apply) => patchEditing({ auto_apply })}
            />
            <ActionButton label={editing.dry_run ? 'Save alarm' : 'Review live alarm'} onPress={saveEditing} />
          </>
        ) : null}
      </RecessedBottomSheet>

      <StatusBarScrim tone="panel" />
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s1, paddingBottom: spacing.s1 },
  body: { gap: spacing.s2 },
  item: { paddingBottom: spacing.s1 },
  segmentWrap: { flexDirection: 'row', gap: spacing.s1 },
  noticeCard: {
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  runTop: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  progressTrack: { height: 6, borderRadius: radius.full, overflow: 'hidden' },
  progressFill: { height: '100%', borderRadius: radius.full },
  queueTrailing: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  rowActions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  alarmsBody: { gap: spacing.s2 },
  clockRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  presets: { gap: spacing.s1 },
  presetList: { gap: spacing.s1 },
  presetCard: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  alarmHead: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  conflictBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.s1,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  switchRow: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
  },
  flex: { flex: 1, gap: spacing.micro / 2 },
});
