import { useNavigation } from 'expo-router';
import { FileCode, RotateCcw, Save, ShieldAlert } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { Alert, StyleSheet, TextInput, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { utf8Length } from '@/storage';
import {
  BORDER_CURVE,
  fallbackWeightFamilies,
  radius,
  spacing,
  textVariants,
  useTheme,
  variantWeightFamilies,
} from '@/theme';
import { afterSave, formatBytes } from '@/utils';

import { Card, Notice, Screen, verified } from '../agent/_layout';

const MAX_BYTES = 64 * 1024;

/** Safety settings that unlock live sending or lift a cap (DESIGN.md Sec 6.1 row 11). */
function escalations(before: string, after: string): string[] {
  const added = (pattern: RegExp) => pattern.test(after) && !pattern.test(before);
  const removed = (pattern: RegExp) => pattern.test(before) && !pattern.test(after);
  return [
    added(/dry_run_default["']?\s*:\s*false/i) ? 'Practice mode turns off by default' : null,
    added(/confirmed_by_user["']?\s*:\s*true/i) ? 'Live actions are marked as confirmed' : null,
    removed(/daily_applications["']?\s*:\s*\d/) ? 'Daily application cap is removed' : null,
    removed(/daily_emails["']?\s*:\s*\d/) ? 'Daily email cap is removed' : null,
  ].filter((line): line is string => line !== null);
}

export default function ProfileEditorScreen() {
  const { profile, saveProfileYaml, openReceipt, liveApi } = useStoreSelector(
    (s) => ({
      profile: s.profile,
      saveProfileYaml: s.saveProfileYaml,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
    }),
    shallowEqual
  );
  const navigation = useNavigation();
  const { colors, fontsLoaded } = useTheme();
  const [draft, setDraft] = useState(profile.yaml);
  const [base, setBase] = useState(profile.version);
  const [error, setError] = useState<string>();
  const [saved, setSaved] = useState(false);

  const size = utf8Length(draft);
  const conflict = base !== profile.version;
  const dirty = draft !== profile.yaml;

  const reload = () => {
    setDraft(profile.yaml);
    setBase(profile.version);
    setError(undefined);
    setSaved(false);
  };

  // In Live mode the profile may arrive after the editor opens.
  useEffect(() => {
    if (liveApi && !base && profile.version) {
      setDraft(profile.yaml);
      setBase(profile.version);
      setError(undefined);
      setSaved(false);
    }
  }, [liveApi, base, profile.version, profile.yaml]);

  // The store stamps a new version on save; adopt it so our own save is not treated as a conflict.
  useEffect(() => {
    if (saved && conflict && draft === profile.yaml) {
      setBase(profile.version);
    }
  }, [saved, conflict, draft, profile.yaml, profile.version]);

  // Guard leaving the screen with unsaved edits.
  useEffect(() => {
    if (!dirty || saved) return;
    const unsubscribe = navigation.addListener('beforeRemove', (event) => {
      event.preventDefault();
      Alert.alert(
        'Discard unsaved edits?',
        'Your changes to the profile document have not been saved yet.',
        [
          { text: 'Keep editing', style: 'cancel' },
          {
            text: 'Discard',
            style: 'destructive',
            onPress: () => navigation.dispatch(event.data.action),
          },
        ]
      );
    });
    return unsubscribe;
  }, [navigation, dirty, saved]);

  const commit = () => {
    afterSave(saveProfileYaml(draft), (ok) => {
      if (ok) setSaved(true);
      else setError('The server did not save this profile.');
    });
  };

  const save = () => {
    setSaved(false);
    if (!draft.trim()) return setError('The profile cannot be empty.');
    if (size > MAX_BYTES) return setError('Keep the profile under 64 KB.');
    if (draft.trim().startsWith('{')) {
      try {
        JSON.parse(draft);
      } catch {
        return setError('This JSON does not parse. Fix it before saving.');
      }
    }
    setError(undefined);
    const risks = escalations(profile.yaml, draft);
    if (risks.length === 0) return commit();
    openReceipt({
      id: 'profile-safety',
      title: 'Save safety changes',
      subtitle: 'These edits let the app act with fewer limits.',
      slideLabel: 'Slide to save profile',
      fallbackButtonLabel: 'Confirm: save profile',
      verifiedTitle: 'Profile saved',
      tone: 'attention',
      payload: { yaml: draft, version: base },
      onSettled: (outcome) => setSaved(outcome.status === 'verified'),
      details: risks.map((value, i) => ({ label: `Change ${i + 1}`, value, tone: 'attention' as const })),
      onConfirm: async () => {
        commit();
        return verified('Profile saved', 'The new safety settings are active.');
      },
    });
  };

  const monoFamily = fontsLoaded ? variantWeightFamilies.mono.regular : fallbackWeightFamilies.mono.fontFamily;
  const pendingRisks = dirty ? escalations(profile.yaml, draft) : [];

  return (
    <Screen title="Profile editor" subtitle="YAML or JSON">
      <HairlineGroup title="Version lock">
        <HairlineRow title="Editing version" value={base || 'Loading…'} icon={FileCode} mono />
        <HairlineRow title="Document size" value={`${formatBytes(size)} of 64 KB`} tnum />
        <HairlineRow
          title="Status"
          trailing={
            saved ? (
              <StatusChip tone="verified" label={liveApi ? 'Saved to server' : 'Saved'} />
            ) : conflict ? (
              <StatusChip tone="danger" label="Changed (409)" />
            ) : dirty ? (
              <StatusChip tone="attention" label="Unsaved edits" />
            ) : (
              <StatusChip tone="neutral" label="Up to date" />
            )
          }
        />
      </HairlineGroup>

      {conflict && !saved ? (
        <Card>
          <Notice tone="danger" text="The profile changed since you opened it (409). Reload before saving." />
          <ActionButton label="Reload latest" variant="secondary" icon={RotateCcw} onPress={reload} />
        </Card>
      ) : null}

      {pendingRisks.length > 0 ? (
        <Card>
          <View style={styles.riskHeader}>
            <ShieldAlert size={18} strokeWidth={1.75} color={colors.attentionInk} />
            <ThemedText strong tone="attention">
              Safety changes detected
            </ThemedText>
          </View>
          <ThemedText variant="caption" tone="secondary">
            {pendingRisks.join(' · ')}
          </ThemedText>
        </Card>
      ) : null}

      <Notice text={'Values shown as "***" are masked. Leave them unchanged to keep the stored value.'} />

      <View style={styles.editorBlock}>
        <ThemedText variant="caption" tone="secondary">
          Profile document
        </ThemedText>
        <TextInput
          value={draft}
          onChangeText={(text) => {
            setDraft(text);
            setSaved(false);
            if (error) setError(undefined);
          }}
          multiline
          scrollEnabled
          autoCorrect={false}
          spellCheck={false}
          autoCapitalize="none"
          autoComplete="off"
          textAlignVertical="top"
          placeholder="Paste YAML or JSON profile..."
          placeholderTextColor={colors.inkTertiary}
          accessibilityLabel="Profile document"
          style={[
            textVariants.caption,
            styles.editor,
            {
              fontFamily: monoFamily,
              color: colors.inkPrimary,
              backgroundColor: colors.canvasSunken,
              borderColor: error ? colors.danger : colors.borderStrong,
            },
          ]}
        />
        <ThemedText variant="caption" tnum tone={size > MAX_BYTES ? 'danger' : 'tertiary'} style={styles.counter}>
          {`${formatBytes(size)} of 64 KB`}
        </ThemedText>
        {error ? (
          <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
            {error}
          </ThemedText>
        ) : null}
      </View>

      <View style={styles.actions}>
        <ActionButton label="Save profile" icon={Save} disabled={conflict && !saved} onPress={save} />
        <ActionButton label="Discard edits" variant="quiet" disabled={!dirty && !error} onPress={reload} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  editorBlock: { gap: spacing.micro },
  editor: {
    height: 360,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  counter: { textAlign: 'right' },
  riskHeader: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  actions: { gap: spacing.s1 },
});
