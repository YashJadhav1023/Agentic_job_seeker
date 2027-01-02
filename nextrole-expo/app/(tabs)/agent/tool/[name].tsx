import { router, useLocalSearchParams } from 'expo-router';
import { Play, SlidersHorizontal } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, asHref, RecessedBottomSheet, StateView, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing } from '@/theme';
import type { Tool, ToolParamSchema } from '@/types';
import { generateIdempotencyKey } from '@/utils';

import { Chips, Field, goBack, MonoBlock, Notice, queued, Screen, ToggleRow, verified } from '../_layout';

type Values = Record<string, string>;

// Irreversible even though the catalog does not flag them destructive or goesOut (DESIGN.md Sec 6.1).
const ALWAYS_RECEIPT = ['suppress_contact', 'cancel_run', 'autopilot_stop', 'resume_to_profile'];

export default function ToolScreen() {
  const { name } = useLocalSearchParams<{ name: string }>();
  const tool = useStoreSelector((s) => s.getToolByName(name ?? ''));

  if (!tool) {
    return (
      <Screen title="Tool not found" gate={false}>
        <StateView state="empty" title="No tool with this name" actionLabel="Back to tools" onAction={goBack} />
      </Screen>
    );
  }
  return <Runner key={tool.name} tool={tool} />;
}

function initialValues(tool: Tool): Values {
  return Object.fromEntries(
    Object.entries(tool.properties).map(([key, p]) => [
      key,
      Array.isArray(p.default) ? p.default.join(', ') : p.default !== undefined ? String(p.default) : p.type === 'boolean' ? 'false' : '',
    ])
  );
}

function parseArgs(tool: Tool, values: Values): Record<string, unknown> {
  const args: Record<string, unknown> = {};
  for (const [key, schema] of Object.entries(tool.properties)) {
    const raw = (values[key] ?? '').trim();
    if (key === 'dry_run' || raw === '') continue;
    if (schema.type === 'number') args[key] = Number(raw);
    else if (schema.type === 'boolean') args[key] = raw === 'true';
    else if (schema.type === 'array') args[key] = raw.split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
    else args[key] = raw;
  }
  return args;
}

function Runner({ tool }: { tool: Tool }) {
  const store = useStoreSelector(
    (s) => ({
      deleteAlarm: s.deleteAlarm,
      unlinkPlatform: s.unlinkPlatform,
      unlinkWhatsApp: s.unlinkWhatsApp,
      suppressContact: s.suppressContact,
      cancelRun: s.cancelRun,
      setAutopilotStopped: s.setAutopilotStopped,
      decideUnsureMessage: s.decideUnsureMessage,
      retryOutageJobs: s.retryOutageJobs,
      liveApi: s.liveApi,
      openReceipt: s.openReceipt,
    }),
    shallowEqual
  );
  const [values, setValues] = useState<Values>(() => initialValues(tool));
  const [practice, setPractice] = useState(true);
  const [errors, setErrors] = useState<Values>({});
  const [result, setResult] = useState<string | null>(null);
  const [moreOpen, setMoreOpen] = useState(false);

  const keys = Object.keys(tool.properties).filter((k) => k !== 'dry_run');
  const primary = keys.filter((k) => tool.required.includes(k) || tool.properties[k].core);
  const extra = keys.filter((k) => !primary.includes(k));
  const set = (key: string) => (value: string) => setValues((prev) => ({ ...prev, [key]: value }));

  const needsReceipt = (args: Record<string, unknown>) => {
    if (tool.acceptsDryRun && practice) return false;
    if (tool.name === 'alarm_set') return true;
    if (tool.name === 'autopilot_stop') return args.on === true;
    if (tool.name === 'resume_to_profile') return args.apply === true;
    return tool.goesOut || tool.destructive || ALWAYS_RECEIPT.includes(tool.name);
  };

  /** Applies the mock side effect for tools that have one. */
  const apply = (args: Record<string, unknown>) => {
    const text = (key: string) => String(args[key] ?? '');
    if (tool.name === 'alarm_delete') store.deleteAlarm(text('id'));
    if (tool.name === 'unlink_platform') store.unlinkPlatform(text('platform') as 'linkedin' | 'naukri' | 'indeed');
    if (tool.name === 'whatsapp_unlink') store.unlinkWhatsApp();
    if (tool.name === 'suppress_contact') store.suppressContact(text('email_or_domain'));
    if (tool.name === 'cancel_run') store.cancelRun(text('run_id'));
    if (tool.name === 'autopilot_stop') store.setAutopilotStopped(args.on === true);
    if (tool.name === 'decide_message') store.decideUnsureMessage(text('id'), args.sent === true);
    if (tool.name === 'retry_outage_jobs') store.retryOutageJobs(args.include_maybe_sent === true);
  };

  const respond = (args: Record<string, unknown>) =>
    setResult(
      JSON.stringify(
        {
          ok: true,
          tool: tool.name,
          mock: true,
          ...(tool.acceptsDryRun ? { dry_run: practice } : {}),
          arguments: args,
        },
        null,
        2
      )
    );

  const run = () => {
    const next: Values = {};
    for (const key of keys) {
      const raw = (values[key] ?? '').trim();
      if (tool.required.includes(key) && !raw) next[key] = 'This field is required.';
      else if (raw && tool.properties[key].type === 'number' && !Number.isFinite(Number(raw))) next[key] = 'Enter a number.';
    }
    setErrors(next);
    setResult(null);
    if (Object.keys(next).length > 0) {
      if (extra.some((k) => next[k])) setMoreOpen(true);
      return;
    }

    const args = parseArgs(tool, values);
    const { liveApi } = store;
    if (!needsReceipt(args)) {
      if (liveApi) {
        liveApi
          .callTool(tool.name, tool.acceptsDryRun ? { ...args, dry_run: practice } : args)
          .then((reply) => setResult(JSON.stringify(reply, null, 2)))
          .catch((error) => setResult(error instanceof Error ? error.message : 'The server did not answer.'));
        return;
      }
      if (!(tool.acceptsDryRun && practice)) apply(args);
      respond(args);
      return;
    }

    const launches = tool.goesOut && !['decide_message', 'retry_outage_jobs'].includes(tool.name);
    store.openReceipt({
      id: `run-${tool.name}-${generateIdempotencyKey()}`,
      title: `Run ${tool.name}`,
      subtitle: tool.description,
      slideLabel: `Slide to run ${tool.name}`,
      fallbackButtonLabel: `Confirm: run ${tool.name}`,
      verifiedTitle: `Ran ${tool.name}`,
      tone: tool.destructive ? 'danger' : 'attention',
      payload: { tool: tool.name, args: tool.acceptsDryRun ? { ...args, dry_run: false } : args },
      onSettled: (outcome, data) => setResult(data ? JSON.stringify(data, null, 2) : outcome.message),
      details: [
        { label: 'Mode', value: 'Live', tone: 'danger' },
        ...Object.entries(args).map(([label, value]) => ({
          label,
          value: Array.isArray(value) ? value.join(', ') : String(value),
        })),
      ],
      warningNote:
        tool.name === 'decide_message' && args.sent === false
          ? 'Marking this as not sent may send it again if it already left.'
          : tool.name === 'retry_outage_jobs' && args.include_maybe_sent === true
            ? 'Including uncertain jobs can create duplicate applications.'
            : 'This cannot be undone.',
      onConfirm: async () => {
        apply(args);
        respond(args);
        return launches
          ? queued('Submission counts only after the server confirms it.')
          : verified(`Ran ${tool.name}`, 'Mock server accepted the request.');
      },
    });
  };

  const renderField = (key: string) => (
    <ParamField
      key={key}
      name={key}
      schema={tool.properties[key]}
      required={tool.required.includes(key)}
      value={values[key] ?? ''}
      error={errors[key]}
      onChange={set(key)}
    />
  );

  return (
    <Screen title={tool.name} subtitle={tool.category}>
      <ThemedText tone="secondary">{tool.description}</ThemedText>
      <View style={styles.badges}>
        {tool.readOnly ? <StatusChip tone="neutral" label="Read only" /> : null}
        {tool.goesOut ? <StatusChip tone="attention" label="Goes out" /> : null}
        {tool.destructive ? <StatusChip tone="danger" label="Destructive" /> : null}
      </View>

      {tool.acceptsDryRun ? (
        <Chips<'practice' | 'live'>
          label="Mode"
          options={[
            { value: 'practice', label: 'Practice' },
            { value: 'live', label: 'Live' },
          ]}
          value={practice ? 'practice' : 'live'}
          onChange={(v) => setPractice(v === 'practice')}
        />
      ) : null}
      {tool.acceptsDryRun && !practice ? <Notice tone="attention" text="Live mode changes real accounts." /> : null}

      {primary.map(renderField)}
      {keys.length === 0 ? <Notice text="This tool takes no inputs." /> : null}
      {extra.length > 0 ? (
        <ActionButton
          label={`More options (${extra.length})`}
          variant="secondary"
          icon={SlidersHorizontal}
          onPress={() => setMoreOpen(true)}
        />
      ) : null}

      <ActionButton label={tool.acceptsDryRun && practice ? 'Run practice' : 'Run tool'} icon={Play} onPress={run} />
      {tool.nativeRoute ? (
        <ActionButton
          label="Open native screen"
          variant="quiet"
          onPress={() => router.push(asHref(tool.nativeRoute as string))}
        />
      ) : null}

      {result ? (
        <View style={styles.result}>
          <ThemedText variant="title">Result</ThemedText>
          <MonoBlock text={result} />
        </View>
      ) : null}

      <RecessedBottomSheet visible={moreOpen} onClose={() => setMoreOpen(false)} snapPoints={['75%']}>
        <ThemedText variant="title">More options</ThemedText>
        {extra.map(renderField)}
        <ActionButton label="Keep options" onPress={() => setMoreOpen(false)} />
      </RecessedBottomSheet>
    </Screen>
  );
}

function ParamField({
  name,
  schema,
  required,
  value,
  error,
  onChange,
}: {
  name: string;
  schema: ToolParamSchema;
  required: boolean;
  value: string;
  error?: string;
  onChange: (value: string) => void;
}) {
  const label = required ? `${name} (required)` : name;
  if (schema.type === 'boolean') {
    return <ToggleRow title={label} subtitle={schema.description} value={value === 'true'} onValueChange={(v) => onChange(String(v))} />;
  }
  if (schema.enum) {
    return (
      <View style={styles.result}>
        <Chips label={`${label}: ${schema.description}`} options={schema.enum.map((v) => ({ value: v, label: v }))} value={value} onChange={onChange} />
        {error ? (
          <ThemedText variant="caption" tone="danger">
            {error}
          </ThemedText>
        ) : null}
      </View>
    );
  }
  return (
    <Field
      label={label}
      placeholder={schema.description}
      value={value}
      onChangeText={onChange}
      error={error}
      keyboardType={schema.type === 'number' ? 'numbers-and-punctuation' : 'default'}
      multiline={name === 'body' || name === 'jd_text' || name === 'numbers'}
    />
  );
}

const styles = StyleSheet.create({
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  result: { gap: spacing.s1 },
});
