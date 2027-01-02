import { FlashList } from '@shopify/flash-list';
import { Plus, RefreshCw, Save, Trash2 } from 'lucide-react-native';
import React, { memo, useCallback, useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  ActionButton,
  HeroHeader,
  RecessedBottomSheet,
  StateView,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { StatusBarScrim } from '@/components/StatusBarScrim';
import { shallowEqual, useStoreSelector } from '@/state';
import { spacing, layout, useTheme } from '@/theme';
import type { FormQuestion } from '@/types';
import { afterSave, codePointLength, formatRelativeTime } from '@/utils';

import { Card, Chips, Field, goBack } from './_layout';

const MAX = 1000;
type Tab = 'pending' | 'vault';

function answerError(value: string): string | undefined {
  if (!value.trim()) return 'Write an answer first.';
  if (codePointLength(value) > MAX) return `Shorten the answer to ${MAX} characters.`;
  return undefined;
}

function scopeLabel(item: FormQuestion): string {
  if (item.scope === 'global') return 'All companies';
  if (item.scope === 'company' && item.company) return item.company;
  if (item.scope === 'country') return item.company ? `${item.company} (country)` : 'By country';
  if (item.company) return item.company;
  return item.scope ? item.scope.replace(/_/g, ' ') : 'All companies';
}

function parseSelected(raw: string, options: string[]): string[] {
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) return parsed.map(String).filter((x) => options.includes(x));
  } catch {
    // Plain text value.
  }
  return raw ? raw.split(',').map((s) => s.trim()).filter((x) => options.includes(x)) : [];
}

export default function QuestionsScreen() {
  const { formQuestions, addCustomQuestion, answerFormQuestion, deleteQuestion, syncNow } = useStoreSelector(
    (s) => ({
      formQuestions: s.formQuestions,
      addCustomQuestion: s.addCustomQuestion,
      answerFormQuestion: s.answerFormQuestion,
      deleteQuestion: s.deleteQuestion,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const bottom = useBottomClearance();
  const [tab, setTab] = useState<Tab>('pending');
  const [adding, setAdding] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [errors, setErrors] = useState<{ question?: string; answer?: string }>({});

  const pending = useMemo(
    () => formQuestions.filter((q) => q.status === 'pending').sort((a, b) => Number(b.live) - Number(a.live)),
    [formQuestions]
  );
  const vault = useMemo(
    () => formQuestions.filter((q) => q.status === 'answered' && q.id > 0),
    [formQuestions]
  );
  const list = tab === 'pending' ? pending : vault;

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await syncNow();
    } finally {
      setRefreshing(false);
    }
  }, [syncNow]);

  const add = () => {
    const next = { question: question.trim() ? undefined : 'Write the question.', answer: answerError(answer) };
    setErrors(next);
    if (next.question || next.answer) return;
    afterSave(addCustomQuestion(question, answer), (saved) => {
      if (!saved) return setErrors({ answer: 'The server did not save this answer.' });
      setQuestion('');
      setAnswer('');
      setAdding(false);
      setTab('vault');
    });
  };

  const side = useMemo(
    () => ({ paddingStart: insets.left + spacing.s2, paddingEnd: insets.right + spacing.s2 }),
    [insets.left, insets.right]
  );

  const renderItem = useCallback(
    ({ item }: { item: FormQuestion }) => (
      <View style={[side, styles.itemWrap]}>
        <QuestionCard
          item={item}
          onAnswer={answerFormQuestion}
          onDelete={deleteQuestion}
        />
      </View>
    ),
    [side, answerFormQuestion, deleteQuestion]
  );

  const header = (
    <View style={styles.header}>
      <HeroHeader
        title="Form questions"
        subtitle="Answers are reused only for matching scopes"
        onBack={goBack}
        trailing={
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Refresh questions"
            hitSlop={spacing.s2}
            disabled={refreshing}
            onPress={() => void refresh()}
          >
            <RefreshCw
              size={layout.iconMd}
              strokeWidth={1.75}
              color={refreshing ? colors.inkTertiary : colors.inkPrimary}
            />
          </Pressable>
        }
      />
      <View style={[styles.controls, side]}>
        <Chips<Tab>
          options={[
            { value: 'pending', label: 'Pending', count: pending.length },
            { value: 'vault', label: 'Memory vault', count: vault.length },
          ]}
          value={tab}
          onChange={setTab}
        />
        <ActionButton label="Add custom answer" variant="secondary" icon={Plus} onPress={() => setAdding(true)} />
      </View>
    </View>
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <StatusBarScrim tone="panel" />
      <FlashList
        data={list}
        estimatedItemSize={220}
        keyboardShouldPersistTaps="handled"
        keyExtractor={(item) => String(item.id)}
        ListHeaderComponent={header}
        ListEmptyComponent={
          <View style={[side, styles.emptyWrap]}>
            <StateView
              state="empty"
              title={tab === 'pending' ? 'No forms are waiting on you' : 'The memory vault is empty'}
              actionLabel="Add custom answer"
              onAction={() => setAdding(true)}
            />
          </View>
        }
        contentContainerStyle={{ paddingBottom: bottom }}
        renderItem={renderItem}
      />

      <RecessedBottomSheet visible={adding} onClose={() => setAdding(false)} snapPoints={['80%']}>
        <ThemedText variant="title">Add custom answer</ThemedText>
        <Field label="Question" placeholder="Are you open to relocation?" value={question} onChangeText={setQuestion} error={errors.question} multiline />
        <Field label="Answer" placeholder="Yes, within India." value={answer} onChangeText={setAnswer} error={errors.answer} max={MAX} multiline />
        <ActionButton label="Save answer" icon={Save} onPress={add} />
      </RecessedBottomSheet>
    </View>
  );
}

interface QuestionCardProps {
  item: FormQuestion;
  onAnswer: (id: number, answer: string) => boolean | Promise<boolean>;
  onDelete: (id: number) => void;
}

const QuestionCard = memo(function QuestionCard({ item, onAnswer, onDelete }: QuestionCardProps) {
  const options = useMemo(
    () => (Array.isArray(item.options) ? item.options.filter((o) => o.trim().length > 0) : []),
    [item.options]
  );
  const isYesNo = useMemo(
    () =>
      options.length === 0 &&
      /^(are you|do you|have you|will you|can you|is it|would you)\b/i.test(item.question.trim()),
    [options.length, item.question]
  );
  const isMulti = Boolean(item.multi) && options.length > 0;

  const [draft, setDraft] = useState(item.answer);
  const [selected, setSelected] = useState<string[]>(() => (isMulti ? parseSelected(item.answer, options) : []));
  const [typingCustom, setTypingCustom] = useState(options.length === 0 || (Boolean(item.answer) && !options.includes(item.answer)));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const [savedOk, setSavedOk] = useState(false);

  const effectiveAnswer = isMulti ? (selected.length > 0 ? JSON.stringify(selected) : '') : draft;

  const save = async () => {
    const problem = answerError(effectiveAnswer);
    setError(problem);
    setSavedOk(false);
    if (problem || saving) return;
    setSaving(true);
    try {
      const ok = await onAnswer(item.id, effectiveAnswer);
      if (ok === false) {
        setError('Could not save this answer. Try again.');
      } else {
        setSavedOk(true);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this answer.');
    } finally {
      setSaving(false);
    }
  };

  const metaLine = [
    scopeLabel(item),
    item.job_title,
    item.source?.replace(/_/g, ' '),
    item.updated_at ? formatRelativeTime(item.updated_at) : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Card>
      <View style={styles.badges}>
        {item.live ? <StatusChip tone="attention" label="Live form waiting" /> : null}
        <StatusChip tone="neutral" label={scopeLabel(item)} />
      </View>
      <ThemedText strong>{item.question}</ThemedText>
      {metaLine ? (
        <ThemedText variant="caption" tone="tertiary" tnum>
          {metaLine}
        </ThemedText>
      ) : null}
      {item.hint ? (
        <ThemedText variant="caption" tone="secondary">
          {item.hint}
        </ThemedText>
      ) : null}

      {isMulti ? (
        <Chips<string>
          label="Select one or more"
          options={options.map((opt) => ({ value: opt, label: opt }))}
          value={selected}
          onChange={(opt) => {
            setSavedOk(false);
            setError(undefined);
            setSelected((prev) => (prev.includes(opt) ? prev.filter((x) => x !== opt) : [...prev, opt]));
          }}
        />
      ) : options.length > 0 ? (
        <>
          <Chips<string>
            label="Options"
            options={options.map((opt) => ({ value: opt, label: opt }))}
            value={typingCustom ? '' : draft}
            onChange={(opt) => {
              setTypingCustom(false);
              setDraft(opt);
              setError(undefined);
              setSavedOk(false);
            }}
          />
          {!typingCustom ? (
            <ActionButton
              label="Write custom answer"
              variant="quiet"
              onPress={() => {
                setTypingCustom(true);
                setDraft('');
              }}
            />
          ) : null}
        </>
      ) : isYesNo ? (
        <Chips<'Yes' | 'No'>
          label="Quick choice"
          options={[
            { value: 'Yes', label: 'Yes' },
            { value: 'No', label: 'No' },
          ]}
          value={draft === 'Yes' || draft === 'No' ? draft : undefined}
          onChange={(choice) => {
            setDraft(choice);
            setError(undefined);
            setSavedOk(false);
          }}
        />
      ) : null}

      {(!isMulti && (options.length === 0 || typingCustom)) ? (
        <Field
          label="Your answer"
          value={draft}
          onChangeText={(text) => {
            setDraft(text);
            setError(undefined);
            setSavedOk(false);
          }}
          error={error}
          max={MAX}
          multiline
        />
      ) : error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : null}

      {savedOk ? <StatusChip tone="verified" label="Saved" /> : null}

      <View style={styles.actions}>
        <ActionButton
          label={saving ? 'Saving…' : 'Save answer'}
          icon={Save}
          loading={saving}
          onPress={() => void save()}
          style={styles.flex}
        />
        <ActionButton label="Delete" variant="quiet" icon={Trash2} onPress={() => onDelete(item.id)} />
      </View>
    </Card>
  );
});

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s2, paddingBottom: spacing.s2 },
  controls: { gap: spacing.s2 },
  itemWrap: { paddingBottom: spacing.s2 },
  emptyWrap: { paddingTop: spacing.s3 },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
