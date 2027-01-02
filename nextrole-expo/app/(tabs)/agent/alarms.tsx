import { Pencil, Plus, Trash2 } from 'lucide-react-native';
import React, { useState } from 'react';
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
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { Alarm, AlarmDay, AlarmTask } from '@/types';
import { formatRelativeTime, generateIdempotencyKey } from '@/utils';

import { Card, Chips, Field, Screen, ToggleRow, verified } from './_layout';

const DAYS: AlarmDay[] = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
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

export default function AlarmsScreen() {
  const { alarms, schedulerStatus, addAlarm, deleteAlarm, toggleAlarm, openReceipt, liveApi } = useAppStore();
  const [editing, setEditing] = useState<Alarm | null>(null);
  const [limit, setLimit] = useState('10');
  const [errors, setErrors] = useState<{ label?: string; time?: string; limit?: string; tasks?: string }>({});

  const edit = (alarm: Alarm) => {
    setErrors({});
    setLimit(String(alarm.bulk_limit));
    setEditing(alarm);
  };
  const patch = (p: Partial<Alarm>) => setEditing((cur) => (cur ? { ...cur, ...p } : cur));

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
      // The server updates in place; deleting first would lose the alarm.
      if (!liveApi) deleteAlarm(alarm.id);
      addAlarm(alarm);
    };
    setEditing(null);
    if (alarm.dry_run) commit();
    else liveReceipt(alarm, commit);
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
        <HairlineRow title="Active alarms" value={String(alarms.filter((a) => a.enabled).length)} tnum />
        <HairlineRow title="Parallel runs" value={String(schedulerStatus.max_parallel)} tnum />
        {schedulerStatus.next_fire_at ? (
          <HairlineRow title="Next run" value={new Date(schedulerStatus.next_fire_at).toLocaleString()} tnum />
        ) : null}
      </HairlineGroup>

      <ActionButton label="Add alarm" icon={Plus} onPress={() => edit(blank())} />

      {alarms.length === 0 ? (
        <StateView state="empty" title="No alarms yet" actionLabel="Add alarm" onAction={() => edit(blank())} />
      ) : null}
      {alarms.map((alarm) => (
        <Card key={alarm.id}>
          <ThemedText variant="display" tnum>
            {alarm.time}
          </ThemedText>
          <ThemedText strong>{alarm.label}</ThemedText>
          <ThemedText variant="caption" tone="secondary" tnum>
            {`${dayText(alarm.days)}  Cap ${alarm.bulk_limit}${alarm.last_run_at ? `  Last ran ${formatRelativeTime(alarm.last_run_at)}` : ''}`}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary">
            {alarm.tasks.map(words).join(', ')}
          </ThemedText>
          <StatusChip tone={alarm.dry_run ? 'neutral' : 'attention'} label={alarm.dry_run ? 'Practice' : 'Live'} />
          <ToggleRow
            title="Enabled"
            value={alarm.enabled}
            onValueChange={(on) => {
              if (on && !alarm.dry_run) liveReceipt({ ...alarm, enabled: true }, () => toggleAlarm(alarm.id, true));
              else toggleAlarm(alarm.id, on);
            }}
          />
          <View style={styles.actions}>
            <ActionButton label="Edit" variant="secondary" icon={Pencil} onPress={() => edit(alarm)} style={styles.flex} />
            <ActionButton label="Delete" variant="quiet" icon={Trash2} onPress={() => remove(alarm)} />
          </View>
        </Card>
      ))}

      <RecessedBottomSheet visible={editing !== null} onClose={() => setEditing(null)} snapPoints={['90%']}>
        {editing ? (
          <>
            <ThemedText variant="title">Alarm</ThemedText>
            <Field label="Name" placeholder="Morning search" value={editing.label} onChangeText={(label) => patch({ label })} error={errors.label} />
            <Field label="Time (HH:MM)" placeholder="09:30" value={editing.time} onChangeText={(time) => patch({ time })} error={errors.time} />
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
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
