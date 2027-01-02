import { router } from 'expo-router';
import { Search } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { StyleSheet, Switch, View } from 'react-native';

import { ActionButton, asHref, HairlineGroup, HairlineRow, HeroHeader, ScreenScroll, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { PlatformName } from '@/types';
import { platformLabel } from '@/utils';

import { ChipRow, DataGate, goBack, useIsLive, useServerFirst } from '../home/_layout';
import { TextField } from './_layout';

type SearchKind = 'multi' | 'linkedin' | 'career' | 'posts';

const KINDS: Array<{ value: SearchKind; label: string; note: string }> = [
  { value: 'multi', label: 'Multi-board', note: 'Searches the boards you switch on.' },
  { value: 'linkedin', label: 'LinkedIn', note: 'Searches LinkedIn job listings.' },
  { value: 'career', label: 'Career scan', note: 'Scans company career pages.' },
  { value: 'posts', label: 'Hiring posts', note: 'Looks for posts from people who are hiring.' },
];

const BOARDS: PlatformName[] = ['linkedin', 'naukri', 'indeed', 'wellfound'];

const toggle = <T,>(list: T[], value: T) =>
  list.includes(value) ? list.filter((v) => v !== value) : [...list, value];

export default function SearchScreen() {
  const { colors } = useTheme();
  const { profile, automationStatus, toggleAutomationDryRun, openReceipt, liveApi, syncNow } = useAppStore();
  const live = useIsLive();
  const request = useServerFirst();
  const [kind, setKind] = useState<SearchKind>('multi');
  const [roles, setRoles] = useState<string[]>(profile.target_roles.slice(0, 1));
  const [location, setLocation] = useState(profile.preferred_locations[0] ?? '');
  const [boards, setBoards] = useState<PlatformName[]>(['linkedin', 'naukri']);
  const [result, setResult] = useState<string | null>(null);

  // Live: the profile arrives after the screen opens.
  useEffect(() => {
    if (!liveApi) return;
    setRoles((list) => (list.length ? list : profile.target_roles.slice(0, 1)));
    setLocation((value) => value || (profile.preferred_locations[0] ?? ''));
  }, [liveApi, profile.target_roles, profile.preferred_locations]);

  const problem =
    roles.length === 0
      ? 'Pick at least one role.'
      : kind === 'multi' && boards.length === 0
        ? 'Switch on at least one board.'
        : null;

  const setLive = (next: boolean) => {
    if (!next) {
      toggleAutomationDryRun(true);
      return;
    }
    openReceipt({
      id: 'enable_live_sends',
      title: 'Turn on live sends',
      subtitle: 'Later applications and messages really leave your accounts.',
      slideLabel: 'Slide to turn on',
      fallbackButtonLabel: 'Turn on live sends',
      verifiedTitle: 'Live sends on',
      tone: 'danger',
      details: [{ label: 'Applies to', value: 'The whole app, not only this search' }],
      onConfirm: async () => {
        toggleAutomationDryRun(false);
        return { status: 'verified', title: 'Live sends on', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });
  };

  const startLive = async () => {
    if (!liveApi) return;
    const where = location.trim() || undefined;
    try {
      const reply = await (kind === 'multi'
        ? liveApi.callTool('global_search', { query: roles[0], location: where, sites: boards, dry_run: true })
        : kind === 'linkedin'
          ? liveApi.callTool('search_jobs', { query: roles[0], location: where, save: true })
          : kind === 'career'
            ? liveApi.callTool('career_scan')
            : liveApi.callTool('scan_hiring_posts', { dry_run: true }));
      setResult(
        typeof reply?.run_id === 'string'
          ? `Search is running on your server for ${roles[0]}. See Runs.`
          : `Search finished. ${Array.isArray(reply?.jobs) ? reply.jobs.length : 0} jobs returned.`
      );
      await syncNow();
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'The server did not answer.');
    }
  };

  const launch = () =>
    request.run('search', () => {
      if (liveApi) return void startLive();
      setResult(
        `${KINDS.find((k) => k.value === kind)?.label} search checked. This build uses sample data, so no run was started.`
      );
    });

  return (
    <ScreenScroll header={<HeroHeader title="Search jobs" onBack={goBack} />}>
      <DataGate emptyTitle="Search is not set up" emptyMessage="Add target roles to your profile first.">
        <View style={styles.stack}>
          <ChipRow options={KINDS} selected={[kind]} onPress={setKind} />
          <ThemedText variant="caption" tone="secondary">
            {KINDS.find((k) => k.value === kind)?.note}
          </ThemedText>
        </View>

        <View style={styles.stack}>
          <ThemedText variant="title">Roles</ThemedText>
          <ChipRow
            options={profile.target_roles.map((role) => ({ value: role, label: role }))}
            selected={roles}
            onPress={(role) => setRoles((list) => toggle(list, role))}
          />
        </View>

        <View style={styles.stack}>
          <TextField label="Location" placeholder="City or Remote" value={location} onChangeText={setLocation} />
          <ChipRow
            options={profile.preferred_locations.map((place) => ({ value: place, label: place }))}
            selected={[location]}
            onPress={setLocation}
          />
        </View>

        {kind === 'multi' ? (
          <HairlineGroup title="Boards">
            {BOARDS.map((board) => (
              <HairlineRow
                key={board}
                title={platformLabel(board)}
                trailing={
                  <Switch
                    accessibilityLabel={`Search ${platformLabel(board)}`}
                    value={boards.includes(board)}
                    onValueChange={() => setBoards((list) => toggle(list, board))}
                    trackColor={{ true: colors.accent, false: colors.borderStrong }}
                    thumbColor={colors.inkPrimary}
                  />
                }
              />
            ))}
          </HairlineGroup>
        ) : null}

        <HairlineGroup footer="Searching only reads listings. Nothing is sent.">
          <HairlineRow
            title="Live sends"
            subtitle={automationStatus.real_actions_allowed ? 'Off means practice mode' : 'Blocked by your server'}
            trailing={
              <Switch
                accessibilityLabel="Live sends"
                value={live}
                disabled={!automationStatus.real_actions_allowed}
                onValueChange={setLive}
                trackColor={{ true: colors.danger, false: colors.borderStrong }}
                thumbColor={colors.inkPrimary}
              />
            }
          />
        </HairlineGroup>

        {problem ? (
          <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
            {problem}
          </ThemedText>
        ) : null}
        <ActionButton
          label="Start search"
          icon={Search}
          loading={request.busy !== null}
          disabled={problem !== null}
          onPress={launch}
        />
        {result ? (
          <View style={styles.stack}>
            <ThemedText tone="secondary" accessibilityLiveRegion="polite">
              {result}
            </ThemedText>
            <ActionButton label="See runs" variant="quiet" onPress={() => router.push(asHref('/(tabs)/home/runs'))} />
          </View>
        ) : null}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  stack: { gap: spacing.s1 },
});
