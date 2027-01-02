import Constants from 'expo-constants';
import { router } from 'expo-router';
import {
  BellRing,
  Cpu,
  Download,
  FileCheck,
  FileCode,
  FileText,
  FolderLock,
  KeyRound,
  LayoutGrid,
  ListChecks,
  LogOut,
  Mail,
  MessageCircleQuestion,
  RefreshCw,
  ShieldCheck,
  UsersRound,
} from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { getInstalledBuild } from '@/api/updater';
import { ActionButton, asHref, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { radius, spacing, useTheme } from '@/theme';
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
  { path: 'accounts', title: 'Site logins & Gmail', icon: UsersRound },
  { path: 'secrets', title: 'AI keys & secrets', icon: KeyRound },
  { path: 'naukri-alerts', title: 'Naukri alerts', icon: Mail },
  { path: 'notifications', title: 'Phone alerts', icon: BellRing },
  { path: 'updates', title: 'Check for updates', icon: Download },
];

const MODES: DataAdapterMode[] = ['content', 'loading', 'empty', 'stale', 'error'];

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'NR';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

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
    configuredAi,
    loginsNeedingYou,
  } = useStoreSelector(
    (s) => ({
      profile: s.profile,
      serverUrl: s.serverUrl,
      paired: s.paired,
      lastSyncedAt: s.lastSyncedAt,
      adapterMode: s.adapterMode,
      setAdapterMode: s.setAdapterMode,
      simulateRollbackOnToggle: s.simulateRollbackOnToggle,
      setSimulateRollbackOnToggle: s.setSimulateRollbackOnToggle,
      disconnect: s.disconnect,
      openReceipt: s.openReceipt,
      connectionMode: s.connectionMode,
      hasSavedServer: s.hasSavedServer,
      switchToDemoMode: s.switchToDemoMode,
      switchToLiveMode: s.switchToLiveMode,
      syncNow: s.syncNow,
      configuredAi: s.secrets.filter((x) => x.group === 'AI Models' && x.configured).length,
      loginsNeedingYou: s.siteAccounts.filter((a) => a.state === 'needs_sign_in' || a.state === 'unfinished').length,
    }),
    shallowEqual
  );
  const { colors, resolvedScheme, setColorMode } = useTheme();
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

  const host = serverUrl.replace(/^https?:\/\//, '');
  const metaParts = [
    profile.location.trim() || null,
    profile.years_experience > 0 ? `${profile.years_experience} yrs exp` : null,
    profile.notice_period_days > 0 ? `${profile.notice_period_days}d notice` : null,
  ].filter(Boolean);

  const installed = getInstalledBuild();
  const appVersion = installed.versionName;
  const buildCode = installed.versionCode || 1;
  const buildSha =
    typeof Constants.expoConfig?.extra?.buildSha === 'string'
      ? Constants.expoConfig.extra.buildSha
      : 'local';

  const confirmDisconnect = () => {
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
      {__DEV__ && (adapterMode === 'loading' || adapterMode === 'error' || adapterMode === 'empty') ? (
        <StatusChip tone="attention" label={`Simulating the ${adapterMode} state on other screens`} />
      ) : null}

      <Card>
        <View style={styles.identity}>
          <View style={[styles.avatar, { backgroundColor: colors.accentSoft }]}>
            <ThemedText variant="title" color={colors.accentInk}>
              {initialsOf(profile.full_name)}
            </ThemedText>
          </View>
          <View style={styles.identityText}>
            <ThemedText variant="title" numberOfLines={2}>
              {profile.full_name.trim() || 'Your profile'}
            </ThemedText>
            <ThemedText variant="caption" tone="secondary" numberOfLines={2}>
              {profile.headline.trim() || 'Add your headline in the profile editor'}
            </ThemedText>
          </View>
        </View>
        {metaParts.length > 0 ? (
          <ThemedText variant="caption" tone="secondary" tnum>
            {metaParts.join(' · ')}
          </ThemedText>
        ) : null}
        <HairlineGroup>
          <HairlineRow
            title="Current CTC"
            value={profile.current_ctc_inr > 0 ? formatInrLpa(profile.current_ctc_inr) : 'Not set'}
            tnum
          />
          <HairlineRow
            title="Expected CTC"
            value={profile.expected_ctc_inr > 0 ? formatInrLpa(profile.expected_ctc_inr) : 'Not set'}
            tnum
          />
        </HairlineGroup>
      </Card>

      <HairlineGroup title="Server">
        <HairlineRow title="Address" value={host || 'Not paired'} mono />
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

      <HairlineGroup title="Safety & AI">
        <HairlineRow
          title="AI provider keys"
          subtitle={configuredAi > 0 ? `${configuredAi} configured` : 'No AI keys set yet'}
          icon={Cpu}
          onPress={() => router.push(asHref('/(tabs)/profile/secrets'))}
        />
        <HairlineRow
          title="Safety & sending rules"
          subtitle={profile.safety.dry_run_default ? 'Practice mode on by default' : 'Live sends enabled'}
          icon={ShieldCheck}
          onPress={() => router.push(asHref('/(tabs)/profile/rules'))}
        />
        <HairlineRow
          title="Menu"
          subtitle="All features, search and developer tools"
          icon={LayoutGrid}
          onPress={() => router.push(asHref('/(tabs)/more'))}
        />
      </HairlineGroup>

      <HairlineGroup title="Manage">
        {LINKS.map((link) => (
          <HairlineRow
            key={link.path}
            title={link.title}
            icon={link.icon}
            trailing={
              link.path === 'accounts' && loginsNeedingYou > 0 ? (
                <StatusChip tone="attention" label={`${loginsNeedingYou} need you`} tnum />
              ) : undefined
            }
            onPress={() => router.push(asHref(`/(tabs)/profile/${link.path}`))}
          />
        ))}
      </HairlineGroup>

      <Chips<'light' | 'dark'>
        label="Appearance"
        options={[
          { value: 'light', label: 'Ivory Light' },
          { value: 'dark', label: 'Forest Dark' },
        ]}
        value={resolvedScheme}
        onChange={setColorMode}
      />

      {__DEV__ && !live ? (
        <Card>
          <ThemedText variant="caption" tone="secondary">
            Developer simulator (DEV builds only)
          </ThemedText>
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
        </Card>
      ) : null}

      <ActionButton label="Disconnect server" variant="danger" icon={LogOut} onPress={confirmDisconnect} />

      <ThemedText variant="caption" tone="tertiary" mono tnum style={styles.footer}>
        {`NextRole v${appVersion} · build ${buildCode} · ${buildSha}`}
      </ThemedText>
    </Screen>
  );
}

const styles = StyleSheet.create({
  identity: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  avatar: {
    width: 52,
    height: 52,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  identityText: { flex: 1, minWidth: 0, gap: 2 },
  footer: { textAlign: 'center', paddingTop: spacing.s1 },
});
