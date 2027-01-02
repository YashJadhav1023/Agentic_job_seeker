import React from 'react';

import { ThemedText } from '@/components';
import { ANSWER_RULES_META } from '@/mocks';
import { shallowEqual, useStoreSelector } from '@/state';
import type { AnswerRuleValue } from '@/types';

import { Card, Chips, Screen, ToggleRow } from '../agent/_layout';

type Choice = 'yes' | 'no' | 'ask';

export default function RulesScreen() {
  const { answerRules, toggleRule } = useStoreSelector(
    (s) => ({
      answerRules: s.profile.answer_rules,
      toggleRule: s.toggleRule,
    }),
    shallowEqual
  );

  return (
    <Screen title="Standing answer rules" subtitle="Changes save at once and can be undone">
      {ANSWER_RULES_META.map((rule) => {
        const value = answerRules[rule.key];
        // The salary format rule is a plain on/off switch; the others can also stay on "Ask".
        if (!rule.inGuidedQuestions) {
          return (
            <Card key={rule.key}>
              <ToggleRow title={rule.label} subtitle={rule.description} value={value === true} onValueChange={(on) => toggleRule(rule.key, on)} />
            </Card>
          );
        }
        const choice: Choice = value === null ? 'ask' : value ? 'yes' : 'no';
        return (
          <Card key={rule.key}>
            <ThemedText strong>{rule.label}</ThemedText>
            <ThemedText variant="caption" tone="secondary">
              {rule.description}
            </ThemedText>
            <Chips<Choice>
              options={[
                { value: 'yes', label: 'Yes' },
                { value: 'no', label: 'No' },
                { value: 'ask', label: 'Ask me' },
              ]}
              value={choice}
              onChange={(next) => {
                if (next === choice) return;
                const nextValue: AnswerRuleValue = next === 'ask' ? null : next === 'yes';
                toggleRule(rule.key, nextValue);
              }}
            />
          </Card>
        );
      })}
    </Screen>
  );
}
