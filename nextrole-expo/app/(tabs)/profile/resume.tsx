import * as DocumentPicker from 'expo-document-picker';
import { RefreshCw, Upload } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing } from '@/theme';
import { formatBytes, formatRelativeTime } from '@/utils';

import { Notice, queued, Screen, ToggleRow } from '../agent/_layout';

const MAX_BYTES = 5 * 1024 * 1024;

export default function ResumeScreen() {
  const { resumeMeta, openReceipt, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      resumeMeta: s.resumeMeta,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const [picked, setPicked] = useState<{ name: string; size: number; uri: string } | null>(null);
  // Default update_profile to false so uploading a new resume never silently overwrites curated profile facts.
  const [flags, setFlags] = useState({ update_profile: false, replace_search: false, sync_naukri: false });
  const [error, setError] = useState<string>();
  const [status, setStatus] = useState<string>();

  const flag = (key: keyof typeof flags) => (value: boolean) => setFlags((f) => ({ ...f, [key]: value }));

  const pick = async () => {
    setError(undefined);
    setStatus(undefined);
    try {
      const result = await DocumentPicker.getDocumentAsync({ type: 'application/pdf', copyToCacheDirectory: liveApi !== null });
      if (result.canceled) return;
      const file = result.assets[0];
      if (!file.name.toLowerCase().endsWith('.pdf')) return setError('Choose a PDF file.');
      if (file.size === undefined) return setError('Could not read the file size. Choose another copy.');
      if (file.size > MAX_BYTES) return setError(`This file is ${formatBytes(file.size)}. The limit is 5 MB.`);
      setPicked({ name: file.name, size: file.size, uri: file.uri });
    } catch {
      setError('Could not open the file picker.');
    }
  };

  const overwriteNaukri = (
    name: string,
    size: number,
    hash: string | undefined,
    onDone: () => void,
    payload?: Record<string, unknown>
  ) =>
    openReceipt({
      id: 'sync-resume',
      title: 'Replace resume on Naukri',
      subtitle: 'The resume on your live Naukri profile is overwritten.',
      slideLabel: 'Slide to sync resume',
      fallbackButtonLabel: 'Confirm: sync resume to Naukri',
      verifiedTitle: 'Resume synced',
      tone: 'attention',
      payload,
      onSettled: (outcome) => {
        if (outcome.status === 'failed') return;
        setPicked(null);
        setStatus(outcome.message);
      },
      details: [
        { label: 'File', value: name },
        { label: 'Size', value: formatBytes(size), tnum: true },
        ...(hash ? [{ label: 'SHA-256', value: hash, tnum: true }] : []),
      ],
      warningNote: 'The current Naukri resume is replaced.',
      onConfirm: async () => {
        onDone();
        return queued('The hub reports the Naukri result when the run finishes.');
      },
    });

  const upload = () => {
    if (!picked) return;
    const finish = () => {
      setStatus(`${picked.name} passed the checks. Demo mode does not upload it.`);
      setPicked(null);
    };
    const file = { uri: picked.uri, name: picked.name, type: 'application/pdf', size: picked.size };
    if (flags.sync_naukri) overwriteNaukri(picked.name, picked.size, undefined, finish, { file, flags });
    else if (!liveApi) finish();
    else {
      setStatus('Uploading…');
      liveApi
        .uploadResume(file, flags)
        .then(() => {
          setStatus(`${file.name} was uploaded to your server.`);
          setPicked(null);
          return syncNow();
        })
        .catch((failure) => {
          setStatus(undefined);
          setError(failure instanceof Error ? failure.message : 'The server did not answer.');
        });
    }
  };

  return (
    <Screen title="Resume" subtitle="The PDF attached to applications" emptyTitle="No resume uploaded">
      <HairlineGroup title="Active resume">
        <HairlineRow
          title={resumeMeta.filename || 'No resume on your server'}
          subtitle={resumeMeta.updated_at ? `Updated ${formatRelativeTime(resumeMeta.updated_at)}` : undefined}
        />
        <HairlineRow title="Size" value={formatBytes(resumeMeta.bytes)} tnum />
        <HairlineRow title="Pages" value={resumeMeta.pages > 0 ? String(resumeMeta.pages) : 'Not reported'} tnum />
        <HairlineRow title="SHA-256" value={resumeMeta.sha256_short || '—'} tnum mono />
        <HairlineRow title="Text layer" value={resumeMeta.readable ? 'Readable' : 'Not readable'} />
        <HairlineRow
          title="Naukri sync"
          value={resumeMeta.naukri_synced_at ? formatRelativeTime(resumeMeta.naukri_synced_at) : 'Not reported'}
          tnum
        />
      </HairlineGroup>

      <ActionButton
        label="Sync to Naukri"
        variant="secondary"
        icon={RefreshCw}
        onPress={() =>
          overwriteNaukri(resumeMeta.filename, resumeMeta.bytes, resumeMeta.sha256_short, () =>
            setStatus('Naukri sync queued.')
          )
        }
      />

      <ThemedText variant="title">Skills found</ThemedText>
      {resumeMeta.extracted_skills.length > 0 ? (
        <View style={styles.chips}>
          {resumeMeta.extracted_skills.map((skill) => (
            <StatusChip key={skill} label={skill} tone="neutral" />
          ))}
        </View>
      ) : (
        <ThemedText variant="caption" tone="secondary">
          No extracted skills reported yet.
        </ThemedText>
      )}

      <ThemedText variant="title">Replace resume</ThemedText>
      <ActionButton label="Choose PDF (5 MB max)" variant="secondary" icon={Upload} onPress={() => void pick()} />
      {error ? <Notice tone="danger" text={error} /> : null}
      {picked ? (
        <>
          <ThemedText tnum>{`${picked.name} · ${formatBytes(picked.size)}`}</ThemedText>
          <ToggleRow
            title="Update profile from resume"
            subtitle="Off by default so saved profile facts stay untouched"
            value={flags.update_profile}
            onValueChange={flag('update_profile')}
          />
          <ToggleRow title="Replace search keywords" value={flags.replace_search} onValueChange={flag('replace_search')} />
          <ToggleRow title="Also sync to Naukri" value={flags.sync_naukri} onValueChange={flag('sync_naukri')} />
          <ActionButton label="Upload resume" icon={Upload} onPress={upload} />
        </>
      ) : null}
      {status ? <Notice text={status} /> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
});
