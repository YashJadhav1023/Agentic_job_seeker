import * as Linking from 'expo-linking';
import { CheckCircle2, ExternalLink, RefreshCw, ShieldCheck } from 'lucide-react-native';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import {
  EXPECTED_DOWNLOAD_PREFIX,
  EXPECTED_PACKAGE_NAME,
  fetchLatestUpdate,
  getInstalledBuild,
  PINNED_SIGNER_SHA256,
  type UpdateMetadata,
} from '@/api/updater';
import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { spacing } from '@/theme';
import { formatBytes } from '@/utils';

import { Card, Notice, Screen } from '../agent/_layout';

const RELEASES_PAGE_URL =
  'https://github.com/YashJadhav1023/Agentic_job_seeker/releases/tag/latest';

type Stage = 'idle' | 'checking' | 'current' | 'available' | 'untrusted' | 'error';

function safeDownloadUrl(raw?: string): string {
  if (raw && raw.startsWith(EXPECTED_DOWNLOAD_PREFIX)) return raw;
  return RELEASES_PAGE_URL;
}

export default function UpdatesScreen() {
  const installed = getInstalledBuild();

  const [stage, setStage] = useState<Stage>('idle');
  const [release, setRelease] = useState<UpdateMetadata | null>(null);
  const [message, setMessage] = useState<string>();
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const check = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setStage('checking');
    setMessage(undefined);
    setRelease(null);

    const result = await fetchLatestUpdate(controller.signal);
    if (controller.signal.aborted) return;

    if (result.status === 'untrusted') {
      setStage('untrusted');
      setMessage(result.message);
      return;
    }
    if (result.status === 'error') {
      setStage('error');
      setMessage(result.message);
      return;
    }
    setRelease(result.metadata ?? null);
    setMessage(result.message);
    setStage(result.status === 'update_available' ? 'available' : 'current');
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  const openUrl = (url: string, fallbackMessage: string) => {
    void Linking.openURL(url).catch(() => setMessage(fallbackMessage));
  };

  const openReleaseAsset = () => {
    openUrl(safeDownloadUrl(release?.downloadUrl), 'Could not open the release link in your browser.');
  };

  const openReleasesPage = () => {
    openUrl(RELEASES_PAGE_URL, 'Could not open the GitHub Releases page in your browser.');
  };

  const busy = stage === 'checking';

  return (
    <Screen title="App updates" subtitle="Signed Android releases from GitHub" gate={false}>
      <HairlineGroup title="Installed vs latest">
        <HairlineRow
          title="Current version"
          value={`v${installed.versionName} (${installed.versionCode || 'dev'})`}
          tnum
        />
        <HairlineRow
          title="Latest release"
          value={
            release
              ? `v${release.versionName} (${release.versionCode})`
              : stage === 'checking'
                ? 'Checking…'
                : 'Not checked'
          }
          tnum
        />
        {release?.size ? <HairlineRow title="Download size" value={formatBytes(release.size)} tnum /> : null}
        <HairlineRow title="Package" value={EXPECTED_PACKAGE_NAME} mono />
        <HairlineRow
          title="Signer pin"
          value={`${PINNED_SIGNER_SHA256.slice(0, 10)}…${PINNED_SIGNER_SHA256.slice(-6)}`}
          mono
        />
      </HairlineGroup>

      {stage === 'current' ? (
        <Card>
          <StatusChip tone="verified" label="Up to date" />
          <ThemedText>{message ?? `Build ${installed.versionCode} is the latest release.`}</ThemedText>
        </Card>
      ) : null}

      {stage === 'available' && release ? (
        <Card>
          <StatusChip tone="attention" label="New version available" />
          {release.changelog ? (
            <View style={styles.notes}>
              <ThemedText strong>What changed</ThemedText>
              <ThemedText variant="caption" tone="secondary">
                {release.changelog}
              </ThemedText>
            </View>
          ) : null}
          {release.sha256 ? (
            <ThemedText variant="caption" tone="tertiary" mono selectable>
              {`SHA-256 ${release.sha256.slice(0, 16)}…${release.sha256.slice(-8)}`}
            </ThemedText>
          ) : null}
          <Notice
            tone="neutral"
            text="In-app cryptographic verification and APK package installer are not yet bundled as native modules. Download the signed APK from the official GitHub Release in your browser; Android verifies the signing certificate on install."
          />
          <View style={styles.actions}>
            <ActionButton
              label="Download from GitHub Release"
              icon={ShieldCheck}
              onPress={openReleaseAsset}
            />
            <ActionButton
              label="View release notes"
              variant="secondary"
              icon={ExternalLink}
              onPress={openReleasesPage}
            />
          </View>
        </Card>
      ) : null}

      {message && stage !== 'current' ? (
        <Notice tone={stage === 'error' || stage === 'untrusted' ? 'danger' : 'neutral'} text={message} />
      ) : null}

      <View style={styles.actions}>
        <ActionButton
          label={stage === 'checking' ? 'Checking…' : 'Check for updates'}
          variant={stage === 'available' ? 'quiet' : 'primary'}
          icon={stage === 'current' ? CheckCircle2 : RefreshCw}
          loading={busy}
          onPress={() => void check()}
        />
        <ActionButton
          label="Open releases page"
          variant="secondary"
          icon={ExternalLink}
          onPress={openReleasesPage}
        />
      </View>

      <ThemedText variant="caption" tone="secondary">
        Metadata is checked against the pinned signing certificate and repo release origin. Never install an APK from outside this repository.
      </ThemedText>
    </Screen>
  );
}

const styles = StyleSheet.create({
  notes: { gap: spacing.micro },
  actions: { gap: spacing.s1 },
});
