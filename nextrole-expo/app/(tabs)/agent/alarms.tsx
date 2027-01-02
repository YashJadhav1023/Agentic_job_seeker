import { Clock, Pencil, Play, Plus, Trash2 } from 'lucide-react-native';
import React, { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import {
  ActionButton,
  HairlineGroup,
  HairlineRow,
  RecessedBottomSheet,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing } from '@/theme';
import type { Alarm, AlarmDay, AlarmTask } from '@/types';
import { formatRelativeTime, generateIdempotencyKey } from '@/utils';

import { Card, Chips, Field, Notice, Screen, ToggleRow, useNow, verified } from './_layout';

const DAYS: AlarmDay[] = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const TASKS: AlarmTask[] = [
  'find_emails',
  'send_emails',
  'bulk_email',
  'whatsapp_send',
  'linkedin_apply',
  'naukri_apply',
  'scan_posts',
  'global_search',
  'autopilot',
  'all',
];

const PRESETS: Array<{ id: string; title: string; label: string; description: string; tasks: AlarmTask[]; time: string }> = [
  {
    id: 'discovery',
    title: 'Find jobs and contacts',
    label: 'Discovery-only',
    description: 'Finds HR emails and searches boards. Practice mode.',
    tasks: ['find_emails', 'global_search'],
    time: '09:00',
  },
  {
    id: 'apply_backlog',
    title: 'Try saved jobs',
    label: 'Apply-backlog',
    description: 'LinkedIn and Naukri application steps. Practice mode.',
    tasks: ['linkedin_apply', 'naukri_apply'],
    time: '11:00',
  },
  {
    id: 'hiring_posts_scan',
    title: 'Check hiring posts',
    label: 'Hiring-posts-scan',
    description: 'Scans public LinkedIn hiring posts. Practice mode.',
    tasks: ['scan_posts'],
    time: '14:00',
  },
];

const words = (value: string) => value.replace(/_/g, ' ');
const dayText = (days: AlarmDay[]) => (days.length === 0 ? 'Every day' : days.join(', '));
const details = (a: Alarm) => [
  { label: 'Alarm', value: a.label },
  { label: 'Server-local time', value: a.time, tnum: true },
  { label: 'Days', value: dayText(a.days) },
  { label: 'Tasks', value: a.tasks.map(words).join(', ') },
  { label: 'Action cap', value: String(a.bulk_limit), tnum: true },
];

const blank = (): Alarm => ({
  id: `alarm-${generateIdempotencyKey().slice(0, 8)}`,
  label: '',
  time: '09:30',
  days: [],
  tasks: ['global_search'],
  enabled: true,
  dry_run: true,
  auto_apply: false,
  bulk_limit: 10,
});

function parseMinutes(hhmm: string): number | null {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(hhmm.trim());
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]);
}

function findConflicts(candidate: Alarm, existing: Alarm[], windowMinutes = 30): Array<{ alarm: Alarm; exact: boolean }> {
  const cMin = parseMinutes(candidate.time);
  if (cMin === null) return [];
  const cDays = new Set(candidate.days.length ? candidate.days : DAYS);
  const cTasks = new Set(candidate.tasks);
  const week = 7 * 1440;
  const cOffsets = [...cDays].map((d) => DAYS.indexOf(d) * 1440 + cMin);

  const hits: Array<{ alarm: Alarm; exact: boolean }> = [];
  for (const other of existing) {
    if (other.id === candidate.id) continue;
    const oMin = parseMinutes(other.time);
    if (oMin === null) continue;
    const oDays = new Set(other.days.length ? other.days : DAYS);
    const sharedDay = [...cDays].some((d) => oDays.has(d));
    if (!sharedDay) continue;
    const exact = other.time === candidate.time;
    const oTasks = new Set(other.tasks);
    const sharedTask = cTasks.has('all') || oTasks.has('all') || [...cTasks].some((t) => oTasks.has(t));
    if (!exact && !sharedTask) continue;
    const oOffsets = [...oDays].map((d) => DAYS.indexOf(d) * 1440 + oMin);
    const close = cOffsets.some((x) =>
      oOffsets.some((y) => {
        const diff = Math.abs(x - y);
        return diff <= windowMinutes || week - diff <= windowMinutes;
      })
    );
    if (exact || close) hits.push({ alarm: other, exact });
  }
  return hits;
}

export default function AlarmsScreen() {
  const { alarms, schedulerStatus, addAlarm, deleteAlarm, toggleAlarm, openReceipt, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      alarms: s.alarms,
      schedulerStatus: s.schedulerStatus,
      addAlarm: s.addAlarm,
      deleteAlarm: s.deleteAlarm,
      toggleAlarm: s.toggleAlarm,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const nowMs = useNow(30_000);
  const [editing, setEditing] = useState<Alarm | null>(null);
  const [limit, setLimit] = useState('10');
  const [errors, setErrors] = useState<{ label?: string; time?: string; limit?: string; tasks?: string }>({});
  const [runAllOpen, setRunAllOpen] = useState(false);
  const [runNote, setRunNote] = useState<string>();
  const [runTone, setRunTone] = useState<'neutral' | 'attention' | 'danger'>('neutral');
  const [runningId, setRunningId] = useState<string | null>(null);

  const edit = (alarm: Alarm) => {
    setErrors({});
    setLimit(String(alarm.bulk_limit));
    setEditing(alarm);
  };
  const patch = (p: Partial<Alarm>) => setEditing((cur) => (cur ? { ...cur, ...p } : cur));

  const serverClock = useMemo(() => {
    try {
      return new Intl.DateTimeFormat(undefined, {
        hour: '2-digit',
        minute: '2-digit',
        timeZone: schedulerStatus.server_timezone || undefined,
      }).format(new Date(nowMs));
    } catch {
      return new Date(nowMs).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }
  }, [nowMs, schedulerStatus.server_timezone]);

  const editorConflicts = useMemo(
    () => (editing ? findConflicts(editing, alarms) : []),
    [editing, alarms]
  );

  const liveReceipt = (alarm: Alarm, commit: () => void) =>
    openReceipt({
      id: `alarm-set-${alarm.id}`,
      title: `Save live alarm ${alarm.label}`,
      subtitle: 'This alarm will send and apply for real on its schedule.',
      slideLabel: 'Slide to save live alarm',
      fallbackButtonLabel: 'Confirm: save live alarm',
      verifiedTitle: 'Alarm saved',
      tone: 'attention',
      details: details(alarm),
      payload: { alarm },
      warningNote: 'Live sends enabled.',
      onConfirm: async () => {
        commit();
        return verified('Alarm saved', `${alarm.label} runs at ${alarm.time}.`);
      },
    });

  const save = () => {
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

  const runAlarmNow = (alarm: Alarm) => {
    setRunNote(undefined);
    const execute = async () => {
      if (!liveApi) {
        setRunTone('neutral');
        setRunNote(`Demo: queued "${alarm.label}" (${alarm.dry_run ? 'practice' : 'live'}).`);
        return;
      }
      setRunningId(alarm.id);
      try {
        await liveApi.runAlarm(alarm.id);
        setRunTone('neutral');
        setRunNote(`Started "${alarm.label}". Track progress in Runs.`);
        await syncNow();
      } catch (failure) {
        setRunTone('danger');
        setRunNote(failure instanceof Error ? failure.message : 'Could not run alarm.');
      } finally {
        setRunningId(null);
      }
    };

    if (alarm.dry_run) {
      void execute();
      return;
    }
    openReceipt({
      id: `run-alarm-${alarm.id}`,
      title: `Run ${alarm.label} now`,
      subtitle: 'This alarm is in Live mode and can send emails or submit applications.',
      slideLabel: 'Slide to run alarm now',
      fallbackButtonLabel: 'Confirm: run alarm now',
      verifiedTitle: 'Alarm started',
      tone: 'attention',
      details: details(alarm),
      payload: { tool: 'alarm_run_now', args: { id: alarm.id, dry_run: false } },
      warningNote: 'Live actions are enabled.',
      onConfirm: async () => {
        await execute();
        return verified('Alarm started', `${alarm.label} was queued.`);
      },
    });
  };

  const runAllDaily = (dryRun: boolean) => {
    setRunAllOpen(false);
    setRunNote(undefined);
    const runPractice = async () => {
      if (!liveApi) {
        setRunTone('neutral');
        setRunNote('Demo: queued all daily tasks in practice mode.');
        return;
      }
      setRunningId('all');
      try {
        await liveApi.callTool('alarm_run_now', { tasks: ['all'], dry_run: true });
        setRunTone('neutral');
        setRunNote('Started all daily tasks (practice mode). Nothing is sent.');
        await syncNow();
      } catch (failure) {
        setRunTone('danger');
        setRunNote(failure instanceof Error ? failure.message : 'Could not start daily tasks.');
      } finally {
        setRunningId(null);
      }
    };

    if (dryRun) {
      void runPractice();
      return;
    }
    openReceipt({
      id: 'run-alarm-all-live',
      title: 'Run all daily tasks for real',
      subtitle: 'Emails contacts and applies on your accounts within your daily caps.',
      slideLabel: 'Slide to run all daily tasks',
      fallbackButtonLabel: 'Confirm: run all daily tasks',
      verifiedTitle: 'Daily tasks started',
      tone: 'attention',
      details: [
        { label: 'Tasks', value: 'All daily tasks' },
        { label: 'Mode', value: 'Live (sends for real)', tone: 'attention' },
      ],
      payload: { tool: 'alarm_run_now', args: { tasks: ['all'], dry_run: false } },
      warningNote: 'Applies and sends emails within your caps.',
      onConfirm: async () => {
        return verified('Daily tasks started', 'Demo: queued live daily run.');
      },
    });
  };

  const remove = (alarm: Alarm) =>
    openReceipt({
      id: `alarm-delete-${alarm.id}`,
      title: `Delete alarm ${alarm.label}`,
      subtitle: 'The schedule is removed permanently.',
      slideLabel: 'Slide to delete alarm',
      fallbackButtonLabel: 'Confirm: delete alarm',
      verifiedTitle: 'Alarm deleted',
      tone: 'danger',
      details: details(alarm),
      onConfirm: async () => {
        deleteAlarm(alarm.id);
        return verified('Alarm deleted', `${alarm.label} will not run again.`);
      },
    });

  return (
    <Screen title="Alarms" subtitle={`Times are in ${schedulerStatus.server_timezone}`} emptyTitle="No alarms">
      <HairlineGroup title="Scheduler">
        <HairlineRow title="Thread" value={schedulerStatus.thread_running ? 'Running' : 'Offline'} />
        <HairlineRow title="Server clock" value={`${serverClock} (${schedulerStatus.server_timezone})`} icon={Clock} tnum />
        <HairlineRow title="Active alarms" value={String(alarms.filter((a) => a.enabled).length)} tnum />
        <HairlineRow title="Parallel runs" value={String(schedulerStatus.max_parallel)} tnum />
        {schedulerStatus.next_fire_at ? (
          <HairlineRow title="Next run" value={new Date(schedulerStatus.next_fire_at).toLocaleString()} tnum />
        ) : null}
      </HairlineGroup>

      <View style={styles.topActions}>
        <ActionButton label="Add alarm" icon={Plus} onPress={() => edit(blank())} style={styles.flex} />
        <ActionButton
          label="Run all daily tasks now"
          variant="secondary"
          icon={Play}
          loading={runningId === 'all'}
          onPress={() => setRunAllOpen(true)}
          style={styles.flex}
        />
      </View>

      {runNote ? <Notice tone={runTone} text={runNote} /> : null}

      <HairlineGroup title="Quick presets">
        {PRESETS.map((preset) => (
          <HairlineRow
            key={preset.id}
            title={preset.title}
            subtitle={preset.description}
            value={preset.time}
            tnum
            onPress={() =>
              edit({
                ...blank(),
                label: preset.label,
                time: preset.time,
                tasks: preset.tasks,
                dry_run: true,
              })
            }
          />
        ))}
      </HairlineGroup>

      {alarms.length === 0 ? (
        <StateView state="empty" title="No alarms yet" actionLabel="Add alarm" onAction={() => edit(blank())} />
      ) : null}

      {alarms.map((alarm) => {
        const hits = findConflicts(alarm, alarms);
        return (
          <Card key={alarm.id}>
            <View style={styles.alarmHead}>
              <ThemedText variant="display" tnum>
                {alarm.time}
              </ThemedText>
              <StatusChip tone={alarm.dry_run ? 'neutral' : 'attention'} label={alarm.dry_run ? 'Practice' : 'Live'} />
            </View>
            <ThemedText strong>{alarm.label}</ThemedText>
            <ThemedText variant="caption" tone="secondary" tnum>
              {`${dayText(alarm.days)} · Cap ${alarm.bulk_limit}${alarm.last_run_at ? ` · Last ran ${formatRelativeTime(alarm.last_run_at)}` : ''}`}
            </ThemedText>
            <ThemedText variant="caption" tone="secondary">
              {alarm.tasks.map(words).join(', ')}
            </ThemedText>
            {hits.length > 0 ? (
              <Notice
                tone="attention"
                text={
                  hits[0].exact
                    ? `Same time as "${hits[0].alarm.label}".`
                    : `Within 30 min of "${hits[0].alarm.label}" with overlapping tasks.`
                }
              />
            ) : null}
            <ToggleRow
              title="Enabled"
              value={alarm.enabled}
              onValueChange={(on) => {
                if (on && !alarm.dry_run) liveReceipt({ ...alarm, enabled: true }, () => toggleAlarm(alarm.id, true));
                else toggleAlarm(alarm.id, on);
              }}
            />
            <View style={styles.actions}>
              <ActionButton
                label="Run now"
                icon={Play}
                loading={runningId === alarm.id}
                onPress={() => runAlarmNow(alarm)}
                style={styles.flex}
              />
              <ActionButton label="Edit" variant="secondary" icon={Pencil} onPress={() => edit(alarm)} />
              <ActionButton label="Delete" variant="quiet" icon={Trash2} onPress={() => remove(alarm)} />
            </View>
          </Card>
        );
      })}

      <RecessedBottomSheet visible={runAllOpen} onClose={() => setRunAllOpen(false)}>
        <ThemedText variant="title">Run all daily tasks now</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          Runs HR search, emails, LinkedIn and Naukri tasks. Choose practice or live.
        </ThemedText>
        <HairlineGroup>
          <HairlineRow
            title="Practice run"
            subtitle="Goes through every step. Nothing is sent."
            onPress={() => runAllDaily(true)}
          />
          <HairlineRow
            title="Run for real"
            subtitle="Emails contacts and applies within your daily caps."
            onPress={() => runAllDaily(false)}
          />
        </HairlineGroup>
      </RecessedBottomSheet>

      <RecessedBottomSheet visible={editing !== null} onClose={() => setEditing(null)} snapPoints={['90%']}>
        {editing ? (
          <>
            <ThemedText variant="title">Alarm</ThemedText>
            <Field label="Name" placeholder="Morning search" value={editing.label} onChangeText={(label) => patch({ label })} error={errors.label} />
            <Field label="Time (HH:MM)" placeholder="09:30" value={editing.time} onChangeText={(time) => patch({ time })} error={errors.time} />
            {editorConflicts.length > 0 ? (
              <Notice
                tone="attention"
                text={`Overlaps with "${editorConflicts[0].alarm.label}" (${editorConflicts[0].alarm.time}).`}
              />
            ) : null}
            <Chips<AlarmDay>
              label="Days (none selected means every day)"
              options={DAYS.map((d) => ({ value: d, label: d }))}
              value={editing.days}
              onChange={(d) =>
                patch({ days: DAYS.filter((x) => (x === d ? !editing.days.includes(x) : editing.days.includes(x))) })
              }
            />
            <Chips<AlarmTask>
              label="Tasks"
              options={TASKS.map((t) => ({ value: t, label: words(t) }))}
              value={editing.tasks}
              onChange={(t) =>
                patch({ tasks: editing.tasks.includes(t) ? editing.tasks.filter((x) => x !== t) : [...editing.tasks, t] })
              }
            />
            {errors.tasks ? (
              <ThemedText variant="caption" tone="danger">
                {errors.tasks}
              </ThemedText>
            ) : null}
            <Field label="Action cap (1 to 100)" value={limit} onChangeText={setLimit} keyboardType="number-pad" error={errors.limit} />
            <ToggleRow title="Practice mode" subtitle="Nothing is sent" value={editing.dry_run} onValueChange={(dry_run) => patch({ dry_run })} />
            <ToggleRow title="Apply to matches automatically" value={editing.auto_apply} onValueChange={(auto_apply) => patch({ auto_apply })} />
            <ActionButton label={editing.dry_run ? 'Save alarm' : 'Review live alarm'} onPress={save} />
          </>
        ) : null}
      </RecessedBottomSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  topActions: { flexDirection: 'row', gap: spacing.s1 },
  alarmHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
