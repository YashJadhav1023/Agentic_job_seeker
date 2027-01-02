import { router } from 'expo-router';
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  Lock,
  Server,
  ShieldCheck,
  Sparkles,
} from 'lucide-react-native';
import React, { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { ApiClient, ApiError, createEndpoints } from '@/api';
import {
  ActionButton,
  asHref,
  NextRoleMark,
  ScreenScroll,
  StatusChip,
  ThemedText,
} from '@/components';
import { registerFcmToken, requestPushPermission } from '@/notifications';
import { shallowEqual, useStoreSelector } from '@/state';
import {
  isValidToken,
  loadCredentials,
  MIN_TOKEN_LENGTH,
  normalizeBaseUrl,
} from '@/storage';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';

type Step = 'credentials' | 'preview' | 'notifications' | 'ready';

interface ConnectionPreview {
  normalizedUrl: string;
  host: string;
  version?: string;
  tools?: number;
  originChanged: boolean;
  previousHost?: string;
}

interface FailureInfo {
  title: string;
  message: string;
  technical: string;
}

const HIGHLIGHTS = [
  { icon: ShieldCheck, text: 'Connects directly to your own HTTPS server only.' },
  { icon: Lock, text: 'Access token stays in Android Keystore and is never logged.' },
  { icon: Sparkles, text: 'Practice mode keeps real sends paused until you allow them.' },
] as const;

function prepareUrl(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return '';
  if (/^http:\/\//i.test(trimmed)) return trimmed;
  if (/^[a-z]+:\/\//i.test(trimmed)) return trimmed;
  return `https://${trimmed}`;
}

function hostOf(url: string): string {
  return url.replace(/^https?:\/\//i, '').split('/')[0] ?? url;
}

function checkUrl(raw: string): { value?: string; error?: string } {
  const prepared = prepareUrl(raw);
  if (!prepared) {
    return { error: 'Enter your server address, such as hub.example.com.' };
  }
  if (/^http:\/\//i.test(prepared)) {
    return { error: 'Only HTTPS addresses are supported. Switch http:// to https://.' };
  }
  try {
    return { value: normalizeBaseUrl(prepared) };
  } catch (error) {
    return { error: error instanceof Error ? error.message : 'Enter a valid HTTPS address.' };
  }
}

function classifyFailure(error: unknown, host: string): FailureInfo {
  if (error instanceof ApiError) {
    const technical = [
      `kind: ${error.kind}`,
      error.status ? `status: ${error.status}` : null,
      error.detail ? `detail: ${error.detail}` : null,
      `message: ${error.message}`,
    ]
      .filter(Boolean)
      .join('\n');

    if (error.unauthorized || error.status === 401) {
      return {
        title: 'Access token rejected (401)',
        message: 'The server answered, but rejected this token. Check for extra spaces or copy a fresh token from your server.',
        technical,
      };
    }
    if (error.lockedOut || error.status === 429) {
      return {
        title: 'Too many attempts',
        message: 'Your server temporarily paused pairing attempts. Wait a minute before trying again.',
        technical,
      };
    }
    if (error.kind === 'non_json') {
      return {
        title: 'Not a NextRole server',
        message: `${host} replied, but not with NextRole JSON. Check for a Wi-Fi login portal, reverse proxy page, or wrong path.`,
        technical,
      };
    }
    if (error.kind === 'timeout' || error.kind === 'network') {
      return {
        title: 'Could not reach server',
        message: `No reply from ${host}. Check the web address, your internet connection, and that your tunnel or server is running.`,
        technical,
      };
    }
    return {
      title: 'Connection failed',
      message: error.message || 'Could not verify that server.',
      technical,
    };
  }
  const msg = error instanceof Error ? error.message : String(error);
  return {
    title: 'Could not pair',
    message: msg || 'Could not pair with that server.',
    technical: msg,
  };
}

export default function PairScreen() {
  const { colors } = useTheme();
  const { pairWithServer, switchToDemoMode, hasSavedServer, serverUrl, connectionMode } = useStoreSelector(
    (s) => ({
      pairWithServer: s.pairWithServer,
      switchToDemoMode: s.switchToDemoMode,
      hasSavedServer: s.hasSavedServer,
      serverUrl: s.serverUrl,
      connectionMode: s.connectionMode,
    }),
    shallowEqual
  );

  const [step, setStep] = useState<Step>('credentials');
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [errors, setErrors] = useState<{ url?: string; token?: string }>({});
  const [checking, setChecking] = useState(false);
  const [pairing, setPairing] = useState(false);
  const [alerts, setAlerts] = useState(false);
  const [preview, setPreview] = useState<ConnectionPreview | null>(null);
  const [savedHost, setSavedHost] = useState<string | null>(null);
  const [failure, setFailure] = useState<FailureInfo | null>(null);
  const [showDetails, setShowDetails] = useState(false);

  const urlRef = useRef<TextInput>(null);
  const tokenRef = useRef<TextInput>(null);

  useEffect(() => {
    let alive = true;
    loadCredentials()
      .then((creds) => {
        if (!alive || !creds) return;
        setSavedHost(hostOf(creds.baseUrl).toLowerCase());
      })
      .catch(() => {
        if (alive && hasSavedServer && connectionMode === 'live' && serverUrl) {
          setSavedHost(hostOf(serverUrl).toLowerCase());
        }
      });
    return () => {
      alive = false;
    };
  }, [hasSavedServer, connectionMode, serverUrl]);

  const validateInputs = () => {
    const checkedUrl = checkUrl(url);
    const trimmedToken = token.trim();
    const tokenError = isValidToken(trimmedToken)
      ? undefined
      : /\s/.test(trimmedToken)
        ? 'The token cannot contain spaces or line breaks.'
        : `The token needs at least ${MIN_TOKEN_LENGTH} characters.`;
    const next = { url: checkedUrl.error, token: tokenError };
    setErrors(next);
    if (next.url) {
      urlRef.current?.focus();
      return null;
    }
    if (next.token) {
      tokenRef.current?.focus();
      return null;
    }
    return { normalizedUrl: checkedUrl.value!, trimmedToken };
  };

  const checkServer = async () => {
    if (checking || pairing) return;
    const valid = validateInputs();
    if (!valid) return;
    const { normalizedUrl, trimmedToken } = valid;
    const host = hostOf(normalizedUrl);

    setFailure(null);
    setShowDetails(false);
    setChecking(true);
    setUrl(normalizedUrl);

    const tempClient = new ApiClient({ baseUrl: normalizedUrl, token: trimmedToken });
    try {
      const endpoints = createEndpoints(tempClient);
      const health = await endpoints.health();
      if (!health || health.ok !== true) {
        throw new ApiError('non_json', 'The health response did not report ok: true.', {
          detail: JSON.stringify(health ?? null),
        });
      }
      const originChanged = Boolean(savedHost && savedHost !== host.toLowerCase());
      setPreview({
        normalizedUrl,
        host,
        version: typeof health.version === 'string' ? health.version : undefined,
        tools: typeof health.tools === 'number' ? health.tools : undefined,
        originChanged,
        previousHost: savedHost ?? undefined,
      });
      setStep('preview');
    } catch (error) {
      setFailure(classifyFailure(error, host));
    } finally {
      tempClient.dispose();
      setChecking(false);
    }
  };

  const completePair = async () => {
    if (!preview || pairing || checking) return;
    const trimmedToken = token.trim();
    if (!isValidToken(trimmedToken)) {
      setStep('credentials');
      setErrors({ token: `The token needs at least ${MIN_TOKEN_LENGTH} characters.` });
      return;
    }

    setFailure(null);
    setShowDetails(false);
    setPairing(true);
    try {
      await pairWithServer(preview.normalizedUrl, trimmedToken);
      setToken('');
      setShowToken(false);
      setStep('notifications');
    } catch (error) {
      setFailure(classifyFailure(error, preview.host));
      setStep('credentials');
    } finally {
      setPairing(false);
    }
  };

  const allowNotifications = async () => {
    const allowed = await requestPushPermission();
    setAlerts(allowed);
    setStep('ready');
    const saved = allowed ? await loadCredentials().catch(() => null) : null;
    if (saved) await registerFcmToken(createEndpoints(new ApiClient(saved)));
  };

  const enter = () => router.replace(asHref('/(tabs)/home'));

  const enterDemo = () => {
    if (checking || pairing) return;
    setToken('');
    switchToDemoMode();
    router.replace(asHref('/(tabs)/home'));
  };

  return (
    <ScreenScroll>
      <View style={styles.brand}>
        <NextRoleMark size={64} />
        <View style={styles.brandText}>
          <ThemedText variant="display" accessibilityRole="header">
            NextRole
          </ThemedText>
          <ThemedText tone="secondary">
            Your private AI job-hunt hub
          </ThemedText>
        </View>
      </View>

      {step === 'credentials' ? (
        <>
          <View
            style={[
              styles.highlights,
              { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle },
            ]}
          >
            {HIGHLIGHTS.map(({ icon: Icon, text }) => (
              <View key={text} style={styles.highlightRow}>
                <Icon size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
                <ThemedText variant="caption" tone="secondary" style={styles.flex}>
                  {text}
                </ThemedText>
              </View>
            ))}
          </View>

          <Field
            inputRef={urlRef}
            label="Server address"
            helper="https:// is added automatically if omitted."
            placeholder="hub.example.com"
            value={url}
            onChangeText={(next) => {
              setUrl(next);
              if (errors.url) setErrors((prev) => ({ ...prev, url: undefined }));
            }}
            onBlur={() => {
              const trimmed = url.trim();
              if (trimmed && !/^https?:\/\//i.test(trimmed)) {
                setUrl(`https://${trimmed}`);
              }
            }}
            error={errors.url}
            keyboardType="url"
            textContentType="URL"
            returnKeyType="next"
            onSubmitEditing={() => tokenRef.current?.focus()}
            trailing={
              url.length > 0 ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Clear server address"
                  onPress={() => setUrl('')}
                  style={styles.inlineBtn}
                  hitSlop={spacing.s1}
                >
                  <ThemedText variant="caption" tone="accent">
                    Clear
                  </ThemedText>
                </Pressable>
              ) : null
            }
          />

          <Field
            inputRef={tokenRef}
            label="Access token"
            helper="Long-press inside the field to paste your server token."
            placeholder="Paste token (32+ characters)"
            value={token}
            onChangeText={(next) => {
              setToken(next);
              if (errors.token) setErrors((prev) => ({ ...prev, token: undefined }));
            }}
            error={errors.token}
            secureTextEntry={!showToken}
            textContentType="none"
            returnKeyType="go"
            onSubmitEditing={() => void checkServer()}
            trailing={
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={showToken ? 'Hide access token' : 'Show access token'}
                onPress={() => setShowToken((prev) => !prev)}
                style={styles.iconBtn}
                hitSlop={spacing.s1}
              >
                {showToken ? (
                  <EyeOff size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                ) : (
                  <Eye size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                )}
              </Pressable>
            }
          />

          {failure ? (
            <View
              accessibilityLiveRegion="polite"
              style={[styles.errorCard, { backgroundColor: colors.dangerSoft, borderColor: colors.danger }]}
            >
              <ThemedText strong color={colors.dangerInk}>
                {failure.title}
              </ThemedText>
              <ThemedText variant="caption" color={colors.dangerInk}>
                {failure.message}
              </ThemedText>
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ expanded: showDetails }}
                onPress={() => setShowDetails((prev) => !prev)}
                style={styles.detailsToggle}
              >
                <ThemedText variant="caption" strong color={colors.dangerInk}>
                  {showDetails ? 'Hide technical details' : 'Show technical details'}
                </ThemedText>
                {showDetails ? (
                  <ChevronUp size={16} strokeWidth={1.75} color={colors.dangerInk} />
                ) : (
                  <ChevronDown size={16} strokeWidth={1.75} color={colors.dangerInk} />
                )}
              </Pressable>
              {showDetails ? (
                <View style={[styles.detailsBox, { backgroundColor: colors.canvasSunken }]}>
                  <ThemedText variant="caption" mono selectable color={colors.inkPrimary}>
                    {failure.technical}
                  </ThemedText>
                </View>
              ) : null}
            </View>
          ) : null}

          <ActionButton
            label={checking ? 'Checking server…' : 'Check & continue'}
            icon={Server}
            loading={checking}
            onPress={() => void checkServer()}
          />
          <ActionButton
            label="Continue in Demo Mode"
            variant="quiet"
            disabled={checking || pairing}
            onPress={enterDemo}
          />
        </>
      ) : null}

      {step === 'preview' && preview ? (
        <View style={styles.block}>
          <View
            style={[
              styles.previewCard,
              { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle },
            ]}
          >
            <View style={styles.previewHead}>
              <CheckCircle2 size={layout.iconMd} strokeWidth={1.75} color={colors.verified} />
              <View style={styles.flex}>
                <ThemedText variant="title">Server reachable</ThemedText>
                <ThemedText variant="caption" tone="secondary" mono selectable>
                  {preview.host}
                </ThemedText>
              </View>
            </View>
            <View style={styles.previewMeta}>
              <StatusChip
                tone="verified"
                label={preview.version ? `Version ${preview.version}` : 'NextRole ready'}
              />
              {typeof preview.tools === 'number' ? (
                <StatusChip tone="neutral" tnum label={`${preview.tools} tools`} />
              ) : null}
              <StatusChip tone="neutral" label="HTTPS" />
            </View>
          </View>

          {preview.originChanged ? (
            <View
              style={[
                styles.warningCard,
                { backgroundColor: colors.attentionSoft, borderColor: colors.attentionBorder },
              ]}
            >
              <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <View style={styles.flex}>
                <ThemedText strong color={colors.attentionInk}>
                  Switching server host
                </ThemedText>
                <ThemedText variant="caption" color={colors.attentionInk}>
                  {`This phone was paired with ${preview.previousHost ?? 'another server'}. Pairing with ${preview.host} replaces saved credentials and clears cached data from the previous server.`}
                </ThemedText>
              </View>
            </View>
          ) : null}

          <ActionButton
            label={
              pairing
                ? 'Pairing…'
                : preview.originChanged
                  ? 'Switch server & pair'
                  : 'Pair this phone'
            }
            icon={Server}
            loading={pairing}
            onPress={() => void completePair()}
          />
          <ActionButton
            label="Edit address or token"
            variant="secondary"
            disabled={pairing}
            onPress={() => {
              setStep('credentials');
              setFailure(null);
            }}
          />
        </View>
      ) : null}

      {step === 'notifications' ? (
        <View style={styles.block}>
          <View style={styles.previewMeta}>
            <StatusChip tone="verified" label="Paired with your server" />
            {preview?.version ? <StatusChip tone="neutral" label={`v${preview.version}`} /> : null}
            {typeof preview?.tools === 'number' ? (
              <StatusChip tone="neutral" tnum label={`${preview.tools} tools`} />
            ) : null}
          </View>
          <ThemedText variant="title">Get told when a run needs you</ThemedText>
          <ThemedText tone="secondary">
            Codes and sign-in checks expire quickly. Notifications let you answer in time.
          </ThemedText>
          <ActionButton label="Allow notifications" icon={Bell} onPress={() => void allowNotifications()} />
          <ActionButton label="Not now" variant="quiet" onPress={() => setStep('ready')} />
        </View>
      ) : null}

      {step === 'ready' ? (
        <View style={styles.block}>
          <StatusChip tone="verified" label="Paired with your server" />
          <StatusChip
            tone={alerts ? 'verified' : 'neutral'}
            label={alerts ? 'Notifications on' : 'Notifications off'}
          />
          <ActionButton label="Enter workspace" onPress={enter} />
        </View>
      ) : null}
    </ScreenScroll>
  );
}

interface FieldProps extends TextInputProps {
  label: string;
  helper?: string;
  error?: string;
  inputRef: React.RefObject<TextInput>;
  trailing?: React.ReactNode;
}

function Field({ label, helper, error, inputRef, trailing, ...rest }: FieldProps) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.field}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      <View
        style={[
          styles.inputWrap,
          {
            backgroundColor: colors.canvasSunken,
            borderColor: error ? colors.danger : focused ? colors.accent : colors.borderStrong,
            borderWidth: error || focused ? 1.5 : StyleSheet.hairlineWidth,
          },
        ]}
      >
        <TextInput
          ref={inputRef}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          accessibilityLabel={label}
          placeholderTextColor={colors.inkTertiary}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          {...rest}
          style={[
            textVariants.body,
            !fontsLoaded && styles.systemFont,
            styles.input,
            { color: colors.inkPrimary },
          ]}
        />
        {trailing}
      </View>
      {error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : helper ? (
        <ThemedText variant="caption" tone="tertiary">
          {helper}
        </ThemedText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  brand: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
    paddingTop: spacing.s1,
  },
  brandText: { flex: 1, gap: spacing.micro / 2 },
  highlights: {
    padding: spacing.s2,
    gap: spacing.s1 + 2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  highlightRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 + 2 },
  flex: { flex: 1, gap: spacing.micro / 2 },
  block: { gap: spacing.s2 },
  field: { gap: spacing.micro },
  inputWrap: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    paddingStart: spacing.s2,
    paddingEnd: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  input: {
    flex: 1,
    minHeight: layout.minTouchTarget,
    paddingVertical: spacing.s1,
  },
  iconBtn: {
    width: layout.minTouchTarget - spacing.s1,
    height: layout.minTouchTarget - spacing.s1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  inlineBtn: {
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    justifyContent: 'center',
  },
  errorCard: {
    padding: spacing.s2,
    gap: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  detailsToggle: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingTop: spacing.micro,
  },
  detailsBox: {
    padding: spacing.s1 + 2,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  previewCard: {
    padding: spacing.s2,
    gap: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  previewHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 + 2 },
  previewMeta: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  warningCard: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s1 + 2,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  systemFont: { fontFamily: undefined },
});
