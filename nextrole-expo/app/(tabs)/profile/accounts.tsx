import { router } from 'expo-router';
import { LogIn, Mail, Unlink } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';

import { ActionButton, asHref, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { formatRelativeTime, platformLabel } from '@/utils';

import { Card, Field, Notice, Screen, verified } from '../agent/_layout';

const PLATFORMS = ['linkedin', 'naukri', 'indeed'] as const;

// Mock run ids for the sign-in browser session.
const SIGN_IN_RUN: Record<(typeof PLATFORMS)[number], string> = {
  linkedin: 'run-2027-0101-b2',
  naukri: 'signin-naukri',
  indeed: 'signin-indeed',
};

const SITE_STATE = {
  signed_in: { label: 'Signed in', tone: 'verified' },
  saved: { label: 'Saved', tone: 'neutral' },
  needs_sign_in: { label: 'Needs sign-in', tone: 'attention' },
  unfinished: { label: 'Unfinished', tone: 'attention' },
} as const;

export default function AccountsScreen() {
  const { accountsOverview, siteAccounts, unlinkPlatform, openReceipt, liveApi } = useAppStore();
  const [user, setUser] = useState(accountsOverview.gmail.user);
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<{ user?: string; password?: string }>({});
  const [signInError, setSignInError] = useState<string>();

  // The saved address arrives after the screen opens in Live mode.
  useEffect(() => {
    if (liveApi && accountsOverview.gmail.user) setUser(accountsOverview.gmail.user);
  }, [liveApi, accountsOverview.gmail.user]);

  const signIn = async (platform: (typeof PLATFORMS)[number]) => {
    if (!liveApi) return router.push(asHref(`/attention/wait/${SIGN_IN_RUN[platform]}`));
    setSignInError(undefined);
    try {
      const reply = (await liveApi.browserSession(platform, 'inapp')) as { run_id?: string } | null;
      if (!reply?.run_id) return setSignInError('The server did not open a sign-in window.');
      router.push(asHref(`/attention/wait/${encodeURIComponent(reply.run_id)}`));
    } catch (error) {
      setSignInError(error instanceof Error ? error.message : 'The server did not answer.');
    }
  };

  const unlink = (platform: (typeof PLATFORMS)[number]) => {
    const name = platformLabel(platform);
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
    const next = {
      user: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(user.trim()) ? undefined : 'Enter an email address.',
      password: password.trim() ? undefined : 'Enter the app password.',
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
      payload: { email: user.trim(), password },
      onSettled: () => setPassword(''),
      details: [
        { label: 'Account', value: user.trim() },
        { label: 'SMTP check', value: 'test=true' },
        { label: 'App password', value: 'Hidden' },
      ],
      onConfirm: async () => {
        setPassword('');
        return verified('Gmail saved', 'Mock SMTP check passed. The password is never shown again.');
      },
    });
  };

  return (
    <Screen title="Accounts" subtitle="Sessions the agent can use">
      <ThemedText variant="title" accessibilityRole="header">
        Job platforms
      </ThemedText>
      {PLATFORMS.map((platform) => {
        const linked = accountsOverview.platforms[platform];
        const name = platformLabel(platform);
        return (
          <Card key={platform}>
            <ThemedText strong>{name}</ThemedText>
            <StatusChip tone={linked ? 'verified' : 'attention'} label={linked ? 'Session saved' : 'Not signed in'} />
            <ActionButton
              label={linked ? `Sign in to ${name} again` : `Sign in to ${name}`}
              variant="secondary"
              icon={LogIn}
              onPress={() => void signIn(platform)}
            />
            {linked ? <ActionButton label={`Unlink ${name}`} variant="quiet" icon={Unlink} onPress={() => unlink(platform)} /> : null}
          </Card>
        );
      })}

      {signInError ? <Notice tone="danger" text={signInError} /> : null}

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
        <Field label="Gmail address" value={user} onChangeText={setUser} error={errors.user} keyboardType="email-address" autoCapitalize="none" />
        <Field
          label="New app password"
          value={password}
          onChangeText={setPassword}
          error={errors.password}
          secureTextEntry
          autoCapitalize="none"
          autoComplete="off"
          textContentType="none"
        />
        <ActionButton label="Test and save" icon={Mail} onPress={saveGmail} />
      </Card>

      <HairlineGroup title="Site accounts" footer="No emails, passwords or cookies are shown here.">
        {siteAccounts.map((account) => (
          <HairlineRow
            key={account.id}
            title={account.platform_label}
            subtitle={`${account.host}\n${SITE_STATE[account.state].label}, ${account.source === 'created_by_app' ? 'created by the app' : 'signed in by you'}\n${account.detail}`}
            trailing={<StatusChip tone={SITE_STATE[account.state].tone} label={formatRelativeTime(account.updated_at)} tnum />}
          />
        ))}
      </HairlineGroup>
    </Screen>
  );
}
