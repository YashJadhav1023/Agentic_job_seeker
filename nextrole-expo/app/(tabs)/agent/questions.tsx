import { Plus, Save, Trash2 } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, RecessedBottomSheet, StateView, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { FormQuestion } from '@/types';
import { afterSave, codePointLength, formatRelativeTime } from '@/utils';

import { Card, Chips, Field, Screen } from './_layout';

const MAX = 1000;
type Tab = 'pending' | 'vault';

function answerError(value: string): string | undefined {
  if (!value.trim()) return 'Write an answer first.';
  if (codePointLength(value) > MAX) return `Shorten the answer to ${MAX} characters.`;
  return undefined;
}

export default function QuestionsScreen() {
  const { formQuestions, addCustomQuestion } = useAppStore();
  const [tab, setTab] = useState<Tab>('pending');
  const [adding, setAdding] = useState(false);
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [errors, setErrors] = useState<{ question?: string; answer?: string }>({});

  // Live (negative id) questions block a form right now, so they come first.
  const pending = formQuestions.filter((q) => q.status === 'pending').sort((a, b) => Number(b.live) - Number(a.live));
  const vault = formQuestions.filter((q) => q.status === 'answered' && q.id > 0);
  const list = tab === 'pending' ? pending : vault;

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

  return (
    <Screen title="Form questions" subtitle="Answers are reused on later forms" emptyTitle="No questions yet">
      <Chips<Tab>
        options={[
          { value: 'pending', label: 'Pending', count: pending.length },
          { value: 'vault', label: 'Memory vault', count: vault.length },
        ]}
        value={tab}
        onChange={setTab}
      />
      <ActionButton label="Add custom answer" variant="secondary" icon={Plus} onPress={() => setAdding(true)} />

      {list.length === 0 ? (
        <StateView
          state="empty"
          title={tab === 'pending' ? 'No forms are waiting on you' : 'The memory vault is empty'}
          actionLabel="Add custom answer"
          onAction={() => setAdding(true)}
        />
      ) : (
        list.map((item) => <QuestionCard key={item.id} item={item} />)
      )}

      <RecessedBottomSheet visible={adding} onClose={() => setAdding(false)} snapPoints={['80%']}>
        <ThemedText variant="title">Add custom answer</ThemedText>
        <Field label="Question" placeholder="Are you open to relocation?" value={question} onChangeText={setQuestion} error={errors.question} multiline />
        <Field label="Answer" placeholder="Yes, within India." value={answer} onChangeText={setAnswer} error={errors.answer} max={MAX} multiline />
        <ActionButton label="Save answer" icon={Save} onPress={add} />
      </RecessedBottomSheet>
    </Screen>
  );
}

function QuestionCard({ item }: { item: FormQuestion }) {
  const { answerFormQuestion, deleteQuestion } = useAppStore();
  const [draft, setDraft] = useState(item.answer);
  const [error, setError] = useState<string>();

  const save = () => {
    const problem = answerError(draft);
    setError(problem);
    if (!problem) answerFormQuestion(item.id, draft);
  };

  return (
    <Card>
      {item.live ? <StatusChip tone="attention" label="Live form waiting" /> : null}
      <ThemedText strong>{item.question}</ThemedText>
      <ThemedText variant="caption" tone="tertiary" tnum>
        {[item.job_title, item.company, item.source?.replace('_', ' '), formatRelativeTime(item.updated_at)]
          .filter(Boolean)
          .join('  ')}
      </ThemedText>
      {item.hint ? (
        <ThemedText variant="caption" tone="secondary">
          {item.hint}
        </ThemedText>
      ) : null}
      <Field label="Your answer" value={draft} onChangeText={setDraft} error={error} max={MAX} multiline />
      <View style={styles.actions}>
        <ActionButton label="Save answer" icon={Save} onPress={save} style={styles.flex} />
        <ActionButton label="Delete" variant="quiet" icon={Trash2} onPress={() => deleteQuestion(item.id)} />
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
