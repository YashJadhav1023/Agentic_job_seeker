import { Image } from 'expo-image';
import * as Linking from 'expo-linking';
import { useLocalSearchParams } from 'expo-router';
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Check,
  ClipboardPaste,
  CornerDownLeft,
  Delete,
  ExternalLink,
  UserPlus,
  type LucideIcon,
} from 'lucide-react-native';
import React, { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { ApiError } from '@/api/client';
import type { Endpoints, JsonObject } from '@/api/endpoints';
import { ActionButton, GlassSurface, StateView, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { BORDER_CURVE, DEFAULT_BLURHASH, layout, radius, spacing, useTheme } from '@/theme';
import type { AttentionItem } from '@/types';
import { afterSave } from '@/utils';

import { Chips, Field, goBack, MonoBlock, Notice, Screen, verified } from '../(tabs)/agent/_layout';

// Mock stand-in for one JPEG frame from GET /attention/{rid}/view/frame.
const FRAME = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAASwAAAGQCAAAAAAxHgKnAAACTElEQVR42u3asRFAQBCGUYWJlaMSsVg5ypGIyUXM7Qxr31fCi/Zu/m7V7ToEsGDBggULFgJYsGDBKoA1JwwWLFiwYMGCBQsWLFiwYHlIw4IFC5ZgwYIFCxYswWrH2nU7WLBgwYIFS7BgwYIFC5ZgwYIFCxYswYIFCxYsWIIFCxYsWLAECxYsWLBgCRYsWLBgwRKsOKz+k8GCBQsWLFiwYMGCBQsWLFiwYMGCBQuWb2VYsGDBEixYsGDBgiVYsGDlx1p+HCxYsGDBggUL1ptYggULFixYsAQLFixYsGAJFixYsGDBEixYsGDBgiVYsGDBggVrDAkWLFiwYMGCBQuWYMGCBQsWrGtzsdqwjlLBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsLJjFcvkyD4LFixYsAQLFixYsGAJFixYsMpgjSHBggULFixYsGDBEixYsGDBgnXN5OgJljEbLFiwYMGCBQsWLFiwYMGCBQsWLFiwYMGCBQsWLFiwYMGCBSsTVrFMjuyzYMGCBUuwYMGCBQuWYMGCBQsWLMGCBQsWLFiCBeuDWEOxYMGCBQsWLFiwYMGCBQsWLFhZsbbgYMGCBQsWLFiwYDlKYcGCBQsWLFiwYMGCBQsWLFiCBQsWLFiwBAsWLFiwYAkWLFiwYMESLFiwYMGCFdX0UrBgwYIFCxYsWH/HcpTCEixYsGDBgiVYsGDBggVLsGDBggULlmDBggULFizBggULFixYggULFixYsAQLFixYsGAJFixYsGDBEqzwTh+K9MEEVnOYAAAAAElFTkSuQmCC';

type Quality = 'low' | 'high';

export default function RemoteViewScreen() {
  const { rid } = useLocalSearchParams<{ rid: string }>();
  const { attentionItems, liveApi } = useAppStore();
  const item = attentionItems.find((a) => a.id === Number(rid) && a.status === 'open');

  if (!item) {
    return (
      <Screen title="Remote view" gate={false}>
        <StateView state="empty" title="This browser session has ended" actionLabel="Go back" onAction={goBack} />
      </Screen>
    );
  }
  return liveApi ? <LiveViewer key={item.id} item={item} api={liveApi} /> : <Viewer key={item.id} item={item} />;
}

function Viewer({ item }: { item: AttentionItem }) {
  const { accountsOverview, resolveAttentionValue, openReceipt } = useAppStore();
  const { colors } = useTheme();
  const [log, setLog] = useState<{ seq: number; lines: string[] }>({ seq: 0, lines: [] });
  const [text, setText] = useState('');
  const [quality, setQuality] = useState<Quality>('high');
  const [size, setSize] = useState({ width: 1, height: 1 });
  const [vncError, setVncError] = useState(false);

  // Typed text is never written to the log.
  const send = (command: string) =>
    setLog((prev) => ({ seq: prev.seq + 1, lines: [`seq ${prev.seq + 1}  ${command}`, ...prev.lines].slice(0, 5) }));

  const createAccount = () =>
    openReceipt({
      id: `create-account-${item.id}`,
      title: `Create account on ${item.site}`,
      subtitle: 'The browser submits the sign-up form on the employer site.',
      slideLabel: 'Slide to create account',
      fallbackButtonLabel: 'Confirm: create account',
      verifiedTitle: 'Account requested',
      tone: 'attention',
      details: [
        { label: 'Site', value: item.site },
        { label: 'Address', value: item.url, selectable: true },
      ],
      warningNote: 'This ends the request on its own. Do not also tap Done.',
      onConfirm: async () => {
        resolveAttentionValue(item.id, 'create_account');
        return verified('Account requested', 'The request closed itself.');
      },
    });

  const keys: Array<{ label: string; command: string; icon: LucideIcon }> = [
    { label: 'Scroll up', command: 'scroll dy=-400', icon: ArrowUp },
    { label: 'Scroll down', command: 'scroll dy=400', icon: ArrowDown },
    { label: 'Browser back', command: 'back', icon: ArrowLeft },
    { label: 'Press enter', command: 'key Enter', icon: CornerDownLeft },
    { label: 'Paste clipboard', command: 'paste', icon: ClipboardPaste },
    { label: 'Clear field', command: 'clear', icon: Delete },
  ];

  return (
    <Screen title="Remote view" subtitle={item.site}>
      {item.google_sign_in_blocked ? (
        <Notice tone="attention" text="google_sign_in_blocked: Google sign-in does not work here. Use email sign-in." />
      ) : null}

      <Pressable
        accessibilityRole="imagebutton"
        accessibilityLabel="Remote browser screen. Tap to click at that point."
        onLayout={(e) => setSize(e.nativeEvent.layout)}
        onPress={(e) => {
          const x = Math.round((e.nativeEvent.locationX / size.width) * 100);
          const y = Math.round((e.nativeEvent.locationY / size.height) * 100);
          send(`click x=${x}% y=${y}%`);
        }}
        style={[styles.frame, { backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline }]}
      >
        <Image
          source={{ uri: FRAME }}
          cachePolicy="none"
          placeholder={{ blurhash: DEFAULT_BLURHASH }}
          contentFit="fill"
          style={StyleSheet.absoluteFill}
        />
        <GlassSurface forceOpaque corner={radius.sm} style={styles.tag} contentStyle={styles.tagBody}>
          <ThemedText variant="caption" tnum>
            {`seq ${log.seq}  ${quality} quality`}
          </ThemedText>
        </GlassSurface>
      </Pressable>

      <GlassSurface forceOpaque contentStyle={styles.toolbar}>
        <View style={styles.keys}>
          {keys.map(({ label, command, icon: Icon }) => (
            <Pressable
              key={label}
              accessibilityRole="button"
              accessibilityLabel={label}
              onPress={() => send(command)}
              style={({ pressed }) => [styles.key, { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated }]}
            >
              <Icon size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
            </Pressable>
          ))}
        </View>
        <Field label="Type into the page" value={text} onChangeText={setText} autoCapitalize="none" autoCorrect={false} autoComplete="off" />
        <ActionButton
          label="Send text"
          variant="secondary"
          disabled={!text}
          onPress={() => {
            send(`type ${[...text].length} characters`);
            setText('');
          }}
        />
      </GlassSurface>

      {log.lines.length ? <MonoBlock text={log.lines.join('\n')} /> : null}

      <Chips<Quality>
        label="Frame quality"
        options={[
          { value: 'low', label: 'Low data' },
          { value: 'high', label: 'Sharp' },
        ]}
        value={quality}
        onChange={setQuality}
      />
      {item.can_create_account ? (
        <ActionButton label="Create account" variant="secondary" icon={UserPlus} onPress={createAccount} />
      ) : null}
      <ActionButton
        label="Done"
        icon={Check}
        onPress={() => {
          resolveAttentionValue(item.id, 'done');
          goBack();
        }}
      />
      <ActionButton
        label="Open external VNC browser"
        variant="quiet"
        icon={ExternalLink}
        onPress={() => {
          setVncError(false);
          Linking.openURL(accountsOverview.remote_browser_url).catch(() => setVncError(true));
        }}
      />
      {vncError ? <Notice tone="danger" text="Could not open the external browser." /> : null}
    </Screen>
  );
}

const LIVE_KEYS: Array<{ label: string; command: JsonObject; icon: LucideIcon }> = [
  { label: 'Scroll up', command: { type: 'wheel', dx: 0, dy: -400 }, icon: ArrowUp },
  { label: 'Scroll down', command: { type: 'wheel', dx: 0, dy: 400 }, icon: ArrowDown },
  { label: 'Browser back', command: { type: 'nav', action: 'back' }, icon: ArrowLeft },
  { label: 'Press enter', command: { type: 'key', key: 'Enter' }, icon: CornerDownLeft },
  { label: 'Clear field', command: { type: 'clear' }, icon: Delete },
];

/** Frames stay in memory: they are shown from a data URI and never written to disk. */
function LiveViewer({ item, api }: { item: AttentionItem; api: Endpoints }) {
  const { resolveAttentionValue, openReceipt, lastErrorBanner } = useAppStore();
  const { colors } = useTheme();
  const [frame, setFrame] = useState<{ uri?: string; ratio: number; canCreate: boolean; googleBlocked: boolean }>({
    ratio: 1280 / 780,
    canCreate: false,
    googleBlocked: false,
  });
  const [status, setStatus] = useState<string>('Waiting for the first frame.');
  const [text, setText] = useState('');
  const [quality, setQuality] = useState<Quality>('high');
  const [size, setSize] = useState({ width: 1, height: 1 });
  // Starts from the clock so a reopened viewer does not repeat a sequence number the server still remembers.
  const seq = useRef(Math.floor(Date.now() / 1000) % 1_000_000_000);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let etag: string | undefined;
    const next = async () => {
      let pause = 250;
      try {
        const response = await api.viewFrame(item.id, { wait_ms: 5000, q: quality }, etag);
        if (stopped) return;
        if (response.status === 204) {
          setStatus('The browser has no picture yet.');
          pause = 1500;
        } else if (response.status === 200) {
          etag = response.headers.get('ETag') ?? undefined;
          const uri = await dataUri(await response.blob());
          if (stopped) return;
          const width = Number(response.headers.get('X-Page-Width')) || 1280;
          const height = Number(response.headers.get('X-Page-Height')) || 780;
          setFrame({
            uri,
            ratio: width / height,
            canCreate: (response.headers.get('X-Sign-In-Options') ?? '').includes('create_account'),
            googleBlocked: response.headers.get('X-Page-Note') === 'google_sign_in_blocked',
          });
          setStatus('');
        }
      } catch (failure) {
        if (stopped) return;
        setStatus(failure instanceof Error ? failure.message : 'The server did not answer.');
        // 404: the request is finished or gone, so stop asking.
        if (failure instanceof ApiError && failure.status === 404) return;
        pause = 3000;
      }
      timer = setTimeout(() => void next(), pause);
    };
    void next();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [api, item.id, quality]);

  const send = (command: JsonObject) => {
    seq.current += 1;
    api
      .viewInput(item.id, [command], seq.current)
      .catch((failure) => setStatus(failure instanceof Error ? failure.message : 'The input was not sent.'));
  };

  const createAccount = () =>
    openReceipt({
      id: `create-account-${item.id}`,
      title: `Create account on ${item.site}`,
      subtitle: 'The browser submits the sign-up form on the employer site.',
      slideLabel: 'Slide to create account',
      fallbackButtonLabel: 'Confirm: create account',
      verifiedTitle: 'Account requested',
      tone: 'attention',
      details: [
        { label: 'Site', value: item.site },
        { label: 'Address', value: item.url, selectable: true },
      ],
      warningNote: 'This ends the request on its own. Do not also tap Done.',
    });

  return (
    <Screen title="Remote view" subtitle={item.site}>
      {frame.googleBlocked ? (
        <Notice tone="attention" text="Google sign-in does not work here. Use email sign-in." />
      ) : null}
      {status ? <Notice tone="attention" text={status} /> : null}
      {lastErrorBanner ? <Notice tone="danger" text={lastErrorBanner} /> : null}
      <Pressable
        accessibilityRole="imagebutton"
        accessibilityLabel="Remote browser screen. Tap to click at that point."
        onLayout={(e) => setSize(e.nativeEvent.layout)}
        onPress={(e) => {
          const clamp = (v: number) => Math.min(1, Math.max(0, v));
          send({
            type: 'click',
            x: clamp(e.nativeEvent.locationX / size.width),
            y: clamp(e.nativeEvent.locationY / size.height),
          });
        }}
        style={[
          styles.frame,
          { aspectRatio: frame.ratio, backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline },
        ]}
      >
        {frame.uri ? (
          <Image source={{ uri: frame.uri }} cachePolicy="none" contentFit="fill" style={StyleSheet.absoluteFill} />
        ) : null}
      </Pressable>
      <GlassSurface forceOpaque contentStyle={styles.toolbar}>
        <View style={styles.keys}>
          {LIVE_KEYS.map(({ label, command, icon: Icon }) => (
            <Pressable
              key={label}
              accessibilityRole="button"
              accessibilityLabel={label}
              onPress={() => send(command)}
              style={({ pressed }) => [styles.key, { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated }]}
            >
              <Icon size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
            </Pressable>
          ))}
        </View>
        <Field label="Type into the page" value={text} onChangeText={setText} autoCapitalize="none" autoCorrect={false} autoComplete="off" />
        <ActionButton
          label="Send text"
          variant="secondary"
          disabled={!text || text.length > 500}
          onPress={() => {
            send({ type: 'text', text });
            setText('');
          }}
        />
      </GlassSurface>
      <Chips<Quality>
        label="Frame quality"
        options={[
          { value: 'low', label: 'Low data' },
          { value: 'high', label: 'Sharp' },
        ]}
        value={quality}
        onChange={setQuality}
      />
      {frame.canCreate ? (
        <ActionButton label="Create account" variant="secondary" icon={UserPlus} onPress={createAccount} />
      ) : null}
      <ActionButton
        label="Done"
        icon={Check}
        onPress={() => afterSave(resolveAttentionValue(item.id, 'done'), (saved) => saved && goBack())}
      />
    </Screen>
  );
}

function dataUri(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).replace(/^data:[^;,]*/, 'data:image/jpeg'));
    reader.onerror = () => reject(new Error('Could not read the frame.'));
    reader.readAsDataURL(blob);
  });
}

const styles = StyleSheet.create({
  frame: {
    width: '100%',
    aspectRatio: 3 / 4,
    overflow: 'hidden',
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  tag: { position: 'absolute', top: spacing.s1, right: spacing.s1 },
  tagBody: { paddingHorizontal: spacing.s1, paddingVertical: spacing.micro },
  toolbar: { padding: spacing.s2, gap: spacing.s2 },
  keys: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  key: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
});
