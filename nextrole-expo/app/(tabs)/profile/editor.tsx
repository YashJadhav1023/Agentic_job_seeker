import { RotateCcw, Save } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { afterSave, formatBytes } from '@/utils';

import { Field, Notice, Screen, verified } from '../agent/_layout';

const MAX_BYTES = 64 * 1024;

/** Safety settings that unlock live sending or lift a cap (DESIGN.md Sec 6.1 row 11). */
function escalations(before: string, after: string): string[] {
  const added = (pattern: RegExp) => pattern.test(after) && !pattern.test(before);
  const removed = (pattern: RegExp) => pattern.test(before) && !pattern.test(after);
  return [
    added(/dry_run_default["']?\s*:\s*false/i) ? 'Practice mode turns off by default' : null,
    added(/confirmed_by_user["']?\s*:\s*true/i) ? 'Live actions are marked as confirmed' : null,
    removed(/daily_applications["']?\s*:\s*\d/) ? 'Daily application cap is removed' : null,
    removed(/daily_emails["']?\s*:\s*\d/) ? 'Daily email cap is removed' : null,
  ].filter((line): line is string => line !== null);
}

function utf8Bytes(text: string): number {
  return encodeURIComponent(text).replace(/%[0-9A-F]{2}/gi, 'x').length;
}

export default function ProfileEditorScreen() {
  const { profile, saveProfileYaml, openReceipt, liveApi } = useAppStore();
  const [draft, setDraft] = useState(profile.yaml);
  const [base, setBase] = useState(profile.version);
  const [error, setError] = useState<string>();
  const [saved, setSaved] = useState(false);

  const size = utf8Bytes(draft);
  const conflict = base !== profile.version;

  const reload = () => {
    setDraft(profile.yaml);
    setBase(profile.version);
    setError(undefined);
    setSaved(false);
  };

  const commit = () => afterSave(saveProfileYaml(draft), (ok) => ok && setSaved(true));

  // In Live mode the profile may arrive after the editor opens.
  if (liveApi && !base && profile.version) reload();

  // The store stamps a new version on save; adopt it so our own save is not a conflict.
  if (saved && conflict && draft === profile.yaml) setBase(profile.version);

  const save = () => {
    setSaved(false);
    if (!draft.trim()) return setError('The profile cannot be empty.');
    if (size > MAX_BYTES) return setError('Keep the profile under 64 KB.');
    if (draft.trim().startsWith('{')) {
      try {
        JSON.parse(draft);
      } catch {
        return setError('This JSON does not parse. Fix it before saving.');
      }
    }
    setError(undefined);
    const risks = escalations(profile.yaml, draft);
    if (risks.length === 0) return commit();
    openReceipt({
      id: 'profile-safety',
      title: 'Save safety changes',
      subtitle: 'These edits let the app act with fewer limits.',
      slideLabel: 'Slide to save profile',
      fallbackButtonLabel: 'Confirm: save profile',
      verifiedTitle: 'Profile saved',
      tone: 'attention',
      payload: { yaml: draft, version: base },
      onSettled: (outcome) => setSaved(outcome.status === 'verified'),
      details: risks.map((value, i) => ({ label: `Change ${i + 1}`, value, tone: 'attention' as const })),
      onConfirm: async () => {
        commit();
        return verified('Profile saved', 'The new safety settings are active.');
      },
    });
  };

  return (
    <Screen title="Profile editor" subtitle="YAML or JSON">
      <Notice text={`Version lock: saving sends If-Match ${base}.`} />
      {conflict && !saved ? (
        <>
          <Notice tone="danger" text="The profile changed since you opened it (409). Reload before saving." />
          <ActionButton label="Reload latest" variant="secondary" icon={RotateCcw} onPress={reload} />
        </>
      ) : null}
      <Notice text={'Values shown as "***" are masked. Leave them unchanged to keep the stored value.'} />
      <Field
        label="Profile document"
        value={draft}
        onChangeText={(text) => {
          setDraft(text);
          setSaved(false);
        }}
        error={error}
        mono
        multiline
        spellCheck={false}
      />
      <ThemedText variant="caption" tnum tone={size > MAX_BYTES ? 'danger' : 'tertiary'}>
        {`${formatBytes(size)} of 64 KB`}
      </ThemedText>
      {saved ? <StatusChip tone="verified" label={liveApi ? 'Saved to your server' : 'Saved to mock profile'} /> : null}
      <ActionButton label="Save profile" icon={Save} disabled={conflict && !saved} onPress={save} />
      <ActionButton label="Discard edits" variant="quiet" onPress={reload} />
    </Screen>
  );
}
