import { router } from 'expo-router';
import { Bell, Server } from 'lucide-react-native';
import React, { useRef, useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { ActionButton, asHref, ScreenScroll, StatusChip, ThemedText } from '@/components';
import { ApiClient, createEndpoints } from '@/api';
import { registerFcmToken, requestPushPermission } from '@/notifications';
import { useAppStore } from '@/state';
import { isValidToken, loadCredentials, MIN_TOKEN_LENGTH, normalizeBaseUrl } from '@/storage';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';


type Step = 'credentials' | 'notifications' | 'ready';

function checkUrl(value: string): string | undefined {
  try {
    normalizeBaseUrl(value);
    return undefined;
  } catch (error) {
    return (error as Error).message;
  }
}

export default function PairScreen() {
  const { pairWithServer, switchToDemoMode } = useAppStore();
  const [step, setStep] = useState<Step>('credentials');
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [errors, setErrors] = useState<{ url?: string; token?: string }>({});
  const [checking, setChecking] = useState(false);
  const [alerts, setAlerts] = useState(false);
  const urlRef = useRef<TextInput>(null);
  const tokenRef = useRef<TextInput>(null);
  const [failure, setFailure] = useState<string>();

  const connect = async () => {
    if (checking) return;
    const next = {
      url: checkUrl(url.trim()),
      token: isValidToken(token) ? undefined : `The token needs at least ${MIN_TOKEN_LENGTH} characters.`,
    };
    setErrors(next);
    if (next.url) return urlRef.current?.focus();
    if (next.token) return tokenRef.current?.focus();
    setFailure(undefined);
    setChecking(true);
    try {
      await pairWithServer(url, token);
      setToken('');
      setStep('notifications');
    } catch (error) {
      setFailure(error instanceof Error ? error.message : 'Could not pair with that server.');
    } finally {
      setChecking(false);
    }
  };

  const allowNotifications = async () => {
    const allowed = await requestPushPermission();
    setAlerts(allowed);
    setStep('ready');
    // Registration at pairing time ran before permission existed, so register again now.
    const saved = allowed ? await loadCredentials().catch(() => null) : null;
    if (saved) await registerFcmToken(createEndpoints(new ApiClient(saved)));
  };

  const enter = () => router.replace(asHref('/(tabs)/home'));

  const enterDemo = () => {
    if (checking) return;
    setToken('');
    switchToDemoMode();
    router.replace(asHref('/(tabs)/home'));
  };

  return (
    <ScreenScroll>
      <View style={styles.intro}>
        <ThemedText variant="display" accessibilityRole="header">
          Pair your hub
        </ThemedText>
        <ThemedText tone="secondary">
          Connect to your own server. The app talks to that address only.
        </ThemedText>
      </View>

      {step === 'credentials' ? (
        <>
          <Field
            inputRef={urlRef}
            label="Server address"
            placeholder="https://hub.example.com"
            value={url}
            onChangeText={setUrl}
            error={errors.url}
            keyboardType="url"
            textContentType="URL"
            returnKeyType="next"
            onSubmitEditing={() => tokenRef.current?.focus()}
          />
          <Field
            inputRef={tokenRef}
            label="Access token"
            placeholder="Paste the token from your server"
            value={token}
            onChangeText={setToken}
            error={errors.token}
            secureTextEntry
            textContentType="none"
            returnKeyType="go"
            onSubmitEditing={() => void connect()}
          />
          {failure ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {failure}
            </ThemedText>
          ) : null}
          <ActionButton
            label={checking ? 'Checking server…' : 'Pair'}
            icon={Server}
            loading={checking}
            onPress={() => void connect()}
          />
          <ActionButton label="Continue in Demo Mode" variant="quiet" disabled={checking} onPress={enterDemo} />
        </>
      ) : (
        <StatusChip tone="verified" label="Paired with your server" />
      )}

      {step === 'notifications' ? (
        <View style={styles.block}>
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
          <StatusChip tone={alerts ? 'verified' : 'neutral'} label={alerts ? 'Notifications on' : 'Notifications off'} />
          <ActionButton label="Enter workspace" onPress={enter} />
        </View>
      ) : null}
    </ScreenScroll>
  );
}

interface FieldProps extends TextInputProps {
  label: string;
  error?: string;
  inputRef: React.RefObject<TextInput>;
}

function Field({ label, error, inputRef, ...rest }: FieldProps) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.field}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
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
          {
            color: colors.inkPrimary,
            backgroundColor: colors.canvasSunken,
            borderColor: error ? colors.danger : focused ? colors.accent : colors.borderStrong,
            borderWidth: error || focused ? spacing.micro / 2 : StyleSheet.hairlineWidth,
          },
        ]}
      />
      {error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  intro: { gap: spacing.s1 },
  block: { gap: spacing.s2 },
  field: { gap: spacing.micro },
  input: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  systemFont: { fontFamily: undefined },
});
