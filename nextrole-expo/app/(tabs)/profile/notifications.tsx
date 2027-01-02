import * as Linking from 'expo-linking';
import * as Notifications from 'expo-notifications';
import { BellRing, ExternalLink, RotateCw, Send, Settings, Smartphone } from 'lucide-react-native';
import React, { useCallback, useEffect, useState } from 'react';
import { AppState, Platform, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  HairlineGroup,
  HairlineRow,
  RecessedBottomSheet,
  StatusChip,
  ThemedText,
} from '@/components';
import { registerFcmToken, requestPushPermission } from '@/notifications/pushHandler';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing } from '@/theme';
import { formatRelativeTime } from '@/utils';

import { Card, Field, Notice, Screen, verified } from '../agent/_layout';

type PermissionState = 'unknown' | 'granted' | 'denied';
type RegState = 'idle' | 'registering' | 'registered' | 'failed';

function isAllowedAlertUrl(raw: string, allowNtfy = false): boolean {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') return true;
    return allowNtfy && parsed.protocol === 'ntfy:';
  } catch {
    return false;
  }
}

export default function NotificationsScreen() {
  const { notificationStatus, rotateNtfyTopic, openReceipt, liveApi, syncNow, markSecretConfigured } = useStoreSelector(
    (s) => ({
      notificationStatus: s.notificationStatus,
      rotateNtfyTopic: s.rotateNtfyTopic,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
      markSecretConfigured: s.markSecretConfigured,
    }),
    shallowEqual
  );
  const { ntfy, telegram, fcm, last_test } = notificationStatus;
  const [test, setTest] = useState(last_test);
  const [ntfyReady, setNtfyReady] = useState(ntfy.configured);
  const [note, setNote] = useState<string>();
  const [noteTone, setNoteTone] = useState<'neutral' | 'attention' | 'danger'>('neutral');
  const [busy, setBusy] = useState(false);

  const [permission, setPermission] = useState<PermissionState>('unknown');
  const [regState, setRegState] = useState<RegState>('idle');
  const [ntfySetup, setNtfySetup] = useState<{
    topic?: string;
    subscribe_url?: string;
    install_url?: string;
    fdroid_url?: string;
    web_url?: string;
  } | null>(null);
  const [channelResults, setChannelResults] = useState<Record<string, boolean> | null>(null);

  const [telegramSheet, setTelegramSheet] = useState(false);
  const [telegramToken, setTelegramToken] = useState('');
  const [telegramError, setTelegramError] = useState<string>();

  const shownTest = liveApi ? last_test : test;
  const shownNtfy = liveApi ? ntfy.configured : ntfyReady;

  const readPermission = useCallback(async () => {
    try {
      const result = await Notifications.getPermissionsAsync();
      const granted = (result as { granted?: boolean }).granted === true;
      setPermission(granted ? 'granted' : 'denied');
    } catch {
      setPermission('unknown');
    }
  }, []);

  useEffect(() => {
    void readPermission();
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') void readPermission();
    });
    return () => sub.remove();
  }, [readPermission]);

  const showNote = (text: string, tone: 'neutral' | 'attention' | 'danger' = 'neutral') => {
    setNote(text);
    setNoteTone(tone);
  };

  const askPermission = async () => {
    const granted = await requestPushPermission(false);
    setPermission(granted ? 'granted' : 'denied');
    if (granted) {
      showNote('Notifications allowed on this phone.');
    } else {
      showNote('Notifications are off. Turn them on in Android settings.', 'attention');
    }
  };

  const register = async () => {
    if (!liveApi) {
      setRegState('registered');
      return showNote('Demo mode: no push token was sent to the server.');
    }
    setBusy(true);
    setRegState('registering');
    showNote('Registering this phone…');
    try {
      await registerFcmToken(liveApi);
      await syncNow();
      setRegState('registered');
      showNote('Device registration requested. Send a test alert to confirm delivery.');
    } catch (error) {
      setRegState('failed');
      showNote(error instanceof Error ? error.message : 'Could not register this phone.', 'danger');
    } finally {
      setBusy(false);
    }
  };

  const setupNtfy = async () => {
    if (!liveApi) {
      setNtfyReady(true);
      setNtfySetup({
        topic: 'nr-demo-topic',
        install_url: 'https://play.google.com/store/apps/details?id=io.heckel.ntfy',
        fdroid_url: 'https://f-droid.org/packages/io.heckel.ntfy/',
      });
      return;
    }
    setBusy(true);
    setNtfySetup(null);
    try {
      const r = (await liveApi.setupNtfy(false)) as Record<string, unknown> | null;
      const subscribeUrl = typeof r?.subscribe_url === 'string' ? r.subscribe_url : '';
      let opened = false;
      if (subscribeUrl && isAllowedAlertUrl(subscribeUrl, true)) {
        try {
          await Linking.openURL(subscribeUrl);
          opened = true;
        } catch {
          opened = false;
        }
      }
      if (!opened && r) {
        setNtfySetup({
          topic: typeof r.topic === 'string' ? r.topic : undefined,
          subscribe_url: subscribeUrl || undefined,
          install_url: typeof r.install_url === 'string' ? r.install_url : 'https://play.google.com/store/apps/details?id=io.heckel.ntfy',
          fdroid_url: typeof r.fdroid_url === 'string' ? r.fdroid_url : 'https://f-droid.org/packages/io.heckel.ntfy/',
          web_url: typeof r.web_url === 'string' ? r.web_url : undefined,
        });
      } else {
        showNote('Opened ntfy to finish subscribing.');
      }
      await syncNow();
    } catch (error) {
      showNote(error instanceof Error ? error.message : 'ntfy setup failed.', 'danger');
    } finally {
      setBusy(false);
    }
  };

  const sendTest = async () => {
    if (!liveApi) {
      setChannelResults({ fcm: true, ntfy: shownNtfy, telegram: telegram.configured });
      setTest({ at: new Date().toISOString(), sent: true, message: 'Test alert accepted (demo).' });
      showNote('Sent. Check your phone (demo).');
      return;
    }
    setBusy(true);
    setChannelResults(null);
    try {
      const r = (await liveApi.testNotification()) as Record<string, unknown> | null;
      const sent = r?.sent === true;
      const channelsRaw = r?.channels;
      if (typeof channelsRaw === 'object' && channelsRaw !== null) {
        const parsed: Record<string, boolean> = {};
        for (const [k, v] of Object.entries(channelsRaw as Record<string, unknown>)) {
          parsed[k] = v === true;
        }
        setChannelResults(parsed);
      }
      showNote(
        sent ? 'Sent. Check your phone.' : String(r?.message ?? 'The test alert was not sent.'),
        sent ? 'neutral' : 'danger'
      );
      await syncNow();
    } catch (error) {
      showNote(error instanceof Error ? error.message : 'Test failed.', 'danger');
    } finally {
      setBusy(false);
    }
  };

  const saveTelegram = async () => {
    const token = telegramToken.trim();
    if (!token) return setTelegramError('Paste the bot token from @BotFather.');
    setTelegramError(undefined);
    const ok = await markSecretConfigured('telegram_bot_token', token);
    if (ok === false) {
      setTelegramError('Could not save Telegram bot token.');
      return;
    }
    setTelegramToken('');
    setTelegramSheet(false);
    showNote('Telegram bot token saved. Add your chat ID in your server profile under notifications.');
    await syncNow();
  };

  const rotate = () =>
    openReceipt({
      id: 'ntfy-rotate',
      title: 'Rotate ntfy topic',
      subtitle: 'Anyone subscribed to the old topic stops getting alerts.',
      slideLabel: 'Slide to rotate topic',
      fallbackButtonLabel: 'Confirm: rotate ntfy topic',
      verifiedTitle: 'Topic rotated',
      tone: 'danger',
      details: [{ label: 'Current topic', value: ntfy.topic_hint }],
      warningNote: 'Subscribe to the new topic on every device.',
      onConfirm: async () => {
        rotateNtfyTopic();
        return verified('Topic rotated', 'The old topic no longer receives alerts.');
      },
    });

  const channelStatusText = (channel: 'fcm' | 'ntfy' | 'telegram', on: boolean) => {
    if (channelResults && channel in channelResults) {
      return channelResults[channel] ? 'Sent' : on ? 'Failed' : channel === 'telegram' ? 'Not linked' : 'Not set up';
    }
    return on ? 'Ready' : 'Not set up';
  };

  const channelBadge = (channel: 'fcm' | 'ntfy' | 'telegram', on: boolean) => {
    const label = channelStatusText(channel, on);
    const tone =
      label === 'Sent' || label === 'Ready'
        ? 'verified'
        : label === 'Failed'
          ? 'danger'
          : 'neutral';
    return <StatusChip tone={tone} label={label} />;
  };

  const openUrl = (url?: string) => {
    if (!url || !isAllowedAlertUrl(url)) {
      if (url) showNote('That link is not a valid web address.', 'attention');
      return;
    }
    void Linking.openURL(url).catch(() => showNote('Could not open that link.', 'attention'));
  };

  return (
    <Screen title="Phone alerts" subtitle="Get a pop-up when a form or login waits for you">
      {permission === 'denied' ? (
        <Card>
          <Notice
            tone="attention"
            text="Notifications are off for NextRole on this device. Allow them so urgent waits reach you."
          />
          <View style={styles.row}>
            <ActionButton label="Allow notifications" onPress={() => void askPermission()} style={styles.flex} />
            {Platform.OS === 'android' ? (
              <ActionButton
                label="Android settings"
                variant="secondary"
                icon={Settings}
                onPress={() => void Linking.openSettings()}
              />
            ) : null}
          </View>
        </Card>
      ) : permission === 'granted' ? (
        <StatusChip tone="verified" label="Phone notification permission: Allowed" />
      ) : null}

      <HairlineGroup title="Channels">
        <HairlineRow
          title="NextRole app (FCM)"
          subtitle={`${fcm.devices} registered ${fcm.devices === 1 ? 'device' : 'devices'}`}
          icon={Smartphone}
          trailing={channelBadge('fcm', fcm.configured && fcm.devices > 0)}
        />
        <HairlineRow
          title="ntfy"
          subtitle={[ntfy.server, ntfy.topic_hint].filter(Boolean).join('\n') || 'Backup alerts through a free app'}
          icon={BellRing}
          trailing={channelBadge('ntfy', shownNtfy)}
        />
        <HairlineRow
          title="Telegram"
          subtitle={telegram.configured ? 'Bot linked' : 'Link a Telegram bot token'}
          icon={Send}
          trailing={channelBadge('telegram', telegram.configured)}
          onPress={!telegram.configured ? () => setTelegramSheet(true) : undefined}
        />
      </HairlineGroup>

      {regState === 'registered' ? (
        <Notice text="This device token is registered with the server. Send a test alert to confirm delivery." />
      ) : regState === 'failed' ? (
        <Notice tone="danger" text="This device could not register. Check your connection and retry." />
      ) : null}

      <ActionButton
        label={regState === 'failed' ? 'Retry device registration' : 'Register this phone'}
        variant="secondary"
        icon={Smartphone}
        loading={busy && regState === 'registering'}
        onPress={() => void register()}
      />

      {!telegram.configured ? (
        <ActionButton
          label="Link Telegram bot"
          variant="secondary"
          icon={Send}
          onPress={() => setTelegramSheet(true)}
        />
      ) : null}

      {shownNtfy ? (
        <ActionButton label="Rotate ntfy topic" variant="secondary" icon={RotateCw} onPress={rotate} />
      ) : (
        <ActionButton
          label="Set up ntfy backup alerts"
          variant="secondary"
          icon={BellRing}
          loading={busy && regState !== 'registering'}
          onPress={() => void setupNtfy()}
        />
      )}

      {ntfySetup ? (
        <Card>
          <ThemedText variant="title">ntfy 2-step setup</ThemedText>
          <ThemedText strong>1. Install the free open-source app ntfy.</ThemedText>
          <View style={styles.row}>
            <ActionButton
              label="Google Play"
              variant="secondary"
              icon={ExternalLink}
              onPress={() => openUrl(ntfySetup.install_url)}
              style={styles.flex}
            />
            <ActionButton
              label="F-Droid"
              variant="secondary"
              icon={ExternalLink}
              onPress={() => openUrl(ntfySetup.fdroid_url)}
              style={styles.flex}
            />
          </View>
          <ThemedText strong>2. Open ntfy, tap +, choose Subscribe to topic, and enter:</ThemedText>
          {ntfySetup.topic ? (
            <ThemedText mono selectable>
              {ntfySetup.topic}
            </ThemedText>
          ) : null}
          {ntfySetup.web_url ? (
            <ThemedText variant="caption" tone="secondary" selectable>
              {ntfySetup.web_url}
            </ThemedText>
          ) : null}
        </Card>
      ) : null}

      <ActionButton label="Send test alert" icon={BellRing} loading={busy} onPress={() => void sendTest()} />
      {note ? <Notice tone={noteTone} text={note} /> : null}

      <HairlineGroup title="Last test">
        <HairlineRow
          title={shownTest.message}
          subtitle={shownTest.at ? formatRelativeTime(shownTest.at) : undefined}
          trailing={
            shownTest.at ? (
              <StatusChip tone={shownTest.sent ? 'verified' : 'danger'} label={shownTest.sent ? 'Sent' : 'Failed'} />
            ) : undefined
          }
        />
      </HairlineGroup>

      <Card>
        <ThemedText strong>If alerts arrive late</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          Some phones delay background apps. On Android, set Battery → Unrestricted for NextRole and ntfy. Every enabled channel receives the same alert at the same time.
        </ThemedText>
      </Card>

      <RecessedBottomSheet visible={telegramSheet} onClose={() => setTelegramSheet(false)}>
        <ThemedText variant="title">Link Telegram</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          Create a bot with @BotFather and paste its token. Then add your chat ID in your server profile under notifications.
        </ThemedText>
        <Field
          label="Telegram bot token"
          value={telegramToken}
          onChangeText={setTelegramToken}
          error={telegramError}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
        />
        <ActionButton label="Save bot token" icon={Send} onPress={() => void saveTelegram()} />
      </RecessedBottomSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
