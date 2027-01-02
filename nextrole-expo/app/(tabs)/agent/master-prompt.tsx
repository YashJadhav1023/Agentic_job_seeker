import { Play, Plus, Save, Sparkles } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { ANSWER_RULES_META } from '@/mocks';
import { useAppStore } from '@/state';
import { codePointLength } from '@/utils';

import { Card, Chips, Field, MonoBlock, Notice, Screen } from './_layout';

const MAX = 24_000;
type Tab = 'edit' | 'rules' | 'preview';

export default function MasterPromptScreen() {
  const { profile, saveProfileYaml, liveApi } = useAppStore();
  const [tab, setTab] = useState<Tab>('edit');
  const [draft, setDraft] = useState(profile.master_prompt);
  const [error, setError] = useState<string>();
  const [question, setQuestion] = useState('');
  const [reply, setReply] = useState<{ source: string; text: string } | null>(null);

  // Live: the saved prompt arrives after the screen opens; typed text is kept.
  useEffect(() => {
    if (liveApi && profile.master_prompt) setDraft((value) => value || profile.master_prompt);
  }, [liveApi, profile.master_prompt]);

  const why = (failure: unknown) => (failure instanceof Error ? failure.message : 'The server did not answer.');

  const dirty = draft !== profile.master_prompt;
  const rules = ANSWER_RULES_META.map((r) => {
    const value = profile.answer_rules[r.key];
    return `${r.key}: ${value === null ? 'ask' : value ? 'yes' : 'no'}`;
  }).join('\n');

  const save = () => {
    if (codePointLength(draft) > MAX) return setError(`Shorten the prompt to ${MAX} characters.`);
    setError(undefined);
    saveProfileYaml(profile.yaml, draft);
  };

  const generate = () => {
    if (liveApi) {
      setError(undefined);
      liveApi
        .generatePrompt({ existing_prompt: draft })
        .then((reply) => {
          const next = (reply as { master_prompt?: unknown } | null)?.master_prompt;
          if (typeof next === 'string' && next) setDraft(next);
          else setError('The server returned no draft.');
        })
        .catch((failure) => setError(why(failure)));
      return;
    }
    setDraft(
      [
        `Candidate: ${profile.full_name}, ${profile.headline} in ${profile.location} (${profile.years_experience} years).`,
        `Strengths: ${Object.entries(profile.skill_years).map(([k, v]) => `${k} ${v}y`).join(', ')}.`,
        `Target roles: ${profile.target_roles.join(', ')}.`,
        `Notice period: ${profile.notice_period_days} days.`,
        `Work authorization: ${profile.work_authorization}.`,
        'Tone: concise, factual, metric-backed. Never claim unverified experience.',
        'Never auto-answer PAN, Aadhaar, passport, bank or legal questions.',
      ].join('\n')
    );
  };

  const preview = () => {
    const q = question.toLowerCase();
    if (!q.trim()) return;
    if (liveApi) {
      setReply(null);
      liveApi
        .previewAnswer({ question: question.trim(), master_prompt: draft })
        .then((response) => {
          const r = ((response as { result?: Record<string, unknown> } | null)?.result ?? {}) as Record<string, unknown>;
          const answer = Array.isArray(r.answer) ? r.answer.join(', ') : String(r.answer ?? '');
          setReply(
            answer
              ? { source: String(r.source || 'Server'), text: answer }
              : { source: 'Held for you', text: String(r.missing_reason || 'The server would ask you.') }
          );
        })
        .catch((failure) => setReply({ source: 'Not answered', text: why(failure) }));
      return;
    }
    const skill = Object.entries(profile.skill_years).find(([k]) => q.includes(k.toLowerCase()));
    if (/\b(pan|aadhaar|passport|bank)\b/.test(q)) {
      setReply({ source: 'Held for you', text: 'Identity and bank questions are never answered automatically.' });
    } else if (skill) {
      setReply({ source: 'Profile', text: `${skill[1]} years of ${skill[0]}.` });
    } else if (q.includes('notice')) {
      setReply({ source: 'Profile', text: `${profile.notice_period_days} days.` });
    } else if (q.includes('authori')) {
      setReply({ source: 'Profile', text: profile.work_authorization });
    } else {
      setReply({ source: 'Held for you', text: 'No grounded answer in this mock preview, so you would be asked.' });
    }
  };

  return (
    <Screen title="Master prompt" subtitle={`Profile version ${profile.version}`}>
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
          <Field label="Master profile prompt" value={draft} onChangeText={setDraft} max={MAX} error={error} multiline />
          {dirty ? <Notice tone="attention" text="Unsaved changes." /> : <StatusChip tone="verified" label="Saved" />}
          <ActionButton label="Save prompt" icon={Save} onPress={save} />
          <ActionButton label="Generate from profile" variant="secondary" icon={Sparkles} onPress={generate} />
          {dirty ? <ActionButton label="Discard changes" variant="quiet" onPress={() => setDraft(profile.master_prompt)} /> : null}
          <HairlineGroup title="Additions" footer="Tap an addition to append it to the draft.">
            {profile.master_prompt_additions.map((line) => (
              <HairlineRow
                key={line}
                title={line}
                icon={Plus}
                disabled={draft.includes(line)}
                selected={draft.includes(line)}
                onPress={() => setDraft((d) => `${d}\n${line}`)}
              />
            ))}
          </HairlineGroup>
        </>
      ) : null}

      {tab === 'rules' ? (
        <>
          <ThemedText variant="title">Standing rules</ThemedText>
          <MonoBlock text={rules} />
          <ThemedText variant="title">Prompt as sent</ThemedText>
          <MonoBlock text={draft} />
        </>
      ) : null}

      {tab === 'preview' ? (
        <>
          <Field label="Form question" placeholder="How many years of Terraform?" value={question} onChangeText={setQuestion} max={1000} multiline />
          <ActionButton label="Preview answer" icon={Play} onPress={preview} />
          {reply ? (
            <Card>
              <StatusChip tone={reply.source.toLowerCase() === 'profile' ? 'verified' : 'attention'} label={reply.source} />
              <ThemedText selectable>{reply.text}</ThemedText>
            </Card>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}
