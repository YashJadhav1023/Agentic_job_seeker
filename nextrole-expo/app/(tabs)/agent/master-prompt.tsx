import { router } from 'expo-router';
import { ChevronDown, ChevronUp, Play, Save, Sparkles } from 'lucide-react-native';
import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { ActionButton, asHref, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { ANSWER_RULES_META } from '@/mocks';
import { shallowEqual, useStoreSelector } from '@/state';
import {
  BORDER_CURVE,
  fallbackWeightFamilies,
  layout,
  radius,
  spacing,
  textVariants,
  useTheme,
  variantWeightFamilies,
} from '@/theme';
import type { PromptAddition } from '@/types';
import { codePointLength } from '@/utils';

import { Card, Chips, Field, MonoBlock, Notice, Screen } from './_layout';

const MAX = 24_000;
type Tab = 'edit' | 'rules' | 'preview';

interface PromptEditorProps {
  value: string;
  onChangeText: (next: string) => void;
  error?: string;
}

const PromptEditor = memo(function PromptEditor({ value, onChangeText, error }: PromptEditorProps) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);
  const [displayCount, setDisplayCount] = useState(() => codePointLength(value));
  const timerRef = useRef<ReturnType<typeof setTimeout>>();

  useEffect(() => {
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      setDisplayCount(codePointLength(value));
    }, 150);
    return () => clearTimeout(timerRef.current);
  }, [value]);

  const sansFamily = fontsLoaded ? variantWeightFamilies.sans.regular : fallbackWeightFamilies.sans.fontFamily;
  const over = displayCount > MAX;

  return (
    <View style={styles.editorBlock}>
      <ThemedText variant="caption" tone="secondary">
        Master profile prompt
      </ThemedText>
      <TextInput
        value={value}
        onChangeText={onChangeText}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        multiline
        scrollEnabled
        autoCorrect={false}
        spellCheck={false}
        autoCapitalize="sentences"
        textAlignVertical="top"
        placeholder="Write or paste your facts here, one per line (e.g. AWS: 3 years, Notice period: 30 days)..."
        placeholderTextColor={colors.inkTertiary}
        accessibilityLabel="Master profile prompt"
        style={[
          textVariants.body,
          styles.editor,
          {
            fontFamily: sansFamily,
            color: colors.inkPrimary,
            backgroundColor: colors.canvasSunken,
            borderColor: error ? colors.danger : focused ? colors.accent : colors.borderStrong,
            borderWidth: error || focused ? 1.5 : StyleSheet.hairlineWidth,
          },
        ]}
      />
      <View style={styles.editorMeta}>
        <ThemedText variant="caption" tone="tertiary" style={styles.flex}>
          Never put passwords or codes here.
        </ThemedText>
        <ThemedText variant="caption" tnum tone={over ? 'danger' : 'tertiary'}>
          {`${displayCount.toLocaleString()} of ${MAX.toLocaleString()} chars`}
        </ThemedText>
      </View>
      {error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : null}
    </View>
  );
});

interface QaPreviewReply {
  answered: boolean;
  label: string;
  text: string;
  sourceQuote?: string;
}

export default function MasterPromptScreen() {
  const { profile, saveProfileYaml, liveApi, refreshAdditions } = useStoreSelector(
    (s) => ({
      profile: s.profile,
      saveProfileYaml: s.saveProfileYaml,
      liveApi: s.liveApi,
      refreshAdditions: s.refreshAdditions,
    }),
    shallowEqual
  );
  const { colors } = useTheme();

  const [tab, setTab] = useState<Tab>('edit');
  const [draft, setDraft] = useState(profile.master_prompt);
  const touchedRef = useRef(false);
  const [brief, setBrief] = useState('');
  const [missingItems, setMissingItems] = useState<string[]>([]);
  const [error, setError] = useState<string>();
  const [saveNote, setSaveNote] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [generating, setGenerating] = useState(false);

  const [question, setQuestion] = useState('');
  const [previewing, setPreviewing] = useState(false);
  const [reply, setReply] = useState<QaPreviewReply | null>(null);

  const [additionsOpen, setAdditionsOpen] = useState(false);
  const [loadingAdditions, setLoadingAdditions] = useState(false);

  // Hydrate initial live prompt only before the user touches the editor, so clearing to "" is never overwritten.
  useEffect(() => {
    if (liveApi && !touchedRef.current && profile.master_prompt) {
      setDraft(profile.master_prompt);
    }
  }, [liveApi, profile.master_prompt]);

  useEffect(() => {
    if (!liveApi) return;
    setLoadingAdditions(true);
    void refreshAdditions().finally(() => setLoadingAdditions(false));
  }, [liveApi, refreshAdditions]);

  const handleDraftChange = useCallback((next: string) => {
    touchedRef.current = true;
    setDraft(next);
    setError(undefined);
    setSaveNote(undefined);
    setReply(null);
    setMissingItems([]);
  }, []);

  const additionsList = useMemo<PromptAddition[]>(() => {
    if (profile.prompt_additions && profile.prompt_additions.length > 0) return profile.prompt_additions;
    return profile.master_prompt_additions.map((line, index) => {
      const sep = line.indexOf(':');
      return {
        id: index + 1,
        question: sep > 0 ? line.slice(0, sep).trim() : line,
        answer: sep > 0 ? line.slice(sep + 1).trim() : '',
        scope: 'global',
        scope_label: 'All companies',
        answered_at: '',
      };
    });
  }, [profile.prompt_additions, profile.master_prompt_additions]);

  const why = (failure: unknown) => (failure instanceof Error ? failure.message : 'The server did not answer.');
  const dirty = draft !== profile.master_prompt;

  const rules = useMemo(
    () =>
      ANSWER_RULES_META.map((r) => {
        const value = profile.answer_rules[r.key];
        return `${r.key}: ${value === null ? 'ask' : value ? 'yes' : 'no'}`;
      }).join('\n'),
    [profile.answer_rules]
  );

  const save = async () => {
    if (saving) return;
    if (codePointLength(draft) > MAX) {
      setError(`Shorten the prompt to ${MAX.toLocaleString()} characters.`);
      return;
    }
    setError(undefined);
    setSaveNote(undefined);
    setSaving(true);
    try {
      const ok = await saveProfileYaml(profile.yaml, draft);
      if (ok === false) {
        setError('Could not save the master prompt. Check your connection and try again.');
      } else {
        touchedRef.current = false;
        setSaveNote('Saved.');
      }
    } catch (failure) {
      setError(why(failure));
    } finally {
      setSaving(false);
    }
  };

  const generate = async () => {
    if (generating || saving) return;
    setError(undefined);
    setSaveNote(undefined);
    if (liveApi) {
      setGenerating(true);
      try {
        const response = await liveApi.generatePrompt({
          brief: brief.trim() || undefined,
          existing_prompt: draft.trim() || undefined,
        });
        const r = (response ?? {}) as { master_prompt?: unknown; missing_items?: unknown };
        const next = typeof r.master_prompt === 'string' ? r.master_prompt.trim() : '';
        const missing = Array.isArray(r.missing_items)
          ? r.missing_items.map((x) => String(x).trim()).filter(Boolean)
          : [];
        if (next) {
          touchedRef.current = true;
          setDraft(next);
          setSaveNote('Draft ready. Review it, then tap Save prompt to keep it.');
        } else {
          setError('The server returned no draft.');
        }
        setMissingItems(missing);
        setReply(null);
      } catch (failure) {
        setError(`The draft could not be written: ${why(failure)}`);
      } finally {
        setGenerating(false);
      }
      return;
    }
    touchedRef.current = true;
    const lines = [
      `Candidate: ${profile.full_name}, ${profile.headline} in ${profile.location} (${profile.years_experience} years).`,
      `Strengths: ${Object.entries(profile.skill_years).map(([k, v]) => `${k} ${v}y`).join(', ')}.`,
      `Target roles: ${profile.target_roles.join(', ')}.`,
      `Notice period: ${profile.notice_period_days} days.`,
      `Work authorization: ${profile.work_authorization}.`,
      brief.trim() ? `Extra notes: ${brief.trim()}` : null,
      'Tone: concise, factual, metric-backed. Never claim unverified experience.',
      'Never auto-answer PAN, Aadhaar, passport, bank or legal questions.',
    ].filter((line): line is string => line !== null);
    setDraft(lines.join('\n'));
    setMissingItems(['Preferred shift hours', 'Willingness to travel (%)']);
    setSaveNote('Demo draft generated. Save to keep it.');
  };

  const preview = async () => {
    const q = question.trim();
    if (!q || previewing) return;
    setReply(null);
    if (liveApi) {
      setPreviewing(true);
      try {
        const response = await liveApi.previewAnswer({ question: q, master_prompt: draft });
        const r = ((response as { result?: Record<string, unknown> } | null)?.result ?? {}) as Record<string, unknown>;
        const answered = r.status === 'answered';
        const answer = Array.isArray(r.answer) ? r.answer.join(', ') : String(r.answer ?? '').trim();
        const quote = typeof r.source_quote === 'string' && r.source_quote.trim() ? r.source_quote.trim() : undefined;
        setReply(
          answered && answer
            ? { answered: true, label: 'Answer', text: answer, sourceQuote: quote }
            : {
                answered: false,
                label: 'It would ask you',
                text: String(r.missing_reason || 'Your master profile does not say.'),
                sourceQuote: quote,
              }
        );
      } catch (failure) {
        setReply({ answered: false, label: 'It would ask you', text: why(failure) });
      } finally {
        setPreviewing(false);
      }
      return;
    }
    const lower = q.toLowerCase();
    const skill = Object.entries(profile.skill_years).find(([k]) => lower.includes(k.toLowerCase()));
    if (/\b(pan|aadhaar|passport|bank)\b/.test(lower)) {
      setReply({
        answered: false,
        label: 'It would ask you',
        text: 'Identity and bank questions are never answered automatically.',
      });
    } else if (skill) {
      setReply({
        answered: true,
        label: 'Answer',
        text: `${skill[1]} years of ${skill[0]}.`,
        sourceQuote: `${skill[0]}: ${skill[1]}y`,
      });
    } else if (lower.includes('notice')) {
      setReply({
        answered: true,
        label: 'Answer',
        text: `${profile.notice_period_days} days.`,
        sourceQuote: `Notice period: ${profile.notice_period_days} days`,
      });
    } else if (lower.includes('authori')) {
      setReply({
        answered: true,
        label: 'Answer',
        text: profile.work_authorization,
        sourceQuote: `Work authorization: ${profile.work_authorization}`,
      });
    } else {
      setReply({
        answered: false,
        label: 'It would ask you',
        text: 'No grounded answer in this preview, so you would be asked.',
      });
    }
  };

  return (
    <Screen title="Master prompt" subtitle={`Profile version ${profile.version || '—'}`}>
      <Chips<Tab>
        options={[
          { value: 'edit', label: 'Edit' },
          { value: 'rules', label: 'Rules preview' },
          { value: 'preview', label: 'Q&A simulator' },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === 'edit' ? (
        <>
          <ThemedText variant="caption" tone="secondary">
            The agent answers forms and writes emails from this text. Put one fact on each line, such as “AWS: 3 years” or “Notice period: 30 days”.
          </ThemedText>

          <PromptEditor value={draft} onChangeText={handleDraftChange} error={error} />

          {saveNote ? <StatusChip tone="verified" label={saveNote} /> : null}
          {dirty ? <Notice tone="attention" text="Unsaved changes." /> : <StatusChip tone="verified" label="Saved" />}

          <ActionButton
            label={saving ? 'Saving…' : 'Save prompt'}
            icon={Save}
            loading={saving}
            onPress={() => void save()}
          />
          {dirty ? (
            <ActionButton
              label="Discard changes"
              variant="quiet"
              onPress={() => {
                touchedRef.current = false;
                setDraft(profile.master_prompt);
                setError(undefined);
                setSaveNote(undefined);
              }}
            />
          ) : null}

          {missingItems.length > 0 ? (
            <Card>
              <ThemedText strong tone="attention">
                Worth adding
              </ThemedText>
              {missingItems.map((item, idx) => (
                <ThemedText key={`${idx}-${item}`} variant="caption" tone="secondary">
                  {`• ${item}`}
                </ThemedText>
              ))}
            </Card>
          ) : null}

          <Card>
            <ThemedText strong>{draft.trim() ? 'Merge facts from my resume' : 'Draft it for me'}</ThemedText>
            <ThemedText variant="caption" tone="secondary">
              Nothing is kept until you tap Save prompt.
            </ThemedText>
            <Field
              label="Anything to include? (optional)"
              placeholder="e.g. 3 years AWS and Terraform, notice 30 days, open to hybrid"
              value={brief}
              onChangeText={setBrief}
              max={1000}
              multiline
            />
            <ActionButton
              label={
                generating
                  ? 'Writing your draft…'
                  : draft.trim()
                    ? 'Merge from resume'
                    : 'Generate from resume'
              }
              variant="secondary"
              icon={Sparkles}
              loading={generating}
              onPress={() => void generate()}
            />
          </Card>

          {/* Read-only Learned from your answers disclosure — never appends into draft */}
          <View
            style={[
              styles.disclosureCard,
              { backgroundColor: colors.surface, borderColor: colors.borderSubtle },
            ]}
          >
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ expanded: additionsOpen }}
              onPress={() => setAdditionsOpen((open) => !open)}
              style={styles.disclosureHead}
            >
              <View style={styles.flex}>
                <ThemedText strong>Learned from your answers</ThemedText>
                <ThemedText variant="caption" tone="secondary">
                  {loadingAdditions
                    ? 'Loading…'
                    : additionsList.length === 0
                      ? 'Answers that work for every company are used too. None yet.'
                      : `${additionsList.length} ${additionsList.length === 1 ? 'answer' : 'answers'} that work for every company are used too.`}
                </ThemedText>
              </View>
              {additionsOpen ? (
                <ChevronUp size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              ) : (
                <ChevronDown size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              )}
            </Pressable>
            {additionsOpen ? (
              <View style={[styles.disclosureBody, { borderTopColor: colors.borderSubtle }]}>
                {additionsList.length === 0 ? (
                  <ThemedText variant="caption" tone="secondary">
                    None yet — answer questions for all companies and they appear here.
                  </ThemedText>
                ) : (
                  <HairlineGroup>
                    {additionsList.slice(0, 15).map((item, idx) => (
                      <HairlineRow
                        key={`${item.id ?? idx}-${idx}`}
                        title={item.question || 'Saved answer'}
                        subtitle={item.answer || undefined}
                      />
                    ))}
                  </HairlineGroup>
                )}
                <ActionButton
                  label="See all saved answers"
                  variant="quiet"
                  onPress={() => router.push(asHref('/(tabs)/agent/questions'))}
                />
              </View>
            ) : null}
          </View>
        </>
      ) : null}

      {tab === 'rules' ? (
        <>
          <ThemedText variant="title">Standing rules</ThemedText>
          <MonoBlock text={rules} />
          <ThemedText variant="title">Prompt as sent</ThemedText>
          <MonoBlock text={draft || '(empty)'} />
        </>
      ) : null}

      {tab === 'preview' ? (
        <>
          <ThemedText variant="caption" tone="secondary">
            See what the agent would answer from the draft above before you save it.
          </ThemedText>
          <Field
            label="Test a question"
            placeholder="How many years of Terraform?"
            value={question}
            onChangeText={(next) => {
              setQuestion(next);
              setReply(null);
            }}
            max={1000}
            multiline
          />
          <ActionButton
            label={previewing ? 'Thinking…' : 'Show the answer'}
            icon={Play}
            loading={previewing}
            disabled={!question.trim()}
            onPress={() => void preview()}
          />
          {reply ? (
            <Card>
              <StatusChip tone={reply.answered ? 'verified' : 'attention'} label={reply.label} />
              <ThemedText selectable>{reply.text}</ThemedText>
              {reply.sourceQuote ? (
                <ThemedText variant="caption" tone="secondary">
                  {`Based on ${reply.sourceQuote}`}
                </ThemedText>
              ) : null}
            </Card>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  editorBlock: { gap: spacing.micro },
  editor: {
    height: 240,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  editorMeta: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
  },
  flex: { flex: 1, gap: 2 },
  disclosureCard: {
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  disclosureHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
    padding: spacing.s2,
    minHeight: layout.minTouchTarget,
  },
  disclosureBody: {
    borderTopWidth: StyleSheet.hairlineWidth,
    padding: spacing.s2,
    gap: spacing.s2,
  },
});
