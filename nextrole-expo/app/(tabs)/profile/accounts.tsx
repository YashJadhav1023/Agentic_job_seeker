import { router } from 'expo-router';
import { ChevronDown, ChevronUp, ExternalLink, LogIn, Mail, Search, ShieldCheck, Unlink, X } from 'lucide-react-native';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Linking, Pressable, StyleSheet, TextInput, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  RecessedBottomSheet,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';
import type { SiteAccount } from '@/types';
import { formatRelativeTime, platformLabel } from '@/utils';

import { Card, Field, Notice, Screen, verified } from '../agent/_layout';

const PLATFORMS = ['linkedin', 'naukri', 'indeed'] as const;
type PlatformId = (typeof PLATFORMS)[number];

const SIGN_IN_RUN: Record<PlatformId, string> = {
  linkedin: 'run-2027-0101-b2',
  naukri: 'signin-naukri',
  indeed: 'signin-indeed',
};

type EffectiveState = 'signed_in' | 'saved' | 'needs_sign_in' | 'unfinished';

interface DisplayLogin {
  id: string;
  label: string;
  host: string;
  isBoard: boolean;
  board?: PlatformId;
  state: EffectiveState;
  sourceLabel?: string;
  evidenceAt?: string;
  detail: string;
  canSignIn: boolean;
}

const STATE_META: Record<EffectiveState, { label: string; tone: 'verified' | 'neutral' | 'attention' }> = {
  signed_in: { label: 'Signed in', tone: 'verified' },
  saved: { label: 'Saved, not checked yet', tone: 'neutral' },
  needs_sign_in: { label: 'Needs sign-in', tone: 'attention' },
  unfinished: { label: 'Not finished', tone: 'attention' },
};

function boardOfHost(host: string): PlatformId | undefined {
  const lower = host.toLowerCase();
  for (const id of PLATFORMS) {
    if (lower === id || lower === `${id}.com` || lower.endsWith(`.${id}.com`)) return id;
  }
  return undefined;
}

/** Never claim "Signed in" without an actual timestamp proving the session worked. */
function effectiveStateOf(raw: SiteAccount['state'], updatedAt: string): EffectiveState {
  if (raw === 'signed_in' && !updatedAt.trim()) return 'saved';
  return raw;
}

function isSafeHttpUrl(raw?: string): raw is string {
  if (!raw) return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

export default function AccountsScreen() {
  const { accountsOverview, siteAccounts, unlinkPlatform, openReceipt, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      accountsOverview: s.accountsOverview,
      siteAccounts: s.siteAccounts,
      unlinkPlatform: s.unlinkPlatform,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const [query, setQuery] = useState('');
  const [howOpen, setHowOpen] = useState(false);
  const [selected, setSelected] = useState<DisplayLogin | null>(null);

  const [user, setUser] = useState(accountsOverview.gmail.user);
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<{ user?: string; password?: string }>({});

  const [signInMessage, setSignInMessage] = useState<string>();
  const [signInTone, setSignInTone] = useState<'neutral' | 'attention' | 'danger'>('neutral');
  const [busyPlatform, setBusyPlatform] = useState<PlatformId | null>(null);
  const [vncFallback, setVncFallback] = useState<{ platform: PlatformId; url?: string } | null>(null);
  const cancelPollRef = useRef(false);

  useEffect(() => {
    cancelPollRef.current = false;
    return () => {
      cancelPollRef.current = true;
    };
  }, []);

  useEffect(() => {
    if (liveApi && accountsOverview.gmail.user) setUser(accountsOverview.gmail.user);
  }, [liveApi, accountsOverview.gmail.user]);

  const allLogins = useMemo<DisplayLogin[]>(() => {
    const items: DisplayLogin[] = [];
    const seenBoards = new Set<PlatformId>();

    for (const acc of siteAccounts) {
      const board = boardOfHost(acc.host);
      if (board) seenBoards.add(board);
      const state = effectiveStateOf(acc.state, acc.updated_at);
      items.push({
        id: acc.id,
        label: acc.platform_label,
        host: acc.host,
        isBoard: Boolean(board),
        board,
        state,
        sourceLabel: acc.source === 'created_by_app' ? 'Created by NextRole' : 'You signed in',
        evidenceAt: acc.updated_at || undefined,
        detail: acc.detail,
        canSignIn: Boolean(board),
      });
    }

    for (const board of PLATFORMS) {
      if (seenBoards.has(board)) continue;
      const linked = accountsOverview.platforms[board];
      items.push({
        id: `board:${board}`,
        label: platformLabel(board),
        host: `${board}.com`,
        isBoard: true,
        board,
        state: linked ? 'saved' : 'needs_sign_in',
        detail: linked
          ? 'Session cookies are saved, though nothing has checked them recently.'
          : `You have not signed in to ${platformLabel(board)} yet.`,
        canSignIn: true,
      });
    }

    return items.sort((a, b) => {
      if (a.isBoard !== b.isBoard) return a.isBoard ? -1 : 1;
      const aBoard = a.board ? PLATFORMS.indexOf(a.board) : 99;
      const bBoard = b.board ? PLATFORMS.indexOf(b.board) : 99;
      if (aBoard !== bBoard) return aBoard - bBoard;
      return a.label.localeCompare(b.label);
    });
  }, [siteAccounts, accountsOverview.platforms]);

  const q = query.trim().toLowerCase();
  const filtered = useMemo(
    () => allLogins.filter((l) => !q || `${l.label} ${l.host}`.toLowerCase().includes(q)),
    [allLogins, q]
  );
  const boards = filtered.filter((l) => l.isBoard);
  const companySites = filtered.filter((l) => !l.isBoard);

  const waitingCount = allLogins.filter((l) => l.state === 'needs_sign_in' || l.state === 'unfinished').length;
  const provenCount = allLogins.filter((l) => l.state === 'signed_in').length;
  const savedCount = allLogins.filter((l) => l.state === 'saved').length;
  const totalSummary = [
    provenCount > 0 ? `${provenCount} signed in` : null,
    savedCount > 0 ? `${savedCount} saved, not checked yet` : null,
  ]
    .filter(Boolean)
    .join(', ');

  const openVncFallback = async (platform: PlatformId, knownUrl?: string) => {
    if (!liveApi) return;
    if (isSafeHttpUrl(knownUrl)) {
      try {
        await Linking.openURL(knownUrl);
        return;
      } catch {
        // Fall through to requesting a fresh VNC ticket.
      }
    }
    setSignInTone('neutral');
    setSignInMessage(`Opening VNC fallback for ${platformLabel(platform)}…`);
    try {
      const reply = (await liveApi.browserSession(platform, 'vnc')) as { url?: string } | null;
      const candidate = typeof reply?.url === 'string' && isSafeHttpUrl(reply.url) ? reply.url : accountsOverview.remote_browser_url;
      if (!isSafeHttpUrl(candidate)) {
        setSignInTone('danger');
        setSignInMessage('No valid fallback VNC URL was returned by your server.');
        return;
      }
      setVncFallback({ platform, url: candidate });
      await Linking.openURL(candidate);
    } catch (error) {
      setSignInTone('danger');
      setSignInMessage(error instanceof Error ? error.message : 'Could not open VNC fallback.');
    }
  };

  const signInInApp = async (platform: PlatformId) => {
    setSelected(null);
    if (!liveApi) {
      router.push(asHref(`/attention/wait/${SIGN_IN_RUN[platform]}`));
      return;
    }
    setBusyPlatform(platform);
    setVncFallback(null);
    setSignInTone('neutral');
    setSignInMessage(`Starting in-app sign-in for ${platformLabel(platform)}…`);

    try {
      const reply = (await liveApi.browserSession(platform, 'inapp')) as {
        run_id?: string;
        queued?: boolean;
        position?: number;
        mode?: string;
        url?: string;
      } | null;
      const runId = reply?.run_id;
      if (!runId) {
        setSignInTone('danger');
        setSignInMessage('The server did not start a sign-in session.');
        return;
      }
      if (reply.queued) {
        const pos = reply.position ?? 0;
        setSignInTone('attention');
        setSignInMessage(
          pos > 0
            ? `Waiting in queue (position ${pos}). In-app sign-in opens automatically once ready…`
            : 'Waiting in queue behind another browser task. Opening automatically once ready…'
        );
      }

      // Poll until the browser publishes its attention_id, then open our in-app remote viewer directly.
      for (let attempt = 0; attempt < 40; attempt += 1) {
        if (cancelPollRef.current) return;
        try {
          const info = (await liveApi.browserSessionAttention(runId)) as { attention_id?: number } | null;
          const attentionId = Number(info?.attention_id ?? 0);
          if (attentionId > 0) {
            setSignInMessage(undefined);
            await syncNow();
            router.push(asHref(`/remote-view/${attentionId}`));
            return;
          }
          const runInfo = (await liveApi.run(runId, 1)) as { exit_code?: number | null; state?: string } | null;
          if (runInfo && (runInfo.exit_code !== null && runInfo.exit_code !== undefined || runInfo.state === 'cancelled')) {
            break;
          }
        } catch {
          // Transient error while the browser boots.
        }
        await new Promise((resolve) => setTimeout(resolve, 600));
      }

      setSignInTone('attention');
      setSignInMessage(
        `In-app sign-in for ${platformLabel(platform)} did not become ready in time. You can retry or use the VNC fallback.`
      );
      setVncFallback({
        platform,
        url: typeof reply?.url === 'string' && isSafeHttpUrl(reply.url) ? reply.url : undefined,
      });
    } catch (error) {
      setSignInTone('danger');
      setSignInMessage(error instanceof Error ? error.message : 'The server did not answer.');
    } finally {
      setBusyPlatform(null);
    }
  };

  const unlink = (platform: PlatformId) => {
    const name = platformLabel(platform);
    setSelected(null);
    openReceipt({
      id: `unlink-${platform}`,
      title: `Unlink ${name}`,
      subtitle: 'The saved browser session is wiped.',
      slideLabel: `Slide to unlink ${name}`,
      fallbackButtonLabel: `Confirm: unlink ${name}`,
      verifiedTitle: `${name} unlinked`,
      tone: 'danger',
      details: [{ label: 'Platform', value: name }],
      warningNote: 'You have to sign in again before the next run.',
      onConfirm: async () => {
        unlinkPlatform(platform);
        return verified(`${name} unlinked`, 'The saved session was removed.');
      },
    });
  };

  const saveGmail = () => {
    const cleanPass = password.replace(/\s+/g, '');
    const next = {
      user: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(user.trim()) ? undefined : 'Enter a valid email address.',
      password: cleanPass.length >= 16 ? undefined : 'Use your 16-character Google App Password (no spaces needed).',
    };
    setErrors(next);
    if (next.user || next.password) return;
    openReceipt({
      id: 'gmail-save',
      title: 'Replace Gmail sign-in',
      subtitle: 'The hub tests SMTP first, then overwrites the stored password.',
      slideLabel: 'Slide to test and save',
      fallbackButtonLabel: 'Confirm: test and save Gmail',
      verifiedTitle: 'Gmail saved',
      tone: 'attention',
      payload: { email: user.trim(), password: cleanPass },
      onSettled: () => setPassword(''),
      details: [
        { label: 'Account', value: user.trim() },
        { label: 'SMTP check', value: 'test=true' },
        { label: 'App password', value: 'Hidden' },
      ],
      onConfirm: async () => {
        setPassword('');
        return verified('Gmail saved', 'Demo SMTP check passed. The password is never shown again.');
      },
    });
  };

  return (
    <Screen title="Site logins" subtitle="Job boards, company sites and Gmail">
      <Card>
        <ThemedText variant="title" tnum>
          {waitingCount > 0
            ? `${waitingCount} ${waitingCount === 1 ? 'site needs you' : 'sites need you'}`
            : totalSummary || 'No sign-in saved yet'}
        </ThemedText>
        {waitingCount > 0 && totalSummary ? (
          <ThemedText variant="caption" tone="secondary">
            {totalSummary}
          </ThemedText>
        ) : null}
        <ThemedText variant="caption" tone="tertiary" tnum>
          {`${allLogins.filter((l) => l.isBoard).length} job boards · ${allLogins.filter((l) => !l.isBoard).length} company sites`}
        </ThemedText>
      </Card>

      {signInMessage ? <Notice tone={signInTone} text={signInMessage} /> : null}
      {vncFallback && busyPlatform === null ? (
        <ActionButton
          label={`Retry ${platformLabel(vncFallback.platform)} via VNC fallback`}
          variant="secondary"
          icon={ExternalLink}
          onPress={() => void openVncFallback(vncFallback.platform, vncFallback.url)}
        />
      ) : null}

      <View
        style={[
          styles.searchBar,
          { backgroundColor: colors.surface, borderColor: colors.borderSubtle },
        ]}
      >
        <Search size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder="Search job boards or company sites"
          placeholderTextColor={colors.inkTertiary}
          accessibilityLabel="Search sites"
          autoCorrect={false}
          autoCapitalize="none"
          style={[textVariants.body, styles.searchInput, { color: colors.inkPrimary }]}
        />
        {query ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Clear site search"
            hitSlop={spacing.s2}
            onPress={() => setQuery('')}
          >
            <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          </Pressable>
        ) : null}
      </View>

      {boards.length > 0 ? (
        <HairlineGroup title="Job boards">
          {boards.map((login) => {
            const meta = STATE_META[login.state];
            return (
              <HairlineRow
                key={login.id}
                title={login.label}
                subtitle={[login.evidenceAt ? `Checked ${formatRelativeTime(login.evidenceAt)}` : null, login.detail]
                  .filter(Boolean)
                  .join(' · ')}
                trailing={<StatusChip tone={meta.tone} label={meta.label} />}
                onPress={() => setSelected(login)}
              />
            );
          })}
        </HairlineGroup>
      ) : null}

      {companySites.length > 0 ? (
        <HairlineGroup title="Company sites" footer="No emails, passwords or cookies are shown here.">
          {companySites.map((login) => {
            const meta = STATE_META[login.state];
            return (
              <HairlineRow
                key={login.id}
                title={login.label}
                subtitle={[login.host, login.evidenceAt ? formatRelativeTime(login.evidenceAt) : null]
                  .filter(Boolean)
                  .join(' · ')}
                trailing={<StatusChip tone={meta.tone} label={meta.label} />}
                onPress={() => setSelected(login)}
              />
            );
          })}
        </HairlineGroup>
      ) : !q ? (
        <Card>
          <ThemedText strong>Company sites</ThemedText>
          <ThemedText variant="caption" tone="secondary">
            None yet. A company site appears here after NextRole creates an account on it, or after you sign in while applying.
          </ThemedText>
        </Card>
      ) : null}

      {/* How sign-ins work disclosure */}
      <View style={[styles.disclosureCard, { backgroundColor: colors.surface, borderColor: colors.borderSubtle }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: howOpen }}
          onPress={() => setHowOpen((open) => !open)}
          style={styles.disclosureHead}
        >
          <ShieldCheck size={layout.iconSm} strokeWidth={1.75} color={colors.accentInk} />
          <ThemedText strong style={styles.flex}>
            How sign-ins work
          </ThemedText>
          {howOpen ? (
            <ChevronUp size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          ) : (
            <ChevronDown size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          )}
        </Pressable>
        {howOpen ? (
          <View style={[styles.disclosureBody, { borderTopColor: colors.borderSubtle }]}>
            <ThemedText variant="caption" tone="secondary">
              “Signed in” only appears when a recent check timestamp proved the account worked. Sites can still sign you out later.
            </ThemedText>
            <ThemedText variant="caption" tone="secondary">
              “Saved, not checked yet” means a session exists locally, but nothing has tested it recently.
            </ThemedText>
            <ThemedText variant="caption" tone="secondary">
              All sign-ins happen inside NextRole&apos;s in-app browser viewer. Passwords are never displayed here, and security checks or OTP codes always wait for you.
            </ThemedText>
          </View>
        ) : null}
      </View>

      <ThemedText variant="title" accessibilityRole="header">
        Gmail
      </ThemedText>
      <Card>
        <StatusChip
          tone={accountsOverview.gmail.app_password ? 'verified' : 'attention'}
          label={accountsOverview.gmail.app_password ? 'App password stored' : 'No app password'}
        />
        {accountsOverview.gmail.last_verified_at ? (
          <ThemedText variant="caption" tone="secondary" tnum>
            {`Verified ${formatRelativeTime(accountsOverview.gmail.last_verified_at)}`}
          </ThemedText>
        ) : null}
        <Notice text="Use a 16-character Google App Password (not your normal Gmail password): Google Account → Security → 2-Step Verification → App passwords." />
        <Field
          label="Gmail address"
          value={user}
          onChangeText={setUser}
          error={errors.user}
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <Field
          label="16-char App Password"
          placeholder="xxxx xxxx xxxx xxxx"
          value={password}
          onChangeText={setPassword}
          error={errors.password}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          textContentType="none"
        />
        <ActionButton label="Test and save" icon={Mail} onPress={saveGmail} />
      </Card>

      {/* Per-site detail sheet */}
      <RecessedBottomSheet visible={selected !== null} onClose={() => setSelected(null)}>
        {selected ? (
          <>
            <ThemedText variant="title">{selected.label}</ThemedText>
            <ThemedText variant="caption" tone="secondary" mono>
              {selected.host}
            </ThemedText>
            <StatusChip tone={STATE_META[selected.state].tone} label={STATE_META[selected.state].label} />
            <ThemedText variant="caption" tone="secondary">
              {selected.detail ||
                (selected.state === 'signed_in'
                  ? 'This session worked at the timestamp shown below.'
                  : selected.state === 'saved'
                    ? 'A session exists, though nothing has verified it recently.'
                    : 'Sign in inside the app so NextRole can use this site.')}
            </ThemedText>
            {selected.sourceLabel || selected.evidenceAt ? (
              <HairlineGroup>
                {selected.sourceLabel ? <HairlineRow title="Account" value={selected.sourceLabel} /> : null}
                {selected.evidenceAt ? (
                  <HairlineRow title="Last timestamp" value={formatRelativeTime(selected.evidenceAt)} tnum />
                ) : null}
              </HairlineGroup>
            ) : null}
            {selected.board ? (
              <View style={styles.sheetActions}>
                <ActionButton
                  label={selected.state === 'signed_in' || selected.state === 'saved' ? 'Sign in again (in-app)' : 'Sign in (in-app)'}
                  icon={LogIn}
                  loading={busyPlatform === selected.board}
                  onPress={() => void signInInApp(selected.board!)}
                />
                {selected.state === 'signed_in' || selected.state === 'saved' ? (
                  <ActionButton
                    label={`Unlink ${selected.label}`}
                    variant="quiet"
                    icon={Unlink}
                    onPress={() => unlink(selected.board!)}
                  />
                ) : null}
              </View>
            ) : (
              <Notice text="When an application needs this company site, NextRole pauses and opens a request on Home so you can sign in inside the app." />
            )}
          </>
        ) : null}
      </RecessedBottomSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  searchBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    minHeight: layout.minTouchTarget,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  searchInput: { flex: 1, paddingVertical: spacing.s1 },
  disclosureCard: {
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  disclosureHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    padding: spacing.s2,
    minHeight: layout.minTouchTarget,
  },
  disclosureBody: {
    borderTopWidth: StyleSheet.hairlineWidth,
    padding: spacing.s2,
    gap: spacing.s1,
  },
  sheetActions: { gap: spacing.s1 },
  flex: { flex: 1 },
});
