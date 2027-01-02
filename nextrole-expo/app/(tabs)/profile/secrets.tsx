import { Save } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow, RecessedBottomSheet, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import type { SecretStatus } from '@/types';

import { countdown, Field, Notice, Screen, useNow, verified } from '../agent/_layout';

const GROUPS: SecretStatus['group'][] = ['Mail & Alerts', 'AI Models', 'Search & Discovery'];

export default function SecretsScreen() {
  const { secrets, markSecretConfigured, openReceipt } = useStoreSelector(
    (s) => ({
      secrets: s.secrets,
      markSecretConfigured: s.markSecretConfigured,
      openReceipt: s.openReceipt,
    }),
    shallowEqual
  );
  const now = useNow();
  const [target, setTarget] = useState<SecretStatus | null>(null);
  const [value, setValue] = useState('');
  const [error, setError] = useState<string>();

  const close = () => {
    setTarget(null);
    setValue('');
    setError(undefined);
  };

  const save = () => {
    if (!target) return;
    if (!value.trim()) return setError('Paste the new value.');
    const { name, label, configured } = target;
    close(); // drops the typed value immediately
    if (!configured) return void markSecretConfigured(name, value.trim());
    const secret = value.trim();
    openReceipt({
      id: `secret-${name}`,
      title: `Replace ${label}`,
      subtitle: 'The stored value is overwritten and cannot be recovered.',
      slideLabel: 'Slide to replace secret',
      fallbackButtonLabel: 'Confirm: replace secret',
      verifiedTitle: 'Secret replaced',
      tone: 'danger',
      details: [{ label: 'Secret name', value: name }],
      payload: { value: secret },
      onConfirm: async () => {
        markSecretConfigured(name);
        return verified('Secret replaced', `${label} was updated.`);
      },
    });
  };

  return (
    <Screen title="Secrets" subtitle="Write only. Values are never shown" emptyTitle="No secrets listed">
      {GROUPS.map((group) => (
        <HairlineGroup key={group} title={group}>
          {secrets
            .filter((s) => s.group === group)
            .map((secret) => {
              const cooling = secret.cooldown_until && new Date(secret.cooldown_until).getTime() > now;
              return (
                <HairlineRow
                  key={secret.name}
                  title={secret.label}
                  subtitle={cooling ? `${secret.name}\n${secret.cooldown_reason ?? 'Cooling down'}` : secret.name}
                  onPress={() => setTarget(secret)}
                  trailing={
                    cooling ? (
                      <StatusChip tone="attention" tnum label={countdown(secret.cooldown_until as string, now)} />
                    ) : (
                      <StatusChip tone={secret.configured ? 'verified' : 'neutral'} label={secret.configured ? 'Set' : 'Not set'} />
                    )
                  }
                />
              );
            })}
        </HairlineGroup>
      ))}

      <RecessedBottomSheet visible={target !== null} onClose={close}>
        {target ? (
          <>
            <ThemedText variant="title">{target.label}</ThemedText>
            <Notice text={target.configured ? 'A value is stored. Saving replaces it.' : 'No value is stored yet.'} />
            <Field
              label="New value"
              value={value}
              onChangeText={setValue}
              error={error}
              secureTextEntry
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="off"
              textContentType="none"
            />
            <ActionButton label={target.configured ? 'Review replacement' : 'Save secret'} icon={Save} onPress={save} />
          </>
        ) : null}
      </RecessedBottomSheet>
    </Screen>
  );
}
