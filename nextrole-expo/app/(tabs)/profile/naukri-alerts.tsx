import * as Linking from 'expo-linking';
import { ChevronDown, ChevronUp, ExternalLink, RefreshCw, X } from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { layout, spacing, useTheme } from '@/theme';
import { formatRelativeTime } from '@/utils';

import { Card, Field, Notice, Screen, ToggleRow } from '../agent/_layout';

// Accept only whole, direct Naukri listings. Never follow tracking redirects,
// pass query parameters to the browser, or send pasted mail to the server.
const LISTING_RE = /^https:\/\/(?:www\.)?naukri\.com(?::443)?\/job-listings-([a-zA-Z0-9_.-]+)-(\d+)\/?(?:[?#].*)?$/;

interface ExtractedLink {
  id: string;
  title: string;
  url: string;
}

function extractNaukriLinks(text: string): ExtractedLink[] {
  const seen = new Set<string>();
  const out: ExtractedLink[] = [];
  for (const token of text.split(/\s+/)) {
    const cleaned = token.replace(/^[<(\[]/, '').replace(/[>)\].,]+$/, '');
    const match = LISTING_RE.exec(cleaned);
    if (!match) continue;
    const [, slug, id] = match;
    if (seen.has(id)) continue;
    seen.add(id);
    out.push({
      id,
      title: slug.replace(/-/g, ' ').replace(/\s+/g, ' ').trim(),
      url: `https://www.naukri.com/job-listings-${slug}-${id}`,
    });
  }
  return out;
}

function syncFeedback(last: Record<string, unknown> | null): string | undefined {
  if (!last) return undefined;
  const status = typeof last.status === 'string' ? last.status : '';
  const saved = Number(last.saved ?? 0);
  const links = last.links !== undefined ? Number(last.links) : undefined;
  switch (status) {
    case 'paused':
      return 'Import paused. Check automatic mode and the discovery limit.';
    case 'setup_required':
      return 'Check your Gmail connection and enable alerts again.';
    case 'unavailable':
      return 'Gmail could not be reached. Check your connection and try again.';
    case 'partial':
      return `Import stopped early. Added ${saved} to Review.`;
    case 'ok':
      if (links === 0) {
        return 'No direct links found. For tracking links, open the job yourself and paste its final address.';
      }
      if (saved === 0) {
        return 'No new matches. Known jobs and jobs outside your filters are skipped.';
      }
      return `Added ${saved} to Review. Open each listing on your phone.`;
    default:
      if (typeof last.error === 'string' && last.error) return last.error;
      return status ? `Server answered: ${status.replace(/_/g, ' ')}.` : undefined;
  }
}

export default function NaukriAlertsScreen() {
  const { naukriAlerts, toggleNaukriAlerts, liveApi, syncNow, lastErrorBanner } = useStoreSelector(
    (s) => ({
      naukriAlerts: s.naukriAlerts,
      toggleNaukriAlerts: s.toggleNaukriAlerts,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
      lastErrorBanner: s.lastErrorBanner,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const [note, setNote] = useState<string>();
  const [syncing, setSyncing] = useState(false);
  const [syncedAt, setSyncedAt] = useState(naukriAlerts.last_synced_at);
  const [rawEmail, setRawEmail] = useState('');
  const [howOpen, setHowOpen] = useState(false);
  const [linkError, setLinkError] = useState<string>();
  const [serverMeta, setServerMeta] = useState<{
    configured?: boolean;
    account_changed?: boolean;
    last_sync?: Record<string, unknown> | null;
  }>({});
  const timer = useRef<ReturnType<typeof setTimeout>>();

  useEffect(() => () => clearTimeout(timer.current), []);

  const fetchAlertMeta = useCallback(async () => {
    if (!liveApi) return;
    try {
      const reply = (await liveApi.naukriAlerts()) as Record<string, unknown> | null;
      if (!reply) return;
      setServerMeta({
        configured: typeof reply.configured === 'boolean' ? reply.configured : undefined,
        account_changed: reply.account_changed === true,
        last_sync: typeof reply.last_sync === 'object' && reply.last_sync !== null ? (reply.last_sync as Record<string, unknown>) : null,
      });
    } catch {
      // Keep store summary visible if optional metadata fetch fails.
    }
  }, [liveApi]);

  useEffect(() => {
    void fetchAlertMeta();
  }, [fetchAlertMeta]);

  const links = useMemo(() => extractNaukriLinks(rawEmail), [rawEmail]);
  const gmailConfigured = serverMeta.configured !== false;
  const accountChanged = serverMeta.account_changed === true;
  const lastFeedback = useMemo(() => syncFeedback(serverMeta.last_sync ?? null), [serverMeta.last_sync]);

  const sync = () => {
    if (liveApi) {
      setSyncing(true);
      setNote(undefined);
      liveApi
        .syncNaukriAlerts()
        .then((reply) => {
          const r = (reply ?? {}) as Record<string, unknown>;
          setServerMeta((prev) => ({ ...prev, last_sync: r }));
          setNote(syncFeedback(r) ?? `Checked ${Number(r.checked ?? 0)} emails, saved ${Number(r.saved ?? 0)} jobs.`);
          return syncNow();
        })
        .catch((error) => setNote(error instanceof Error ? error.message : 'The server did not answer.'))
        .finally(() => setSyncing(false));
      return;
    }
    setSyncing(true);
    timer.current = setTimeout(() => {
      setSyncing(false);
      setSyncedAt(new Date().toISOString());
      setNote('Mock sync finished. In live mode, up to 20 recent Naukri emails are checked.');
    }, 800);
  };

  const openListing = async (url: string) => {
    setLinkError(undefined);
    let safe = false;
    try {
      const parsed = new URL(url);
      safe = parsed.protocol === 'https:' || parsed.protocol === 'http:';
    } catch {
      safe = false;
    }
    if (!safe) {
      setLinkError('That listing link is not a valid web address.');
      return;
    }
    try {
      await Linking.openURL(url);
    } catch {
      setLinkError('Could not open that listing in your browser.');
    }
  };

  const shownLastSync = liveApi ? naukriAlerts.last_synced_at : syncedAt;

  return (
    <Screen title="Naukri alerts" subtitle="Import jobs from alert emails or paste links">
      <Card>
        <ToggleRow
          title="Use Gmail for Naukri jobs"
          subtitle="Reads up to 20 recent Naukri emails in your linked Gmail"
          value={naukriAlerts.enabled}
          disabled={liveApi !== null && !gmailConfigured && !naukriAlerts.enabled}
          onValueChange={toggleNaukriAlerts}
        />
      </Card>

      {liveApi && !gmailConfigured ? (
        <Notice tone="attention" text="Connect Gmail in Accounts & site logins to turn automatic alerts on." />
      ) : null}
      {liveApi && accountChanged ? (
        <Notice
          tone="attention"
          text="Your Gmail account changed. Turn this off and on again to allow the new account."
        />
      ) : null}
      {note ? <Notice text={note} /> : lastFeedback ? <Notice text={lastFeedback} /> : null}
      {liveApi && lastErrorBanner ? <Notice tone="danger" text={lastErrorBanner} /> : null}
      {!naukriAlerts.enabled && gmailConfigured ? (
        <Notice text="Automatic sync is off. You can still sync by hand or paste links below." />
      ) : null}

      <HairlineGroup title="Last sync">
        <HairlineRow title="Synced" value={shownLastSync ? formatRelativeTime(shownLastSync) : 'Never'} tnum />
        <HairlineRow title="Imported last time" value={String(naukriAlerts.last_imported_count)} tnum />
        {liveApi ? null : <HairlineRow title="Unread alerts" value={String(naukriAlerts.unread_alerts)} tnum />}
      </HairlineGroup>

      <ActionButton
        label={syncing ? 'Syncing alerts…' : 'Import now'}
        icon={RefreshCw}
        loading={syncing}
        disabled={liveApi !== null && (!gmailConfigured || accountChanged)}
        onPress={sync}
      />

      <Card>
        <View style={styles.pasteHead}>
          <ThemedText variant="title">Or paste job links</ThemedText>
          {rawEmail ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Clear pasted text"
              hitSlop={spacing.s2}
              onPress={() => setRawEmail('')}
            >
              <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
            </Pressable>
          ) : null}
        </View>
        <Field
          label="Alert email text"
          placeholder="Paste the text of a Naukri alert email"
          value={rawEmail}
          onChangeText={setRawEmail}
          max={32000}
          height={120}
          autoCorrect={false}
          spellCheck={false}
          autoCapitalize="none"
          multiline
        />
        <ThemedText variant="caption" tone="secondary">
          Pasted text stays on this phone. Only direct naukri.com/job-listings- links are extracted; tracking redirects are ignored.
        </ThemedText>
        {linkError ? <Notice tone="danger" text={linkError} /> : null}
        {rawEmail.trim().length > 0 && links.length === 0 ? (
          <Notice
            tone="attention"
            text="No direct listing found. If your email uses a tracking link, open the job in your browser and copy the address starting with https://www.naukri.com/job-listings-"
          />
        ) : null}
        {links.length > 0 ? (
          <HairlineGroup title={`${links.length} ${links.length === 1 ? 'job' : 'jobs'} found`}>
            {links.map((item) => (
              <HairlineRow
                key={item.id}
                title={item.title || `Job ${item.id}`}
                subtitle={`www.naukri.com · ${item.id}`}
                trailing={<StatusChip tone="verified" label="Open" />}
                onPress={() => void openListing(item.url)}
                icon={ExternalLink}
              />
            ))}
          </HairlineGroup>
        ) : null}
      </Card>

      <Card>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: howOpen }}
          onPress={() => setHowOpen((open) => !open)}
          style={styles.disclosure}
        >
          <ThemedText strong style={styles.flex}>
            How this works
          </ThemedText>
          {howOpen ? (
            <ChevronUp size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          ) : (
            <ChevronDown size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          )}
        </Pressable>
        {howOpen ? (
          <ThemedText variant="caption" tone="secondary">
            While automatic alerts are on, Gmail replaces web search on Naukri, even while web search is paused. Only matching direct links go to Review. Your emails keep their read or unread state, and nothing is submitted. Turn it off to go back to web search after any cooldown.
          </ThemedText>
        ) : null}
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  pasteHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  disclosure: { flexDirection: 'row', alignItems: 'center', minHeight: layout.minTouchTarget - spacing.s2 },
  flex: { flex: 1 },
});
