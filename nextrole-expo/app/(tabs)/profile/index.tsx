import { router } from 'expo-router';
import {
  BellRing,
  FileCheck,
  FileCode,
  FileText,
  FolderLock,
  KeyRound,
  ListChecks,
  LogOut,
  Mail,
  MessageCircleQuestion,
  RefreshCw,
  UsersRound,
} from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, asHref, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { useTheme } from '@/theme';
import type { DataAdapterMode } from '@/types';
import { formatClockTime, formatInrLpa } from '@/utils';

import { Card, Chips, Screen, ToggleRow, verified } from '../agent/_layout';

const LINKS = [
  { path: 'editor', title: 'Profile editor', icon: FileCode },
  { path: 'guided', title: 'Guided questions', icon: MessageCircleQuestion },
  { path: 'rules', title: 'Standing answer rules', icon: ListChecks },
  { path: 'resume', title: 'Resume', icon: FileText },
  { path: 'ats', title: 'ATS checker', icon: FileCheck },
  { path: 'vault', title: 'Document vault', icon: FolderLock },
  { path: 'accounts', title: 'Accounts and site logins', icon: UsersRound },
  { path: 'secrets', title: 'Secrets', icon: KeyRound },
  { path: 'naukri-alerts', title: 'Naukri alerts', icon: Mail },
  { path: 'notifications', title: 'Notifications', icon: BellRing },
];

const MODES: DataAdapterMode[] = ['content', 'loading', 'empty', 'stale', 'error'];

export default function ProfileScreen() {
  const {
    profile,
    serverUrl,
    paired,
    lastSyncedAt,
    adapterMode,
    setAdapterMode,
    simulateRollbackOnToggle,
    setSimulateRollbackOnToggle,
    disconnect,
    openReceipt,
    connectionMode,
    hasSavedServer,
    switchToDemoMode,
    switchToLiveMode,
    syncNow,
  } = useAppStore();
  const live = connectionMode === 'live';
  const [syncing, setSyncing] = useState(false);
  const sync = async () => {
    setSyncing(true);
    try {
      await syncNow();
    } finally {
      setSyncing(false);
    }
  };
  const changeMode = async (mode: 'demo' | 'live') => {
    if (mode === connectionMode) return;
    if (mode === 'demo') switchToDemoMode();
    else if (!(await switchToLiveMode())) router.push(asHref('/(auth)/pair'));
  };
  const { resolvedScheme, setColorMode } = useTheme();
  const host = serverUrl.replace(/^https:\/\//, '');

  const confirmDisconnect = () => {
    // In Demo mode the shown address is a sample, so name the saved server instead.
    const target = !live && hasSavedServer ? 'your saved server' : host;
    openReceipt({
      id: 'disconnect',
      title: `Disconnect from ${target}`,
      subtitle: 'This phone forgets the server.',
      slideLabel: 'Slide to disconnect',
      fallbackButtonLabel: 'Confirm: disconnect server',
      verifiedTitle: 'Server disconnected',
      tone: 'danger',
      details: [{ label: 'Server', value: target }],
      warningNote: 'The access token, cached data and drafts are wiped permanently.',
      onConfirm: async () => {
        try {
          await disconnect();
        } catch {
          return { status: 'failed', title: 'Disconnect incomplete', message: 'Try disconnecting again.' };
        }
        router.replace(asHref('/(auth)/pair'));
        return verified('Server disconnected', 'Pair again to continue.');
      },
    });
  };

  return (
    <Screen title="Profile" subtitle="Who you are and how this app connects" back={false} gate={false}>
      {adapterMode === 'loading' || adapterMode === 'error' || adapterMode === 'empty' ? (
        <StatusChip tone="attention" label={`Simulating the ${adapterMode} state on other screens`} />
      ) : null}
      <StatusChip tone={live ? 'verified' : 'neutral'} label={live ? 'Live: your server' : 'Demo: sample data'} />
      <Card>
        {live ? (
          <ThemedText variant="caption" tone="secondary">
            Profile from your server.
          </ThemedText>
        ) : null}
        <ThemedText variant="display">{profile.full_name}</ThemedText>
        <ThemedText tone="secondary">{profile.headline}</ThemedText>
        <ThemedText variant="caption" tone="secondary" tnum>
          {`${profile.location}  ${profile.years_experience} years  ${profile.notice_period_days} days notice`}
        </ThemedText>
        <ThemedText variant="caption" tone="secondary" tnum>
          {`Current ${formatInrLpa(profile.current_ctc_inr)}  Expected ${formatInrLpa(profile.expected_ctc_inr)}`}
        </ThemedText>
      </Card>

      <HairlineGroup title="Server">
        <HairlineRow title="Address" value={host} />
        <HairlineRow title="Connection" value={live ? 'Paired' : paired ? 'Demo' : 'Not paired'} />
        <HairlineRow title="Last synced" value={formatClockTime(lastSyncedAt)} tnum />
      </HairlineGroup>

      <Chips<'demo' | 'live'>
        label="Data source"
        options={[
          { value: 'demo', label: 'Demo' },
          { value: 'live', label: hasSavedServer ? 'Live' : 'Pair a server' },
        ]}
        value={connectionMode}
        onChange={(mode) => void changeMode(mode)}
      />
      <ActionButton label="Sync now" variant="quiet" icon={RefreshCw} loading={syncing} onPress={() => void sync()} />

      <HairlineGroup title="Manage">
        {LINKS.map((link) => (
          <HairlineRow
            key={link.path}
            title={link.title}
            icon={link.icon}
            onPress={() => router.push(asHref(`/(tabs)/profile/${link.path}`))}
          />
        ))}
      </HairlineGroup>

      <Chips<'dark' | 'light'>
        label="Appearance"
        options={[
          { value: 'dark', label: 'Dark 60/30/10' },
          { value: 'light', label: 'Light' },
        ]}
        value={resolvedScheme}
        onChange={setColorMode}
      />

      {live ? null : (
        <>
      <Chips<DataAdapterMode>
        label="Mock state simulator"
        options={MODES.map((m) => ({ value: m, label: m }))}
        value={adapterMode}
        onChange={setAdapterMode}
      />
      <ToggleRow
        title="Simulate failed saves"
        subtitle="Instant switches roll back with an error"
        value={simulateRollbackOnToggle}
        onValueChange={setSimulateRollbackOnToggle}
      />
        </>
      )}

      <ActionButton label="Disconnect server" variant="danger" icon={LogOut} onPress={confirmDisconnect} />
    </Screen>
  );
}
