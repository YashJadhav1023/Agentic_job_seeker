import * as DocumentPicker from 'expo-document-picker';
import { Image } from 'expo-image';
import { FileUp, Send, Unlink } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { StyleSheet, Switch, View } from 'react-native';

import {
  ActionButton,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StatusChip,
  ThemedText,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { WhatsAppContactStatus } from '@/types';
import { afterSave, formatClockTime } from '@/utils';

import { DataGate, goBack, Panel, useIsLive, useServerFirst } from '../home/_layout';
import { TextField } from './_layout';

const CONTACT: Record<WhatsAppContactStatus, { label: string; tone: StatusTone }> = {
  new: { label: 'Not messaged', tone: 'neutral' },
  sent: { label: 'Sent', tone: 'accent' },
  replied: { label: 'Replied', tone: 'accent' },
  optout: { label: 'Opted out', tone: 'neutral' },
  no_whatsapp: { label: 'No WhatsApp', tone: 'neutral' },
  failed: { label: 'Failed', tone: 'danger' },
};

const PAIR_STEPS = [
  'Open WhatsApp on your phone.',
  'Go to Linked devices, then Link a device.',
  'Scan the QR code, or choose “Link with phone number” and type this code.',
];

export default function WhatsAppScreen() {
  const { colors } = useTheme();
  const { whatsAppStatus: status, updateWhatsAppSettings, unlinkWhatsApp, openReceipt, liveApi, syncNow } =
    useAppStore();
  const live = useIsLive();
  const save = useServerFirst();
  const { settings } = status;
  const [template, setTemplate] = useState(settings.template);
  const [cap, setCap] = useState(String(settings.daily_cap));
  const [delay, setDelay] = useState(String(settings.delay_sec));
  const [code, setCode] = useState(settings.default_country_code);
  const [note, setNote] = useState<string | null>(null);
  const [phone, setPhone] = useState('');
  const [pairing, setPairing] = useState<{ code?: string; qr?: string; note?: string }>({});

  // Live settings arrive after the screen opens.
  useEffect(() => {
    if (!liveApi) return;
    setTemplate(settings.template);
    setCap(String(settings.daily_cap));
    setDelay(String(settings.delay_sec));
    setCode(settings.default_country_code);
  }, [liveApi, settings.template, settings.daily_cap, settings.delay_sec, settings.default_country_code]);

  const link = async () => {
    if (!liveApi) return;
    setNote(null);
    try {
      const reply = await liveApi.callTool('whatsapp_link', phone.trim() ? { phone: phone.trim() } : {});
      const text = (key: string) => (typeof reply?.[key] === 'string' ? (reply[key] as string) : undefined);
      setPairing({ code: text('code'), qr: text('qr'), note: text('note') });
      if (reply?.state === 'linked') await syncNow();
    } catch (error) {
      setNote(error instanceof Error ? error.message : 'The server did not answer.');
    }
  };

  const waiting = status.contacts.filter((c) => c.status === 'new').length;
  const count = Math.min(waiting, Math.max(0, settings.daily_cap - status.sent_today));
  const consent = settings.recipients_expect_my_message;

  const settingsError =
    !template.trim()
      ? 'Write a message template.'
      : !/^[1-9]\d*$/.test(cap) || !/^\d+$/.test(delay)
        ? 'Daily cap and delay must be whole numbers, and the cap at least 1.'
        : !/^\+\d{1,4}$/.test(code)
          ? 'Enter a country code such as +91.'
          : null;

  const blocked = !status.gateway_online
    ? 'The WhatsApp gateway is offline.'
    : !status.linked
      ? 'Link WhatsApp first.'
      : !consent
        ? 'Confirm consent to unlock sending.'
        : count === 0
          ? 'No one left to message today.'
          : null;

  const pickFile = async () => {
    const picked = await DocumentPicker.getDocumentAsync({
      type: ['text/csv', 'text/comma-separated-values', 'text/vcard', 'text/x-vcard'],
    }).catch(() => null);
    if (!picked) setNote('The file picker could not open.');
    else if (!picked.canceled && liveApi) {
      const file = picked.assets[0];
      try {
        const reply = (await liveApi.importWhatsAppNumbers({
          uri: file.uri,
          name: file.name,
          type: file.mimeType ?? 'text/csv',
          size: file.size,
        })) as Record<string, unknown> | null;
        setNote(`Found ${String(reply?.found ?? 0)} numbers, ${String(reply?.new ?? 0)} new. Nothing was sent.`);
        await syncNow();
      } catch (error) {
        setNote(error instanceof Error ? error.message : 'The server did not answer.');
      }
    } else if (!picked.canceled) {
      setNote(`Selected ${picked.assets[0]?.name}. This build uses sample data, so no contacts were imported.`);
    }
  };

  const send = () =>
    openReceipt({
      id: 'whatsapp_send',
      title: `Send ${count} WhatsApp ${count === 1 ? 'message' : 'messages'}`,
      subtitle: live ? 'Messages leave your WhatsApp and cannot be recalled.' : 'Practice run. No messages are sent.',
      slideLabel: 'Slide to send',
      fallbackButtonLabel: `Send ${count} ${count === 1 ? 'message' : 'messages'}`,
      verifiedTitle: 'Messages sent',
      tone: 'accent',
      payload: { limit: count },
      details: [
        { label: 'Recipients', value: String(count), tnum: true },
        { label: 'Template', value: settings.template },
        { label: 'Delay between messages', value: `${settings.delay_sec} s`, tnum: true },
        { label: 'Consent', value: 'Recipients expect this message' },
        { label: 'Mode', value: live ? 'Live send' : 'Practice', tone: live ? 'danger' : 'default' },
      ],
      warningNote: 'People messaged in the last 30 days are not messaged again.',
      onConfirm: async () => ({
        status: 'queued',
        title: 'Queued — waiting for proof',
        message: live ? 'Waiting for the gateway to confirm delivery.' : 'Practice run queued. No messages are sent.',
        ctaLabel: 'Done',
      }),
    });

  const unlink = () =>
    openReceipt({
      id: 'whatsapp_unlink',
      title: 'Unlink WhatsApp',
      subtitle: 'You will need to pair again with a QR code or 8-character code.',
      slideLabel: 'Slide to unlink',
      fallbackButtonLabel: 'Unlink WhatsApp',
      verifiedTitle: 'WhatsApp unlinked',
      tone: 'danger',
      details: [{ label: 'Linked account', value: status.account_label ?? 'Unknown' }],
      onConfirm: async () => {
        unlinkWhatsApp();
        return { status: 'verified', title: 'WhatsApp unlinked', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });

  return (
    <ScreenScroll header={<HeroHeader title="WhatsApp" onBack={goBack} />}>
      <DataGate emptyTitle="WhatsApp is not set up" emptyMessage="Reload after your hub’s gateway starts.">
        <Panel>
          <View style={styles.chips}>
            <StatusChip
              tone={status.gateway_online ? 'verified' : 'danger'}
              label={status.gateway_online ? 'Gateway online' : 'Gateway offline'}
            />
            <StatusChip tone={status.linked ? 'verified' : 'attention'} label={status.linked ? 'Linked' : 'Not linked'} />
            {liveApi ? null : <StatusChip label={status.webhook_active ? 'Replies tracked' : 'Replies not tracked'} />}
          </View>
          <ThemedText tone="secondary" tnum>
            {`${status.sent_today} of ${settings.daily_cap} sent today, ${status.replied_count} replied`}
          </ThemedText>
          {status.linked ? (
            <>
              <ThemedText selectable tnum>
                {status.account_label}
              </ThemedText>
              <ActionButton label="Unlink WhatsApp" icon={Unlink} variant="quiet" onPress={unlink} />
            </>
          ) : (
            <View style={styles.stack}>
              {PAIR_STEPS.map((step, i) => (
                <ThemedText key={step} tnum>{`${i + 1}. ${step}`}</ThemedText>
              ))}
              {status.pairing_code ? (
                <ThemedText variant="display" mono tnum selectable>
                  {status.pairing_code}
                </ThemedText>
              ) : null}
              {status.pairing_expires_at ? (
                <ThemedText variant="caption" tone="secondary" tnum>
                  {`Code expires at ${formatClockTime(status.pairing_expires_at)}`}
                </ThemedText>
              ) : null}
              {status.qr_hint ? (
                <ThemedText variant="caption" tone="secondary">
                  {status.qr_hint}
                </ThemedText>
              ) : null}
              {liveApi ? (
                <>
                  <TextField
                    label="WhatsApp number with country code (leave empty for a QR code)"
                    keyboardType="phone-pad"
                    value={phone}
                    onChangeText={setPhone}
                  />
                  <ActionButton label="Get pairing code" variant="secondary" onPress={() => void link()} />
                  {pairing.code ? (
                    <ThemedText variant="display" mono tnum selectable>
                      {pairing.code}
                    </ThemedText>
                  ) : null}
                  {pairing.qr ? (
                    <Image source={{ uri: pairing.qr }} cachePolicy="none" style={styles.qr} accessibilityLabel="WhatsApp QR code" />
                  ) : null}
                  {pairing.note ? <ThemedText tone="secondary">{pairing.note}</ThemedText> : null}
                </>
              ) : null}
            </View>
          )}
        </Panel>

        <HairlineGroup title="Consent" footer="Sending stays locked until this is on.">
          <HairlineRow
            title="Recipients expect my message"
            trailing={
              <Switch
                accessibilityLabel="Recipients expect my message"
                value={consent}
                onValueChange={(value) => void updateWhatsAppSettings({ recipients_expect_my_message: value })}
                trackColor={{ true: colors.accent, false: colors.borderStrong }}
                thumbColor={colors.inkPrimary}
              />
            }
          />
        </HairlineGroup>

        <View style={styles.stack}>
          <ThemedText variant="title">Settings</ThemedText>
          <TextField label="Message template" multiline value={template} onChangeText={setTemplate} />
          <TextField label="Daily cap" keyboardType="number-pad" value={cap} onChangeText={setCap} />
          <TextField label="Delay between messages (seconds)" keyboardType="number-pad" value={delay} onChangeText={setDelay} />
          <TextField label="Default country code" keyboardType="phone-pad" value={code} onChangeText={setCode} />
          {settingsError ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {settingsError}
            </ThemedText>
          ) : null}
          <ActionButton
            label="Save settings"
            variant="secondary"
            disabled={settingsError !== null}
            loading={save.busy !== null}
            onPress={() =>
              save.run('settings', () =>
                afterSave(
                  updateWhatsAppSettings({
                    template: template.trim(),
                    daily_cap: Number(cap),
                    delay_sec: Number(delay),
                    default_country_code: code,
                  }),
                  (saved) => setNote(saved ? 'Settings saved.' : 'Settings were not saved.')
                )
              )
            }
          />
        </View>

        <HairlineGroup title="Contacts">
          {status.contacts.map((contact) => (
            <HairlineRow
              key={contact.id}
              title={contact.name}
              subtitle={contact.role ? `${contact.role} at ${contact.company}` : [contact.phone, contact.company].filter(Boolean).join('  ')}
              trailing={<StatusChip tone={CONTACT[contact.status].tone} label={CONTACT[contact.status].label} />}
              accessibilityLabel={`${contact.name}, ${contact.company}, ${CONTACT[contact.status].label}`}
            />
          ))}
        </HairlineGroup>

        <ActionButton label="Import contacts file" icon={FileUp} variant="secondary" onPress={() => void pickFile()} />
        {note ? (
          <ThemedText tone="secondary" accessibilityLiveRegion="polite">
            {note}
          </ThemedText>
        ) : null}
        {blocked ? (
          <ThemedText variant="caption" tone="secondary">
            {blocked}
          </ThemedText>
        ) : null}
        <ActionButton
          label={count > 0 ? `Send messages (${count})` : 'Send messages'}
          icon={Send}
          disabled={blocked !== null}
          onPress={send}
        />
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  stack: { gap: spacing.s1 },
  qr: { width: '100%', aspectRatio: 1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
});
