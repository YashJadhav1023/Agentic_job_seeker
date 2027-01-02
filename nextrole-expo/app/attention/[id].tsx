import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { Check, MonitorSmartphone, SkipForward } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet } from 'react-native';

import { ActionButton, asHref, OtpInput, StateView, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, DEFAULT_BLURHASH, radius, useTheme } from '@/theme';
import type { AttentionItem } from '@/types';
import { afterSave, codePointLength } from '@/utils';

import { Chips, Field, goBack, Notice, Screen, timeLeft, useNow } from '../(tabs)/agent/_layout';

const MAX = 1000;
// Mock stand-in for GET /attention/{rid}/image. Held in memory only.
const CAPTCHA_PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAPAAAABQCAAAAAACIqegAAAC1ElEQVR42u3aWXKEIBAGYI7D6TiJB+UYqYwyLL3Y0JhUMj9Plgvtp0gLGvKHlQAwwAADDDDAAAMMMMCPgaNavAGfqtG6HmCAAQYY4D8Gnq75mTNbu4bSGoABtp3wlMEFVnYCGGCAd/c36V22ibV9yrY0xOWO2Q9OpPwMmAnLgo/jODaCr1jv9Z35OXCNcu13rpDu8HGVhXDdhhokknvuAN++h55xx7rK2ShNWoZbwEo7ysomN7hcZVpXbC6E+gxTuAGs9RTX5ifAY6MalknHqXZaFX4LrvVqd2I7mLYcsjyQg6WrUJ7xSCqVrw3TwExdlgy+58bc3gwrWHnGi9fW+sf25QMzXaGw3MQNK8mggVOF3voZ8iqY6zSk5Ro2rGe/CudCKK1/4R2K7sd3Gtr+G8BnRfUZt4BraBdY6DRkcDnCCe57Xv0Fhu9E1sBSp6GAr7A+sJADeThN2atg+XgNfB4XkmNCR0sKzB3vu03tzHTM+iAspRTYTGECn0fq13Ts3NpucxVs7vXYzB2yJDY8vtkILjV26exbvACeyGviBAAv1s++4xqnHd+7FXiamEmpw77sBuf5F6A+6c+Cr+XENHUdzLfGefDUdeuyggtcANEyOpO9K2COLCtI0l8GD2//2ujsxY15G9guZmaprJ8OrAwuj792jNktDuyNU6rhkr4HrI2gGniXuDeBc7p/A+IvigtsyDTjIGUXmG2uWb4ik2lYTjZivXVzd8fjNnBnYl6+08T4bQLM1M1waxmfcQ+4iU1nYKcGrFNgEkDh1iruhqXWLw/qZPpTYGbOvplM1/+SkIal9k8tyucSD1j78iXENfxoUlf18Ml/POI9dj+4Rxv/rKGr2qZuBy+/PTnBdLdpcFnPNXUv+Oa5XAb7P9kKTf0jwG1T/yjwx93hvOOP+FnwzkgrBWCAtz5Xv80FGGCAAQb4X4P/XgEYYIABBhhggH+vfAGIgztlXxl2AQAAAABJRU5ErkJggg==';

export default function AttentionDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { item, attentionSync, booting, syncNow } = useStoreSelector(
    (s) => ({
      item: s.attentionItems.find((a) => a.id === Number(id) && a.status === 'open'),
      attentionSync: s.attentionSync,
      booting: s.booting,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );

  // A tapped push can arrive before the first answer from the server: not found yet is not closed.
  if (!item && (booting || attentionSync === 'pending')) {
    return (
      <Screen title="Request" gate={false}>
        <StateView state="loading" />
      </Screen>
    );
  }
  if (!item) {
    const failed = attentionSync === 'failed';
    return (
      <Screen title={failed ? 'Request' : 'Request closed'} gate={false}>
        <StateView
          state={failed ? 'error' : 'empty'}
          title={failed ? 'Could not check this request' : 'This request is no longer open'}
          actionLabel="Retry"
          onAction={() => void syncNow()}
        />
        <ActionButton label="Go back" variant="quiet" onPress={goBack} />
      </Screen>
    );
  }
  return <Prompt key={item.id} item={item} />;
}

function Prompt({ item }: { item: AttentionItem }) {
  const { resolveAttentionValue, skipAttention, liveApi, lastErrorBanner } = useStoreSelector(
    (s) => ({
      resolveAttentionValue: s.resolveAttentionValue,
      skipAttention: s.skipAttention,
      liveApi: s.liveApi,
      lastErrorBanner: s.lastErrorBanner,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const now = useNow();
  const [value, setValue] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string>();
  const expired = new Date(item.expires_at).getTime() <= now;
  const needsBrowser = item.kind === 'login' || item.kind === 'human_check';
  const captcha = item.qtype === 'captcha';
  /** A human check without a captcha has nothing to type: it is solved in the remote view. */
  const typed = item.kind === 'otp' || item.kind === 'question' || captcha;
  const multi = item.expect?.multi === true;
  const max = item.expect?.max;
  const suggest = item.expect?.suggest;

  const [sending, setSending] = useState(false);
  const finish = (answer: string) => {
    if (sending) return;
    setSending(true);
    afterSave(resolveAttentionValue(item.id, answer), (saved) => {
      setSending(false);
      if (saved) goBack();
    });
  };

  const submit = () => {
    // Several choices go as a JSON list, so options that contain commas stay whole.
    const answer = multi && item.options ? (picked.length ? JSON.stringify(picked) : '') : value.trim();
    if (item.kind === 'otp' && answer.length < 4) return setError('Enter the full code.');
    if (!answer) return setError('Add an answer first.');
    if (max !== undefined && Number(answer.replace(/,/g, '')) > max) return setError(`Enter ${max} or less.`);
    if (codePointLength(answer) > MAX) return setError(`Shorten the answer to ${MAX} characters.`);
    finish(answer);
  };

  const change = (next: string) => {
    setValue(next);
    setError(undefined);
  };

  return (
    <Screen title={item.company ?? item.site} subtitle={item.site}>
      <StatusChip tone={expired ? 'danger' : 'attention'} tnum label={timeLeft(item, now)} />
      <ThemedText>{item.reason}</ThemedText>
      {item.google_sign_in_blocked ? <Notice tone="attention" text="Google sign-in is blocked in the remote window. Use email sign-in." /> : null}

      {liveApi && lastErrorBanner ? <Notice tone="danger" text={lastErrorBanner} /> : null}
      {item.has_image ? (
        <Image
          source={liveApi ? liveApi.attentionImageSource(item.id) : { uri: CAPTCHA_PNG }}
          cachePolicy="none"
          placeholder={{ blurhash: DEFAULT_BLURHASH }}
          contentFit="contain"
          accessibilityLabel="Verification image from the employer site"
          style={[styles.captcha, { backgroundColor: colors.canvasSunken, borderColor: colors.imageOutline }]}
        />
      ) : null}

      {item.kind === 'otp' ? (
        <OtpInput value={value} onChangeText={change} label="Verification code" error={error} />
      ) : null}
      {item.kind === 'question' && item.options ? (
        <>
          <Chips
            label={multi ? 'Choose all that apply' : undefined}
            options={item.options.map((o) => ({ value: o, label: o }))}
            value={multi ? picked : value}
            onChange={(next) => {
              if (!multi) return change(next);
              setPicked((prev) => (prev.includes(next) ? prev.filter((o) => o !== next) : [...prev, next]));
              setError(undefined);
            }}
          />
          {error ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {error}
            </ThemedText>
          ) : null}
        </>
      ) : null}
      {suggest ? (
        <>
          <ThemedText variant="caption" tone="secondary" selectable>
            {`You answered "${suggest.answer}" to "${suggest.question}".`}
          </ThemedText>
          <ActionButton label="Use my saved answer" variant="secondary" disabled={expired} onPress={() => finish('yes')} />
        </>
      ) : null}
      {(item.kind === 'question' && (!item.options || suggest)) || captcha ? (
        <Field
          label={captcha ? 'Characters in the image' : max !== undefined ? `A number up to ${max}` : 'Your answer'}
          keyboardType={max !== undefined ? 'numeric' : 'default'}
          value={value}
          onChangeText={change}
          error={error}
          max={MAX}
          autoCapitalize="none"
          autoCorrect={false}
          multiline={!captcha && max === undefined}
        />
      ) : null}

      {item.kind === 'login' ? (
        <ActionButton label="I signed in" icon={Check} disabled={expired} onPress={() => finish('done')} />
      ) : typed ? (
        <ActionButton label={item.kind === 'otp' ? 'Send code' : 'Send answer'} icon={Check} disabled={expired} onPress={submit} />
      ) : null}
      {needsBrowser ? (
        <ActionButton
          label="Open remote view"
          variant={typed || item.kind === 'login' ? 'secondary' : 'primary'}
          icon={MonitorSmartphone}
          disabled={expired}
          onPress={() => router.push(asHref(`/remote-view/${item.id}`))}
        />
      ) : null}
      <ActionButton
        label="Skip request"
        variant="quiet"
        icon={SkipForward}
        onPress={() => {
          skipAttention(item.id);
          goBack();
        }}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  captcha: {
    width: '100%',
    aspectRatio: 3,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
