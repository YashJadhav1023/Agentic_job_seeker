import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, StateView, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing } from '@/theme';
import type { GuidedQuestion } from '@/types';
import { afterSave, formatIdempotencyKey, generateIdempotencyKey } from '@/utils';

import { Chips, Field, goBack, Screen } from '../agent/_layout';

function validate(q: GuidedQuestion, value: string): string | undefined {
  const v = value.trim();
  if (!v) return q.required ? 'This answer is required.' : undefined;
  if (q.type === 'number') {
    const n = Number(v);
    if (!Number.isFinite(n)) return 'Enter a number.';
    if (q.whole && !Number.isInteger(n)) return 'Enter a whole number.';
    if ((q.min !== undefined && n < q.min) || (q.max !== undefined && n > q.max)) return `Use ${q.min} to ${q.max}.`;
  }
  if (q.type === 'list' && v.split(',').some((part) => !part.trim())) return 'Remove empty entries.';
  return undefined;
}

export default function GuidedScreen() {
  const { guidedQuestions, saveGuidedAnswers, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      guidedQuestions: s.guidedQuestions,
      saveGuidedAnswers: s.saveGuidedAnswers,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const [token, setToken] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string>();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string>();
  const [review, setReview] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const total = guidedQuestions.length;
  const q = guidedQuestions[step];
  const valueOf = (item: GuidedQuestion) => answers[item.key] ?? item.current_value ?? '';
  const changes = guidedQuestions.filter((item) => valueOf(item).trim() !== (item.current_value ?? '').trim());

  const set = (value: string) => {
    setAnswers((prev) => ({ ...prev, [q.key]: value }));
    setError(undefined);
  };

  /** Only typed answers go to the server, in the shape each question type expects. */
  const typed = () =>
    Object.fromEntries(
      changes.map((item) => {
        const value = valueOf(item).trim();
        if (item.type === 'number') return [item.key, Number(value)];
        if (item.type === 'list') return [item.key, value.split(',').map((part) => part.trim())];
        if (item.type === 'money') {
          const [amount, currency = '', period = ''] = value.split(/\s+/);
          return [item.key, { amount: Number(amount), currency: currency.toUpperCase(), period, basis: '' }];
        }
        return [item.key, value];
      })
    );

  const why = (failure: unknown) => (failure instanceof Error ? failure.message : 'The server did not answer.');

  const previewLive = async () => {
    if (!liveApi) return;
    setToken(undefined);
    setFailed(undefined);
    try {
      const reply = (await liveApi.previewGuided(typed())) as { review?: string } | null;
      if (!reply?.review) return setFailed('The server returned no review code. Nothing can be saved.');
      setToken(reply.review);
      setReview(reply.review);
    } catch (failure) {
      setFailed(why(failure));
    }
  };

  const saveLive = async () => {
    if (!liveApi || !token || busy) return;
    setBusy(true);
    setFailed(undefined);
    try {
      const reply = (await liveApi.saveGuided(typed(), token)) as { saved?: boolean } | null;
      if (reply?.saved !== true) return setFailed('The server did not save these answers.');
      setAnswers({});
      setDone(true);
      await syncNow();
    } catch (failure) {
      setFailed(why(failure));
    } finally {
      setBusy(false);
    }
  };

  const next = () => {
    const problem = validate(q, valueOf(q));
    setError(problem);
    if (problem) return;
    if (step === total - 1) {
      if (liveApi) void previewLive();
      else setReview(generateIdempotencyKey());
    }
    setStep(step + 1);
  };

  const back = () => {
    setError(undefined);
    setReview(null);
    setStep(Math.max(0, step - 1));
  };

  const save = () => {
    const answered = Object.fromEntries(changes.map((item) => [item.key, valueOf(item).trim()]));
    if (liveApi) return void saveLive();
    afterSave(saveGuidedAnswers(answered), (saved) => {
      if (!saved) return;
      setAnswers({});
      setDone(true);
    });
  };

  return (
    <Screen title="Guided questions" subtitle="One answer at a time" emptyTitle="No questions to answer">
      {done ? (
        <StateView state="empty" title="Answers saved" message="The profile has a new version." actionLabel="Back to profile" onAction={goBack} />
      ) : q ? (
        <>
          <ThemedText variant="caption" tone="secondary" tnum>
            {`${q.group}  Question ${step + 1} of ${total}`}
          </ThemedText>
          <ThemedText variant="title">{q.question}</ThemedText>
          {q.options.length > 0 ? (
            <Chips options={q.options} value={valueOf(q)} onChange={set} />
          ) : (
            <Field
              key={q.key}
              label={
                liveApi && q.type === 'money'
                  ? 'Amount, currency and period, such as 1200000 INR year'
                  : q.unit
                    ? `Answer in ${q.unit}`
                    : 'Answer'
              }
              value={valueOf(q)}
              onChangeText={set}
              error={error}
              keyboardType={q.type === 'number' ? 'decimal-pad' : 'default'}
            />
          )}
          {q.options.length > 0 && error ? (
            <ThemedText variant="caption" tone="danger">
              {error}
            </ThemedText>
          ) : null}
          <View style={styles.actions}>
            <ActionButton label="Previous" variant="secondary" disabled={step === 0} onPress={back} />
            <ActionButton label={step === total - 1 ? 'Preview changes' : 'Next question'} onPress={next} style={styles.flex} />
          </View>
        </>
      ) : (
        <>
          <ThemedText variant="title">Preview changes</ThemedText>
          {changes.length === 0 ? (
            <StatusChip label="Nothing changed" />
          ) : (
            <HairlineGroup>
              {changes.map((item) => (
                <HairlineRow
                  key={item.key}
                  title={item.question}
                  subtitle={`Before: ${item.current_value || 'empty'}\nAfter: ${valueOf(item) || 'empty'}`}
                />
              ))}
            </HairlineGroup>
          )}
          {failed ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {failed}
            </ThemedText>
          ) : null}
          {review ? (
            <ThemedText variant="caption" tone="tertiary" tnum>
              {`Review token ${formatIdempotencyKey(review)}`}
            </ThemedText>
          ) : null}
          <ActionButton label="Save answers" disabled={changes.length === 0 || (liveApi !== null && !token) || busy} onPress={save} />
          <ActionButton label="Edit answers" variant="quiet" onPress={back} />
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
