import { Image } from 'expo-image';
import { useLocalSearchParams } from 'expo-router';
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Check,
  ClipboardPaste,
  CornerDownLeft,
  Delete,
  Eye,
  EyeOff,
  Maximize2,
  Minimize2,
  Move,
  MousePointerClick,
  RefreshCw,
  ScrollText,
  UserPlus,
  type LucideIcon,
} from 'lucide-react-native';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { ApiError } from '@/api/client';
import type { Endpoints, JsonObject } from '@/api/endpoints';
import { ActionButton, GlassSurface, StateView, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import {
  BORDER_CURVE,
  DEFAULT_BLURHASH,
  fallbackWeightFamilies,
  layout,
  radius,
  spacing,
  textVariants,
  useTheme,
  variantWeightFamilies,
} from '@/theme';
import type { AttentionItem } from '@/types';
import { afterSave, hapticSelection } from '@/utils';

import { Chips, goBack, MonoBlock, Notice, Screen, verified } from '../(tabs)/agent/_layout';

// Demo stand-in for one JPEG frame from GET /attention/{rid}/view/frame.
const DEMO_FRAME =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAASwAAAGQCAAAAAAxHgKnAAACTElEQVR42u3asRFAQBCGUYWJlaMSsVg5ypGIyUXM7Qxr31fCi/Zu/m7V7ToEsGDBggULFgJYsGDBKoA1JwwWLFiwYMGCBQsWLFiwYHlIw4IFC5ZgwYIFCxYswWrH2nU7WLBgwYIFS7BgwYIFC5ZgwYIFCxYswYIFCxYsWIIFCxYsWLAECxYsWLBgCRYsWLBgwRKsOKz+k8GCBQsWLFiwYMGCBQsWLFiwYMGCBQuWb2VYsGDBEixYsGDBgiVYsGDlx1p+HCxYsGDBggUL1ptYggULFixYsAQLFixYsGAJFixYsGDBEixYsGDBgiVYsGDBggVrDAkWLFiwYMGCBQuWYMGCBQsWrGtzsdqwjlLBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsLJjFcvkyD4LFixYsAQLFixYsGAJFixYsMpgjSHBggULFixYsGDBEixYsGDBgnXN5OgJljEbLFiwYMGCBQsWLFiwYMGCBQsWLFiwYMGCBQsWLFiwYMGCBSsTVrFMjuyzYMGCBUuwYMGCBQuWYMGCBQsWLMGCBQsWLFiCBeuDWEOxYMGCBQsWLFiwYMGCBQsWLFhZsbbgYMGCBQsWLFiwYDlKYcGCBQsWLFiwYMGCBQsWLFiCBQsWLFiwBAsWLFiwYAkWLFiwYMESLFiwYMGCFdX0UrBgwYIFCxYsWH/HcpTCEixYsGDBgiVYsGDBggVLsGDBggULlmDBggULFizBggULFixYggULFixYsAQLFixYsGAJFixYsGDBEqzwTh+K9MEEVnOYAAAAAElFTkSuQmCC';

type Quality = 'low' | 'high';
type TouchMode = 'tap' | 'scroll' | 'drag';

const TOUCH_HINTS: Record<TouchMode, string> = {
  tap: 'Tap mode: tap any field or button on the page.',
  scroll: 'Scroll mode: slide one finger up or down to scroll the page.',
  drag: 'Drag mode: slide from start to end to drag sliders or CAPTCHA pieces.',
};

export default function RemoteViewScreen() {
  const { rid } = useLocalSearchParams<{ rid: string }>();
  const numericRid = Number(rid);
  const { item, liveApi } = useStoreSelector(
    (s) => ({
      item: s.attentionItems.find((a) => a.id === numericRid && a.status === 'open'),
      liveApi: s.liveApi,
    }),
    shallowEqual
  );

  if (!item) {
    return (
      <Screen title="Remote view" gate={false}>
        <StateView
          state="empty"
          title="This browser session has ended"
          message="Return to Accounts or Home to start a fresh in-app session."
          actionLabel="Go back"
          onAction={goBack}
        />
      </Screen>
    );
  }
  return liveApi ? <LiveViewer key={item.id} item={item} api={liveApi} /> : <DemoViewer key={item.id} item={item} />;
}

function TouchModeBar({
  mode,
  onChange,
  zoomed,
  onToggleZoom,
}: {
  mode: TouchMode;
  onChange: (next: TouchMode) => void;
  zoomed: boolean;
  onToggleZoom: () => void;
}) {
  const { colors } = useTheme();
  const modes: Array<{ value: TouchMode; label: string; icon: LucideIcon }> = [
    { value: 'tap', label: 'Tap', icon: MousePointerClick },
    { value: 'scroll', label: 'Scroll', icon: ScrollText },
    { value: 'drag', label: 'Drag', icon: Move },
  ];

  return (
    <View style={styles.modeRow}>
      <View style={styles.modeGroup}>
        {modes.map(({ value, label, icon: Icon }) => {
          const active = mode === value;
          return (
            <Pressable
              key={value}
              accessibilityRole="radio"
              accessibilityState={{ checked: active }}
              accessibilityLabel={`${label} mode`}
              onPress={() => {
                hapticSelection();
                onChange(value);
              }}
              style={[
                styles.modePill,
                {
                  backgroundColor: active ? colors.accent : colors.surfaceElevated,
                  borderColor: active ? colors.accent : colors.borderSubtle,
                },
              ]}
            >
              <Icon size={14} strokeWidth={1.75} color={active ? colors.onAccent : colors.inkPrimary} />
              <ThemedText variant="caption" color={active ? colors.onAccent : colors.inkPrimary}>
                {label}
              </ThemedText>
            </Pressable>
          );
        })}
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={zoomed ? 'Fit page to screen' : 'Zoom in on page'}
        onPress={() => {
          hapticSelection();
          onToggleZoom();
        }}
        style={[
          styles.modePill,
          { backgroundColor: colors.surfaceElevated, borderColor: colors.borderSubtle },
        ]}
      >
        {zoomed ? (
          <Minimize2 size={14} strokeWidth={1.75} color={colors.inkPrimary} />
        ) : (
          <Maximize2 size={14} strokeWidth={1.75} color={colors.inkPrimary} />
        )}
        <ThemedText variant="caption" color={colors.inkPrimary}>
          {zoomed ? 'Fit' : 'Zoom'}
        </ThemedText>
      </Pressable>
    </View>
  );
}

function SecretTypeBox({
  value,
  onChangeText,
  obscured,
  onToggleObscured,
  onSend,
  disabled,
}: {
  value: string;
  onChangeText: (text: string) => void;
  obscured: boolean;
  onToggleObscured: () => void;
  onSend: () => void;
  disabled?: boolean;
}) {
  const { colors, fontsLoaded } = useTheme();
  const sansFamily = fontsLoaded ? variantWeightFamilies.sans.regular : fallbackWeightFamilies.sans.fontFamily;
  return (
    <View style={styles.typeWrap}>
      <ThemedText variant="caption" tone="secondary">
        Type into the page
      </ThemedText>
      <View
        style={[
          styles.typeRow,
          { backgroundColor: colors.canvasSunken, borderColor: colors.borderStrong },
        ]}
      >
        <TextInput
          value={value}
          onChangeText={onChangeText}
          secureTextEntry={obscured}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          textContentType="none"
          placeholder={obscured ? 'Password or code (hidden)' : 'Text to type'}
          placeholderTextColor={colors.inkTertiary}
          accessibilityLabel="Type into the page"
          style={[textVariants.body, styles.typeInput, { fontFamily: sansFamily, color: colors.inkPrimary }]}
        />
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={obscured ? 'Show typed text' : 'Hide typed text'}
          hitSlop={spacing.s1}
          onPress={onToggleObscured}
          style={styles.eyeBtn}
        >
          {obscured ? (
            <Eye size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          ) : (
            <EyeOff size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          )}
        </Pressable>
      </View>
      <ActionButton label="Send text" variant="secondary" disabled={disabled || !value || value.length > 500} onPress={onSend} />
    </View>
  );
}

function DemoViewer({ item }: { item: AttentionItem }) {
  const { resolveAttentionValue, openReceipt } = useStoreSelector(
    (s) => ({
      resolveAttentionValue: s.resolveAttentionValue,
      openReceipt: s.openReceipt,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const [log, setLog] = useState<{ seq: number; lines: string[] }>({ seq: 0, lines: [] });
  const [text, setText] = useState('');
  const [obscured, setObscured] = useState(true);
  const [touchMode, setTouchMode] = useState<TouchMode>('tap');
  const [zoomed, setZoomed] = useState(false);
  const [quality, setQuality] = useState<Quality>('high');
  const [size, setSize] = useState({ width: 1, height: 1 });
  const sizeRef = useRef(size);
  sizeRef.current = size;

  const send = (command: string) =>
    setLog((prev) => ({ seq: prev.seq + 1, lines: [`seq ${prev.seq + 1} · ${command}`, ...prev.lines].slice(0, 5) }));

  const panResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => touchMode !== 'tap',
        onMoveShouldSetPanResponder: (_evt, gs) => touchMode !== 'tap' && (Math.abs(gs.dx) > 4 || Math.abs(gs.dy) > 4),
        onPanResponderRelease: (evt, gs) => {
          const { width, height } = sizeRef.current;
          if (touchMode === 'scroll') {
            send(`scroll dy=${Math.round(-gs.dy * 2)}`);
          } else if (touchMode === 'drag') {
            const x2 = Math.round((evt.nativeEvent.locationX / Math.max(1, width)) * 100);
            const y2 = Math.round((evt.nativeEvent.locationY / Math.max(1, height)) * 100);
            const x1 = Math.max(0, Math.min(100, Math.round(((evt.nativeEvent.locationX - gs.dx) / Math.max(1, width)) * 100)));
            const y1 = Math.max(0, Math.min(100, Math.round(((evt.nativeEvent.locationY - gs.dy) / Math.max(1, height)) * 100)));
            send(`drag (${x1}%,${y1}%) -> (${x2}%,${y2}%)`);
          }
        },
      }),
    [touchMode]
  );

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
    { label: 'Back', command: 'nav back', icon: ArrowLeft },
    { label: 'Tab', command: 'key Tab', icon: ArrowRight },
    { label: 'Enter', command: 'key Enter', icon: CornerDownLeft },
    { label: 'Paste', command: 'paste', icon: ClipboardPaste },
    { label: 'Clear', command: 'clear', icon: Delete },
  ];

  return (
    <Screen title="In-app browser" subtitle={item.site}>
      {item.google_sign_in_blocked ? (
        <Notice tone="attention" text="Google sign-in does not work here. Use email sign-in." />
      ) : null}

      <Notice text={TOUCH_HINTS[touchMode]} />

      <ThemedText variant="caption" tone="tertiary" mono numberOfLines={1}>
        {item.url || item.site}
      </ThemedText>

      <TouchModeBar mode={touchMode} onChange={setTouchMode} zoomed={zoomed} onToggleZoom={() => setZoomed((z) => !z)} />

      <ScrollView horizontal={zoomed} showsHorizontalScrollIndicator={zoomed} contentContainerStyle={zoomed ? styles.zoomedWrap : undefined}>
        {touchMode === 'tap' ? (
          <Pressable
            accessibilityRole="imagebutton"
            accessibilityLabel="In-app remote browser screen"
            onLayout={(e) => setSize(e.nativeEvent.layout)}
            onPress={(e) => {
              const x = Math.round((e.nativeEvent.locationX / Math.max(1, size.width)) * 100);
              const y = Math.round((e.nativeEvent.locationY / Math.max(1, size.height)) * 100);
              send(`click x=${x}% y=${y}%`);
            }}
            style={[
              styles.frame,
              zoomed && styles.frameZoomed,
              { backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline },
            ]}
          >
            <Image
              source={{ uri: DEMO_FRAME }}
              cachePolicy="none"
              placeholder={{ blurhash: DEFAULT_BLURHASH }}
              contentFit="fill"
              style={StyleSheet.absoluteFill}
            />
            <GlassSurface forceOpaque corner={radius.sm} style={styles.tag} contentStyle={styles.tagBody}>
              <ThemedText variant="caption" tnum>
                {`seq ${log.seq} · ${quality}`}
              </ThemedText>
            </GlassSurface>
          </Pressable>
        ) : (
          <View
            accessible
            accessibilityLabel={`In-app remote browser screen (${touchMode} mode)`}
            onLayout={(e) => setSize(e.nativeEvent.layout)}
            {...panResponder.panHandlers}
            style={[
              styles.frame,
              zoomed && styles.frameZoomed,
              { backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline },
            ]}
          >
            <Image
              source={{ uri: DEMO_FRAME }}
              cachePolicy="none"
              placeholder={{ blurhash: DEFAULT_BLURHASH }}
              contentFit="fill"
              style={StyleSheet.absoluteFill}
            />
            <GlassSurface forceOpaque corner={radius.sm} style={styles.tag} contentStyle={styles.tagBody}>
              <ThemedText variant="caption" tnum>
                {`seq ${log.seq} · ${quality}`}
              </ThemedText>
            </GlassSurface>
          </View>
        )}
      </ScrollView>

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
              <Icon size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
              <ThemedText variant="caption">{label}</ThemedText>
            </Pressable>
          ))}
        </View>
        <SecretTypeBox
          value={text}
          onChangeText={setText}
          obscured={obscured}
          onToggleObscured={() => setObscured((o) => !o)}
          onSend={() => {
            send(`type ${[...text].length} chars`);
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
        label="I'm done"
        icon={Check}
        onPress={() => {
          resolveAttentionValue(item.id, 'done');
          goBack();
        }}
      />

      <ThemedText variant="caption" tone="secondary">
        All login and verification steps stay right inside NextRole. No external browser is required.
      </ThemedText>
    </Screen>
  );
}

const LIVE_KEYS: Array<{ label: string; command: JsonObject; icon: LucideIcon }> = [
  { label: 'Up', command: { type: 'wheel', dx: 0, dy: -420 }, icon: ArrowUp },
  { label: 'Down', command: { type: 'wheel', dx: 0, dy: 420 }, icon: ArrowDown },
  { label: 'Back', command: { type: 'nav', action: 'back' }, icon: ArrowLeft },
  { label: 'Reload', command: { type: 'nav', action: 'reload' }, icon: RefreshCw },
  { label: 'Tab', command: { type: 'key', key: 'Tab' }, icon: ArrowRight },
  { label: 'Enter', command: { type: 'key', key: 'Enter' }, icon: CornerDownLeft },
  { label: 'Clear', command: { type: 'clear' }, icon: Delete },
];

/** Frames stay strictly in memory as data URIs and are never written to disk. */
function LiveViewer({ item, api }: { item: AttentionItem; api: Endpoints }) {
  const { resolveAttentionValue, openReceipt, lastErrorBanner } = useStoreSelector(
    (s) => ({
      resolveAttentionValue: s.resolveAttentionValue,
      openReceipt: s.openReceipt,
      lastErrorBanner: s.lastErrorBanner,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const [frame, setFrame] = useState<{
    uri?: string;
    ratio: number;
    canCreate: boolean;
    googleBlocked: boolean;
    pageUrl: string;
    pageTitle: string;
    sessionState: string;
  }>({
    ratio: 1280 / 780,
    canCreate: false,
    googleBlocked: false,
    pageUrl: item.url,
    pageTitle: item.site,
    sessionState: 'connecting',
  });
  const [status, setStatus] = useState<string>('Connecting to live browser…');
  const [slow, setSlow] = useState(false);
  const [ended, setEnded] = useState(false);
  const [text, setText] = useState('');
  const [obscured, setObscured] = useState(true);
  const [touchMode, setTouchMode] = useState<TouchMode>('tap');
  const [zoomed, setZoomed] = useState(false);
  const [quality, setQuality] = useState<Quality>('high');
  const [size, setSize] = useState({ width: 1, height: 1 });
  const sizeRef = useRef(size);
  sizeRef.current = size;
  const seq = useRef(Math.floor(Date.now() / 1000) % 1_000_000_000);

  useEffect(() => {
    const slowTimer = setTimeout(() => {
      setSlow(true);
    }, 8_000);
    return () => clearTimeout(slowTimer);
  }, [item.id]);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let etag: string | undefined;

    const next = async () => {
      let pause = 300;
      try {
        const response = await api.viewFrame(item.id, { wait_ms: 5000, q: quality }, etag);
        if (stopped) return;
        const sessionState = response.headers.get('X-Session-State') ?? '';
        const captureErr = response.headers.get('X-Capture-Error') ?? '';
        if (response.status === 204) {
          setFrame((prev) => ({ ...prev, sessionState: sessionState || prev.sessionState }));
          if (captureErr === 'capture_failed') {
            setStatus('Could not capture the page. Retrying…');
          } else if (sessionState === 'waiting') {
            setStatus('Waiting for the browser session…');
          } else if (sessionState === 'starting') {
            setStatus('Starting the browser…');
          } else {
            setStatus('Waiting for the first frame…');
          }
          pause = 1200;
        } else if (response.status === 200) {
          etag = response.headers.get('ETag') ?? undefined;
          const uri = await dataUri(await response.blob());
          if (stopped) return;
          const width = Number(response.headers.get('X-Page-Width')) || 1280;
          const height = Number(response.headers.get('X-Page-Height')) || 780;
          const pageUrl = response.headers.get('X-Page-Url') || item.url;
          const pageTitle = response.headers.get('X-Page-Title') || item.site;
          setSlow(false);
          setFrame({
            uri,
            ratio: width / height,
            canCreate: (response.headers.get('X-Sign-In-Options') ?? '').includes('create_account'),
            googleBlocked: response.headers.get('X-Page-Note') === 'google_sign_in_blocked',
            pageUrl,
            pageTitle,
            sessionState: 'active',
          });
          setStatus('');
        }
      } catch (failure) {
        if (stopped) return;
        const msg = failure instanceof Error ? failure.message : 'Connection interrupted. Retrying…';
        if (failure instanceof ApiError && (failure.status === 404 || failure.status === 401)) {
          setEnded(true);
          setStatus(
            failure.status === 401
              ? 'Session expired. Check your access code in Settings.'
              : 'This browser session has ended or expired.'
          );
          return;
        }
        setStatus(msg);
        pause = 2500;
      }
      timer = setTimeout(() => void next(), pause);
    };

    void next();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [api, item.id, item.site, item.url, quality]);

  const send = (command: JsonObject) => {
    seq.current += 1;
    api
      .viewInput(item.id, [command], seq.current)
      .catch((failure) => setStatus(failure instanceof Error ? failure.message : 'The input was not sent.'));
  };

  const panResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => touchMode !== 'tap',
        onMoveShouldSetPanResponder: (_evt, gs) => touchMode !== 'tap' && (Math.abs(gs.dx) > 4 || Math.abs(gs.dy) > 4),
        onPanResponderRelease: (evt, gs) => {
          const clamp = (v: number) => Math.min(1, Math.max(0, v));
          const { width, height } = sizeRef.current;
          const x2 = clamp(evt.nativeEvent.locationX / Math.max(1, width));
          const y2 = clamp(evt.nativeEvent.locationY / Math.max(1, height));
          if (touchMode === 'scroll') {
            send({ type: 'wheel', dx: Math.round(-gs.dx * 2), dy: Math.round(-gs.dy * 2) });
          } else if (touchMode === 'drag') {
            const x1 = clamp((evt.nativeEvent.locationX - gs.dx) / Math.max(1, width));
            const y1 = clamp((evt.nativeEvent.locationY - gs.dy) / Math.max(1, height));
            send({ type: 'drag', x: x1, y: y1, x2, y2 });
          }
        },
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [touchMode, api, item.id]
  );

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
        { label: 'Address', value: frame.pageUrl || item.url, selectable: true },
      ],
      warningNote: 'This ends the request on its own. Do not also tap I’m done.',
    });

  if (ended) {
    return (
      <Screen title="In-app browser" subtitle={item.site} gate={false}>
        <StateView state="empty" title="Session ended" message={status} actionLabel="Go back" onAction={goBack} />
      </Screen>
    );
  }

  return (
    <Screen title={frame.pageTitle || item.site} subtitle={item.kind === 'login' ? 'In-app sign-in' : 'In-app verification'}>
      {frame.googleBlocked ? (
        <Notice tone="attention" text="Google sign-in does not work here. Use email sign-in." />
      ) : null}
      {status ? <Notice tone={slow && !frame.uri ? 'attention' : 'neutral'} text={status} /> : null}
      {slow && !frame.uri ? (
        <Notice
          tone="attention"
          text="Still loading the live page. Some sites take 10–15 seconds to start. Stay on this screen; it retries automatically."
        />
      ) : null}
      {lastErrorBanner ? <Notice tone="danger" text={lastErrorBanner} /> : null}

      <View style={styles.urlRow}>
        <StatusChip tone={frame.uri ? 'verified' : 'attention'} label={frame.uri ? 'Live' : 'Connecting'} />
        <ThemedText variant="caption" tone="tertiary" mono numberOfLines={1} style={styles.flex}>
          {frame.pageUrl || item.url || item.site}
        </ThemedText>
      </View>

      <Notice text={TOUCH_HINTS[touchMode]} />

      <TouchModeBar mode={touchMode} onChange={setTouchMode} zoomed={zoomed} onToggleZoom={() => setZoomed((z) => !z)} />

      <ScrollView horizontal={zoomed} showsHorizontalScrollIndicator={zoomed} contentContainerStyle={zoomed ? styles.zoomedWrap : undefined}>
        {touchMode === 'tap' ? (
          <Pressable
            accessibilityRole="imagebutton"
            accessibilityLabel="Live remote browser screen"
            onLayout={(e) => setSize(e.nativeEvent.layout)}
            onPress={(e) => {
              const clamp = (v: number) => Math.min(1, Math.max(0, v));
              send({
                type: 'click',
                x: clamp(e.nativeEvent.locationX / Math.max(1, size.width)),
                y: clamp(e.nativeEvent.locationY / Math.max(1, size.height)),
              });
            }}
            style={[
              styles.frame,
              zoomed && styles.frameZoomed,
              { aspectRatio: frame.ratio, backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline },
            ]}
          >
            {frame.uri ? (
              <Image source={{ uri: frame.uri }} cachePolicy="none" contentFit="fill" style={StyleSheet.absoluteFill} />
            ) : (
              <View style={styles.placeholder}>
                <ThemedText variant="caption" tone="secondary">
                  {status || 'Connecting to live page…'}
                </ThemedText>
              </View>
            )}
          </Pressable>
        ) : (
          <View
            accessible
            accessibilityLabel={`Live remote browser screen (${touchMode} mode)`}
            onLayout={(e) => setSize(e.nativeEvent.layout)}
            {...panResponder.panHandlers}
            style={[
              styles.frame,
              zoomed && styles.frameZoomed,
              { aspectRatio: frame.ratio, backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline },
            ]}
          >
            {frame.uri ? (
              <Image source={{ uri: frame.uri }} cachePolicy="none" contentFit="fill" style={StyleSheet.absoluteFill} />
            ) : (
              <View style={styles.placeholder}>
                <ThemedText variant="caption" tone="secondary">
                  {status || 'Connecting to live page…'}
                </ThemedText>
              </View>
            )}
          </View>
        )}
      </ScrollView>

      <GlassSurface forceOpaque contentStyle={styles.toolbar}>
        <View style={styles.keys}>
          {LIVE_KEYS.map(({ label, command, icon: Icon }) => (
            <Pressable
              key={label}
              accessibilityRole="button"
              accessibilityLabel={label}
              disabled={!frame.uri}
              onPress={() => send(command)}
              style={({ pressed }) => [
                styles.key,
                { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
                !frame.uri && styles.disabled,
              ]}
            >
              <Icon size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
              <ThemedText variant="caption">{label}</ThemedText>
            </Pressable>
          ))}
        </View>
        <SecretTypeBox
          value={text}
          onChangeText={setText}
          obscured={obscured}
          onToggleObscured={() => setObscured((o) => !o)}
          disabled={!frame.uri}
          onSend={() => {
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
        label="I'm done"
        icon={Check}
        onPress={() => afterSave(resolveAttentionValue(item.id, 'done'), (saved) => saved && goBack())}
      />

      <ThemedText variant="caption" tone="secondary">
        Keep this screen open until you finish signing in or solving the check. All traffic stays inside NextRole over your paired HTTPS connection.
      </ThemedText>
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
  urlRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  flex: { flex: 1 },
  modeRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.s1 },
  modeGroup: { flexDirection: 'row', gap: spacing.micro, flexWrap: 'wrap', flex: 1 },
  modePill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    minHeight: 36,
    paddingHorizontal: spacing.s1 + 2,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
  },
  zoomedWrap: { paddingEnd: spacing.s2 },
  frame: {
    width: '100%',
    aspectRatio: 3 / 4,
    overflow: 'hidden',
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  frameZoomed: { width: 680 },
  placeholder: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: spacing.s3 },
  tag: { position: 'absolute', top: spacing.s1, right: spacing.s1 },
  tagBody: { paddingHorizontal: spacing.s1, paddingVertical: spacing.micro },
  toolbar: { padding: spacing.s2, gap: spacing.s2 },
  keys: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  key: {
    minWidth: 58,
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  disabled: { opacity: 0.45 },
  typeWrap: { gap: spacing.s1 },
  typeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: layout.minTouchTarget,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    paddingStart: spacing.s2,
    paddingEnd: spacing.micro,
  },
  typeInput: { flex: 1, paddingVertical: spacing.s1 },
  eyeBtn: { width: layout.minTouchTarget, height: layout.minTouchTarget, alignItems: 'center', justifyContent: 'center' },
});
