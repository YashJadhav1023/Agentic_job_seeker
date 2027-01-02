import * as DocumentPicker from 'expo-document-picker';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { AlertTriangle, Eye, FileUp, RefreshCw, Send, Share2, Unlink } from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Pressable,
  ScrollView,
  Share,
  StyleSheet,
  Switch,
  View,
  type NativeSyntheticEvent,
  type TextInputSelectionChangeEventData,
} from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StatusChip,
  ThemedText,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { WhatsAppContactStatus } from '@/types';
import { afterSave, formatClockTime, hapticSelection } from '@/utils';

import { DataGate, Panel, useIsLive } from '../home/_layout';
import { TextField } from './_layout';

function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/(tabs)/jobs'));
}

const CONTACT_META: Record<WhatsAppContactStatus, { label: string; tone: StatusTone }> = {
  new: { label: 'Not messaged', tone: 'neutral' },
  sent: { label: 'Sent', tone: 'verified' },
  replied: { label: 'Replied', tone: 'accent' },
  optout: { label: 'Asked to stop', tone: 'neutral' },
  no_whatsapp: { label: 'Not on WhatsApp', tone: 'neutral' },
  failed: { label: 'Failed', tone: 'danger' },
};

const COUNT_LABELS: Record<string, string> = {
  new: 'Not messaged',
  sent: 'Sent',
  replied: 'Replied',
  failed: 'Failed',
  optout: 'Asked to stop',
  no_whatsapp: 'Not on WhatsApp',
};

const TOKENS = [
  { token: '{name}', label: 'Their name' },
  { token: '{candidate}', label: 'Your name' },
  { token: '{role}', label: 'Role' },
  { token: '{company}', label: 'Company' },
] as const;

const PAIR_STEPS = [
  'Open WhatsApp on your phone.',
  'Go to Linked devices, then Link a device.',
  'Scan the QR code, or choose “Link with phone number” and type the 8-character code.',
];

const IMPORT_TYPES = [
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  'text/csv',
  'text/comma-separated-values',
  'text/plain',
  'text/vcard',
  'text/x-vcard',
];

const POLL_INTERVAL_MS = 4_000;
const LINK_POLL_TIMEOUT_MS = 180_000;

function whatsappGatewayMessage(gatewayError: string): string {
  const err = gatewayError.toLowerCase();
  return err.includes('not activated') || err.includes('503') || err.includes('license')
    ? "WhatsApp messaging isn't activated yet. Finish the one-time license registration on your server, then link your number."
    : 'WhatsApp is temporarily unavailable. Check your server connection and try again.';
}

function countLabel(key: string): string {
  const lower = key.toLowerCase();
  if (COUNT_LABELS[lower]) return COUNT_LABELS[lower];
  if (!key) return 'Other';
  return `${key[0].toUpperCase()}${key.slice(1).replace(/_/g, ' ')}`;
}

interface PreviewDraft {
  to: string;
  name: string;
  message: string;
}

interface PreviewState {
  would_send: number;
  remaining_today: number;
  drafts: PreviewDraft[];
}

export default function WhatsAppScreen() {
  const { colors } = useTheme();
  const {
    whatsAppStatus: status,
    updateWhatsAppSettings,
    unlinkWhatsApp,
    openReceipt,
    liveApi,
    syncNow,
    profile,
  } = useAppStore();
  const live = useIsLive();
  const { settings } = status;

  const [template, setTemplate] = useState(settings.template);
  const [cap, setCap] = useState(String(settings.daily_cap));
  const [delay, setDelay] = useState(String(settings.delay_sec));
  const [code, setCode] = useState(settings.default_country_code);
  const [note, setNote] = useState<string | null>(null);
  const [phone, setPhone] = useState('');
  const [savingSettings, setSavingSettings] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [preview, setPreview] = useState<PreviewState | null>(null);
  const [selection, setSelection] = useState<{ start: number; end: number }>({
    start: settings.template.length,
    end: settings.template.length,
  });

  // Live extra fields from whatsapp_status (gateway_error, configured, raw contact count map)
  const [rawGatewayError, setRawGatewayError] = useState<string>('');
  const [rawCounts, setRawCounts] = useState<Record<string, number> | null>(null);
  const [rawConfigured, setRawConfigured] = useState<boolean | null>(null);

  // Link pairing & 180s polling state
  const [linking, setLinking] = useState(false);
  const [pollSecondsLeft, setPollSecondsLeft] = useState(0);
  const [pairing, setPairing] = useState<{ code?: string; qr?: string; note?: string }>({});
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const mountedRef = useRef(true);
  const pollStartedAtRef = useRef(0);
  const pollingInFlightRef = useRef(false);

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    pollingInFlightRef.current = false;
    if (mountedRef.current) {
      setLinking(false);
      setPollSecondsLeft(0);
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, []);

  // Sync each server setting independently so updating daily cap or consent never clobbers unsaved template edits.
  useEffect(() => {
    if (!liveApi) return;
    setTemplate(settings.template);
  }, [liveApi, settings.template]);
  useEffect(() => {
    if (!liveApi) return;
    setCap(String(settings.daily_cap));
  }, [liveApi, settings.daily_cap]);
  useEffect(() => {
    if (!liveApi) return;
    setDelay(String(settings.delay_sec));
  }, [liveApi, settings.delay_sec]);
  useEffect(() => {
    if (!liveApi) return;
    setCode(settings.default_country_code);
  }, [liveApi, settings.default_country_code]);

  const refreshLiveStatus = useCallback(async () => {
    if (!liveApi) {
      setNote('Sample WhatsApp status refreshed.');
      return;
    }
    try {
      const reply = (await liveApi.callTool('whatsapp_status')) as Record<string, unknown> | null;
      if (!mountedRef.current || !reply) return;
      setRawGatewayError(typeof reply.gateway_error === 'string' ? reply.gateway_error.trim() : '');
      setRawConfigured(typeof reply.configured === 'boolean' ? reply.configured : null);
      if (reply.contacts && typeof reply.contacts === 'object' && !Array.isArray(reply.contacts)) {
        const next: Record<string, number> = {};
        for (const [k, v] of Object.entries(reply.contacts as Record<string, unknown>)) {
          const n = Number(v);
          if (Number.isFinite(n)) next[k] = n;
        }
        setRawCounts(next);
      }
      await syncNow();
    } catch (error) {
      if (mountedRef.current) {
        setNote(error instanceof Error ? error.message : 'The server did not answer.');
      }
    }
  }, [liveApi, syncNow]);

  useEffect(() => {
    if (liveApi) void refreshLiveStatus();
  }, [liveApi, refreshLiveStatus]);

  const startLinkPolling = useCallback(
    (mode: 'code' | 'qr') => {
      if (!liveApi) return;
      if (pollRef.current) clearInterval(pollRef.current);
      pollStartedAtRef.current = Date.now();
      setLinking(true);
      setPollSecondsLeft(Math.ceil(LINK_POLL_TIMEOUT_MS / 1000));

      pollRef.current = setInterval(() => {
        const elapsed = Date.now() - pollStartedAtRef.current;
        const left = Math.max(0, Math.ceil((LINK_POLL_TIMEOUT_MS - elapsed) / 1000));
        if (mountedRef.current) setPollSecondsLeft(left);
        if (elapsed >= LINK_POLL_TIMEOUT_MS) {
          stopPolling();
          if (mountedRef.current) {
            setPairing((prev) => ({ ...prev, code: undefined, qr: undefined }));
            setNote(
              mode === 'code'
                ? 'The code expired after 3 minutes. Request a new pairing code to try again.'
                : 'QR pairing timed out after 3 minutes. Tap “Link with a QR code” to try again.'
            );
          }
          return;
        }
        if (pollingInFlightRef.current) return;
        pollingInFlightRef.current = true;
        const check =
          mode === 'qr'
            ? liveApi.callTool('whatsapp_link', {})
            : liveApi.callTool('whatsapp_status', {});
        void check
          .then(async (reply) => {
            if (!mountedRef.current) return;
            const r = (reply ?? {}) as Record<string, unknown>;
            if (r.state === 'linked' || r.linked === true) {
              stopPolling();
              const label = typeof r.name === 'string' && r.name.trim() ? r.name.trim() : 'your number';
              setPairing({});
              setNote(`Linked as ${label}.`);
              await refreshLiveStatus();
              return;
            }
            if (mode === 'qr') {
              const qrText = typeof r.qr === 'string' && r.qr.trim() ? r.qr : undefined;
              const noteText = typeof r.note === 'string' ? r.note : undefined;
              setPairing((prev) => ({
                ...prev,
                qr: qrText ?? prev.qr,
                note: noteText ?? prev.note,
              }));
            }
          })
          .catch(() => {
            // Transient polling errors keep waiting until the 180s timeout expires.
          })
          .finally(() => {
            pollingInFlightRef.current = false;
          });
      }, POLL_INTERVAL_MS);
    },
    [liveApi, refreshLiveStatus, stopPolling]
  );

  const link = async (mode: 'code' | 'qr') => {
    if (!liveApi) {
      setNote('Sample build: live pairing runs against your connected hub.');
      return;
    }
    const trimmedPhone = phone.trim();
    if (mode === 'code' && !trimmedPhone) {
      setNote('Enter your WhatsApp number with country code to get an 8-character code.');
      return;
    }
    stopPolling();
    setNote(null);
    setLinking(true);
    try {
      const reply = (await liveApi.callTool(
        'whatsapp_link',
        mode === 'code' ? { phone: trimmedPhone } : {}
      )) as Record<string, unknown> | null;
      if (!mountedRef.current) return;
      const text = (key: string) => (typeof reply?.[key] === 'string' ? (reply[key] as string) : undefined);
      if (reply?.state === 'linked') {
        stopPolling();
        setPairing({});
        setNote(`Linked as ${text('name') ?? 'your number'}.`);
        await refreshLiveStatus();
        return;
      }
      if (reply?.error) {
        stopPolling();
        setNote(whatsappGatewayMessage(String(reply.error)));
        return;
      }
      setPairing({ code: text('code'), qr: text('qr'), note: text('note') });
      startLinkPolling(mode);
    } catch (error) {
      stopPolling();
      setNote(error instanceof Error ? error.message : 'The server did not answer.');
    }
  };

  const copyPairingCode = async (rawCode: string) => {
    const clean = rawCode.replace(/-/g, '');
    try {
      await Share.share({ message: clean });
      setNote(`Shared code ${clean}. Long-press the code above to copy directly.`);
    } catch {
      setNote(`Long-press ${rawCode} above to copy it.`);
    }
  };

  const insertToken = (token: string) => {
    hapticSelection();
    const start = Math.max(0, Math.min(selection.start, template.length));
    const end = Math.max(start, Math.min(selection.end, template.length));
    const next = `${template.slice(0, start)}${token}${template.slice(end)}`;
    const cursor = start + token.length;
    setTemplate(next);
    setSelection({ start: cursor, end: cursor });
  };

  const handleSelectionChange = (e: NativeSyntheticEvent<TextInputSelectionChangeEventData>) => {
    setSelection(e.nativeEvent.selection);
  };

  const contactCounts = useMemo<Array<[string, number]>>(() => {
    if (rawCounts && Object.keys(rawCounts).length > 0) {
      return Object.entries(rawCounts);
    }
    const map: Record<string, number> = {};
    for (const c of status.contacts) {
      map[c.status] = (map[c.status] ?? 0) + 1;
    }
    return Object.entries(map);
  }, [rawCounts, status.contacts]);

  const waiting = useMemo(() => {
    if (rawCounts && typeof rawCounts.new === 'number') return rawCounts.new;
    return status.contacts.filter((c) => c.status === 'new').length;
  }, [rawCounts, status.contacts]);

  const count = Math.min(waiting, Math.max(0, settings.daily_cap - status.sent_today));
  const consent = settings.recipients_expect_my_message;

  const settingsError = !template.trim()
    ? 'Write a message template.'
    : !/^[1-9]\d*$/.test(cap) || Number(cap) > 50
      ? 'Daily cap must be a whole number from 1 to 50.'
      : !/^\d+$/.test(delay) || Number(delay) < 5
        ? 'Delay between messages must be a whole number of at least 5 seconds.'
        : !/^\+\d{1,4}$/.test(code)
          ? 'Enter a country code such as +91.'
          : null;

  const blocked = !status.gateway_online
    ? rawGatewayError
      ? whatsappGatewayMessage(rawGatewayError)
      : 'The WhatsApp gateway is offline.'
    : !status.linked
      ? 'Link WhatsApp first.'
      : !consent
        ? 'Confirm consent to unlock sending.'
        : count === 0
          ? 'No one left to message today.'
          : null;

  const pickFile = async () => {
    setUploading(true);
    try {
      const picked = await DocumentPicker.getDocumentAsync({
        type: IMPORT_TYPES,
        copyToCacheDirectory: true,
      }).catch(() => null);
      if (!picked) {
        setNote('The file picker could not open.');
        return;
      }
      if (picked.canceled) return;
      const file = picked.assets[0];
      if (!file) return;
      if (!liveApi) {
        setNote(`Selected ${file.name}. Sample build: no contacts were imported.`);
        return;
      }
      const reply = (await liveApi.importWhatsAppNumbers({
        uri: file.uri,
        name: file.name,
        type: file.mimeType ?? 'application/octet-stream',
        size: file.size,
      })) as Record<string, unknown> | null;
      const found = Number(reply?.found ?? 0);
      const added = Number(reply?.new ?? 0);
      const known = Number(reply?.already_known ?? 0);
      setNote(
        `${found} numbers found: ${added} new, ${known} already in the list. Nothing was sent.`
      );
      await refreshLiveStatus();
    } catch (error) {
      setNote(error instanceof Error ? error.message : 'The server did not answer.');
    } finally {
      if (mountedRef.current) setUploading(false);
    }
  };

  const runPreview = async () => {
    setPreviewBusy(true);
    setNote(null);
    try {
      if (!liveApi) {
        const candidates = status.contacts.filter((c) => c.status === 'new').slice(0, 10);
        const remainingToday = Math.max(0, settings.daily_cap - status.sent_today);
        const drafts: PreviewDraft[] = candidates.map((c) => ({
          to: c.phone.replace(/^\+/, ''),
          name: c.name,
          message: template
            .replace(/\{name\}/g, c.name || 'there')
            .replace(/\{candidate\}/g, profile.full_name || 'Candidate')
            .replace(/\{role\}/g, c.role || 'this role')
            .replace(/\{company\}/g, c.company || 'your team'),
        }));
        setPreview({
          would_send: Math.min(drafts.length, remainingToday),
          remaining_today: remainingToday,
          drafts,
        });
        return;
      }
      const reply = (await liveApi.callTool('whatsapp_send', {
        dry_run: true,
        limit: Math.min(10, Math.max(1, count || 10)),
      })) as Record<string, unknown> | null;
      if (reply?.error) {
        setNote(String(reply.error));
        return;
      }
      const rawDrafts = Array.isArray(reply?.drafts) ? reply.drafts : [];
      setPreview({
        would_send: Number(reply?.would_send ?? rawDrafts.length),
        remaining_today: Number(reply?.remaining_today ?? Math.max(0, settings.daily_cap - status.sent_today)),
        drafts: rawDrafts.map((d) => {
          const item = (d ?? {}) as Record<string, unknown>;
          return {
            to: String(item.to ?? ''),
            name: String(item.name ?? ''),
            message: String(item.message ?? ''),
          };
        }),
      });
    } catch (error) {
      setNote(error instanceof Error ? error.message : 'Could not build preview.');
    } finally {
      if (mountedRef.current) setPreviewBusy(false);
    }
  };

  const saveSettings = async (patch?: Partial<typeof settings>) => {
    setSavingSettings(true);
    try {
      const payload = patch ?? {
        template: template.trim(),
        daily_cap: Math.min(50, Math.max(1, Number(cap))),
        delay_sec: Number(delay),
        default_country_code: code.trim(),
      };
      await afterSave(updateWhatsAppSettings(payload), (saved) =>
        setNote(saved ? 'Settings saved.' : 'Settings were not saved.')
      );
      if (liveApi) await refreshLiveStatus();
    } finally {
      if (mountedRef.current) setSavingSettings(false);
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
        return {
          status: 'verified',
          title: 'WhatsApp unlinked',
          message: 'Confirmed by server response.',
          ctaLabel: 'Done',
        };
      },
    });

  const activePairingCode = pairing.code ?? status.pairing_code;
  const gatewayProblemText = rawGatewayError
    ? whatsappGatewayMessage(rawGatewayError)
    : !status.gateway_online || rawConfigured === false
      ? 'WhatsApp is temporarily unavailable. Check your server connection and try again.'
      : null;

  return (
    <ScreenScroll
      header={
        <HeroHeader
          title="WhatsApp"
          onBack={goBack}
          trailing={
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Refresh WhatsApp status"
              hitSlop={spacing.s1}
              onPress={() => void refreshLiveStatus()}
              style={({ pressed }) => [
                styles.headerIcon,
                { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
              ]}
            >
              <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
            </Pressable>
          }
        />
      }
    >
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

          {gatewayProblemText ? (
            <View
              style={[
                styles.noticeBox,
                { backgroundColor: colors.attentionSoft, borderColor: colors.attentionBorder },
              ]}
            >
              <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <ThemedText variant="caption" tone="attention" style={styles.flex} selectable>
                {gatewayProblemText}
              </ThemedText>
            </View>
          ) : null}

          {status.linked ? (
            <>
              <ThemedText selectable tnum strong>
                {status.account_label || 'Linked account'}
              </ThemedText>
              <ActionButton label="Unlink WhatsApp" icon={Unlink} variant="quiet" onPress={unlink} />
            </>
          ) : (
            <View style={styles.stack}>
              {PAIR_STEPS.map((step, i) => (
                <ThemedText key={step} tnum>{`${i + 1}. ${step}`}</ThemedText>
              ))}
              {activePairingCode ? (
                <View style={styles.codeBox}>
                  <ThemedText variant="display" mono tnum selectable style={styles.pairCode}>
                    {activePairingCode}
                  </ThemedText>
                  <ActionButton
                    label="Copy code"
                    icon={Share2}
                    variant="secondary"
                    onPress={() => void copyPairingCode(activePairingCode)}
                  />
                </View>
              ) : null}
              {status.pairing_expires_at ? (
                <ThemedText variant="caption" tone="secondary" tnum>
                  {`Code expires at ${formatClockTime(status.pairing_expires_at)}`}
                </ThemedText>
              ) : null}
              {pairing.qr ? (
                <View style={styles.qrOuter}>
                  <View style={styles.qrFrame}>
                    <Image
                      source={{ uri: pairing.qr }}
                      cachePolicy="none"
                      style={styles.qr}
                      accessibilityLabel="WhatsApp QR code. Scan with WhatsApp on another phone."
                    />
                  </View>
                </View>
              ) : null}
              {pairing.note ? (
                <ThemedText variant="caption" tone="secondary">
                  {pairing.note}
                </ThemedText>
              ) : null}
              {linking ? (
                <View style={styles.pollRow}>
                  <ThemedText variant="caption" tone="accent" tnum style={styles.flex}>
                    {`Waiting for link confirmation (${pollSecondsLeft}s left)…`}
                  </ThemedText>
                  <ActionButton label="Stop" variant="quiet" dense onPress={stopPolling} />
                </View>
              ) : null}

              <TextField
                label="WhatsApp number with country code"
                placeholder="+91 98765 43210"
                keyboardType="phone-pad"
                value={phone}
                onChangeText={setPhone}
              />
              <View style={styles.actionPair}>
                <ActionButton
                  label="Get pairing code"
                  style={styles.flex}
                  disabled={linking && Boolean(pairing.code)}
                  onPress={() => void link('code')}
                />
                <ActionButton
                  label="Link with QR"
                  variant="secondary"
                  style={styles.flex}
                  disabled={linking}
                  onPress={() => void link('qr')}
                />
              </View>
            </View>
          )}
        </Panel>

        {/* Per-status contact counts */}
        <Panel>
          <ThemedText variant="title" accessibilityRole="header">
            Who to message
          </ThemedText>
          {contactCounts.length === 0 ? (
            <ThemedText tone="secondary">No numbers yet. Add a list to start.</ThemedText>
          ) : (
            <View style={styles.countGrid}>
              {contactCounts.map(([key, value]) => {
                const isFailed = key.toLowerCase() === 'failed' && value > 0;
                return (
                  <View key={key} style={[styles.countCard, { backgroundColor: colors.canvasSunken }]}>
                    <ThemedText
                      variant="title"
                      tnum
                      tone={isFailed ? 'danger' : 'primary'}
                    >
                      {String(value)}
                    </ThemedText>
                    <ThemedText variant="caption" tone={isFailed ? 'danger' : 'secondary'}>
                      {countLabel(key)}
                    </ThemedText>
                  </View>
                );
              })}
            </View>
          )}
          <ActionButton
            label={uploading ? 'Uploading…' : 'Add numbers from a file'}
            icon={FileUp}
            variant="secondary"
            loading={uploading}
            disabled={uploading}
            onPress={() => void pickFile()}
          />
          <ThemedText variant="caption" tone="tertiary" style={styles.center}>
            PDF, Word (.docx), Excel (.xlsx), CSV, vCard, or text
          </ThemedText>
        </Panel>

        <HairlineGroup title="Consent" footer="Sending stays locked until this is on.">
          <HairlineRow
            title="Recipients expect my message"
            subtitle="Only message people who shared their number for this."
            trailing={
              <Switch
                accessibilityLabel="Recipients expect my message"
                value={consent}
                onValueChange={(value) => void saveSettings({ recipients_expect_my_message: value })}
                trackColor={{ true: colors.accent, false: colors.borderStrong }}
                thumbColor={colors.surface}
              />
            }
          />
        </HairlineGroup>

        <View style={styles.stack}>
          <ThemedText variant="title">Your message</ThemedText>
          <TextField
            label="Message template"
            multiline
            value={template}
            onChangeText={setTemplate}
            onSelectionChange={handleSelectionChange}
          />
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.chipScroll}
            keyboardShouldPersistTaps="handled"
          >
            {TOKENS.map((item) => (
              <Pressable
                key={item.token}
                accessibilityRole="button"
                accessibilityLabel={`Insert ${item.label} token ${item.token}`}
                onPress={() => insertToken(item.token)}
                style={({ pressed }) => [
                  styles.tokenChip,
                  {
                    borderColor: colors.borderStrong,
                    backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated,
                  },
                ]}
              >
                <ThemedText variant="caption" mono color={colors.accentInk}>
                  {item.token}
                </ThemedText>
              </Pressable>
            ))}
          </ScrollView>
          <ThemedText variant="caption" tone="tertiary">
            Your resume is attached and a &quot;reply STOP&quot; line is added.
          </ThemedText>

          <HairlineGroup>
            <HairlineRow
              title={`Up to ${settings.daily_cap} a day`}
              subtitle={`${status.sent_today} sent today. Maximum is 50.`}
              trailing={
                <View style={styles.stepper}>
                  <ActionButton
                    label="−5"
                    variant="secondary"
                    dense
                    accessibilityLabel="Decrease daily cap"
                    onPress={() => {
                      const next = Math.max(1, settings.daily_cap - 5);
                      setCap(String(next));
                      void saveSettings({ daily_cap: next });
                    }}
                  />
                  <ActionButton
                    label="+5"
                    variant="secondary"
                    dense
                    accessibilityLabel="Increase daily cap"
                    onPress={() => {
                      const next = Math.min(50, settings.daily_cap + 5);
                      setCap(String(next));
                      void saveSettings({ daily_cap: next });
                    }}
                  />
                </View>
              }
            />
          </HairlineGroup>

          <TextField label="Daily cap (1–50)" keyboardType="number-pad" value={cap} onChangeText={setCap} />
          <TextField
            label="Delay between messages (seconds)"
            keyboardType="number-pad"
            value={delay}
            onChangeText={setDelay}
          />
          <TextField label="Default country code" keyboardType="phone-pad" value={code} onChangeText={setCode} />

          {settingsError ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {settingsError}
            </ThemedText>
          ) : null}
          <ActionButton
            label="Save settings"
            variant="secondary"
            disabled={settingsError !== null || savingSettings}
            loading={savingSettings}
            onPress={() => void saveSettings()}
          />
        </View>

        {status.contacts.length > 0 ? (
          <HairlineGroup title="Recent contacts">
            {status.contacts.map((contact) => (
              <HairlineRow
                key={contact.id}
                title={contact.name}
                subtitle={
                  contact.role
                    ? `${contact.role}${contact.company ? ` at ${contact.company}` : ''}`
                    : [contact.phone, contact.company].filter(Boolean).join(' · ')
                }
                trailing={
                  <StatusChip
                    tone={CONTACT_META[contact.status].tone}
                    label={CONTACT_META[contact.status].label}
                  />
                }
                accessibilityLabel={`${contact.name}, ${contact.company}, ${CONTACT_META[contact.status].label}`}
              />
            ))}
          </HairlineGroup>
        ) : null}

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

        <View style={styles.actionPair}>
          <ActionButton
            label="Preview"
            icon={Eye}
            variant="secondary"
            loading={previewBusy}
            disabled={previewBusy}
            style={styles.flex}
            onPress={() => void runPreview()}
          />
          <ActionButton
            label={count > 0 ? `Send (${count})` : 'Send'}
            icon={Send}
            disabled={blocked !== null}
            style={styles.flex}
            onPress={send}
          />
        </View>

        {preview ? (
          <View style={styles.stack}>
            <ThemedText variant="title" accessibilityRole="header">
              Preview: nothing was sent
            </ThemedText>
            <ThemedText tone="secondary" tnum>
              {`${preview.would_send} would be sent (${preview.remaining_today} left today)`}
            </ThemedText>
            {preview.drafts.length === 0 ? (
              <Panel>
                <ThemedText tone="secondary">No eligible contacts left to preview.</ThemedText>
              </Panel>
            ) : (
              preview.drafts.map((draft, idx) => (
                <Panel key={`${draft.to}-${idx}`}>
                  <ThemedText variant="caption" strong tone="secondary" selectable tnum>
                    {`To +${draft.to}${draft.name ? ` (${draft.name})` : ''}`}
                  </ThemedText>
                  <ThemedText selectable>{draft.message}</ThemedText>
                </Panel>
              ))
            )}
          </View>
        ) : null}
      </DataGate>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  stack: { gap: spacing.s2 },
  center: { textAlign: 'center' },
  headerIcon: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  chipScroll: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingEnd: spacing.s2,
  },
  tokenChip: {
    minHeight: layout.pillVisualHeight,
    paddingHorizontal: spacing.s2,
    borderRadius: radius.full,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  noticeBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s1,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  codeBox: { gap: spacing.s1, alignItems: 'center', paddingVertical: spacing.s1 },
  pairCode: { letterSpacing: spacing.micro },
  qrOuter: { alignItems: 'center' },
  qrFrame: {
    // Scanners need dark modules on white in both themes.
    backgroundColor: '#FFFFFF',
    padding: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
  },
  qr: { width: 220, height: 220 },
  pollRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  actionPair: { flexDirection: 'row', gap: spacing.s1 },
  countGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  countCard: {
    minWidth: 112,
    flexGrow: 1,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    gap: spacing.micro,
  },
  stepper: { flexDirection: 'row', gap: spacing.s1 },
});
