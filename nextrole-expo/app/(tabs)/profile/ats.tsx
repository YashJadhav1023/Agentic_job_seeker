import * as DocumentPicker from 'expo-document-picker';
import { ScanSearch, Upload } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { mapAts } from '@/api/liveMappers';
import { ActionButton, HairlineGroup, HairlineRow, QuotaRing, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { radius, spacing, useTheme } from '@/theme';
import type { AtsResult } from '@/types';
import { codePointLength, formatBytes } from '@/utils';

import { Card, Chips, Field, Notice, Screen } from '../agent/_layout';

const MAX_KEYWORDS = 12_000;
const MAX_BYTES = 5 * 1024 * 1024;
const NOT_EMPLOYER_NOTE = "This is not an employer's ATS score or hiring decision.";
type Source = 'saved' | 'upload';

function formatKey(key: string): string {
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export default function AtsScreen() {
  const { atsResult, resumeMeta, liveApi } = useStoreSelector(
    (s) => ({
      atsResult: s.atsResult,
      resumeMeta: s.resumeMeta,
      liveApi: s.liveApi,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const [upload, setUpload] = useState<{ uri: string; name: string; type: string; size?: number }>();
  const [source, setSource] = useState<Source>('saved');
  const [file, setFile] = useState<string | null>(null);
  const [keywords, setKeywords] = useState('');
  const [error, setError] = useState<string>();
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<AtsResult>(atsResult);

  const pick = async () => {
    try {
      const picked = await DocumentPicker.getDocumentAsync({ type: 'application/pdf', copyToCacheDirectory: liveApi !== null });
      if (picked.canceled) return;
      const asset = picked.assets[0];
      if (asset.size === undefined || asset.size > MAX_BYTES) {
        return setError(asset.size ? `This file is ${formatBytes(asset.size)}. The limit is 5 MB.` : 'Could not read the file size.');
      }
      setError(undefined);
      setFile(asset.name);
      setUpload({ uri: asset.uri, name: asset.name, type: 'application/pdf', size: asset.size });
    } catch {
      setError('Could not open the file picker.');
    }
  };

  const checkLive = async () => {
    if (!liveApi) return;
    if (source === 'upload' && !upload) return setError('Choose a PDF first.');
    setError(undefined);
    setChecking(true);
    try {
      const reply = await liveApi.atsCheck(keywords.trim(), source === 'upload' ? upload : undefined);
      setResult(mapAts(reply, source === 'upload' ? upload!.name : resumeMeta.filename));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The server did not answer.');
    } finally {
      setChecking(false);
    }
  };

  const check = () => {
    if (codePointLength(keywords) > MAX_KEYWORDS) return setError(`Keep keywords under ${MAX_KEYWORDS} characters.`);
    if (liveApi) return void checkLive();
    if (source === 'upload' && !file) return setError('Choose a PDF first.');
    setError(undefined);
    const words = Array.from(new Set(keywords.split(/[,\n]/).map((w) => w.trim()).filter(Boolean)));
    const known = resumeMeta.extracted_skills.map((s) => s.toLowerCase());
    const matched = words.length ? words.filter((w) => known.includes(w.toLowerCase())) : atsResult.matched_keywords;
    const missing = words.length ? words.filter((w) => !known.includes(w.toLowerCase())) : atsResult.missing_keywords;
    const coverage = words.length ? Math.round((matched.length / words.length) * 100) : null;
    setResult({
      ...atsResult,
      source,
      filename: source === 'upload' && file ? file : resumeMeta.filename,
      score: coverage ?? atsResult.score,
      keyword_coverage_pct: coverage,
      matched_keywords: matched,
      missing_keywords: missing,
      pages: resumeMeta.pages || undefined,
      checked_at: new Date().toISOString(),
    });
  };

  const docStats = [
    result.pages !== undefined ? `${result.pages} ${result.pages === 1 ? 'page' : 'pages'}` : null,
    result.words !== undefined ? `${result.words.toLocaleString()} words` : null,
    result.chars !== undefined ? `${result.chars.toLocaleString()} characters` : null,
  ].filter(Boolean);

  const breakdownItems = result.breakdown ?? [];
  const fixes = result.fixes ?? [];
  const roles = result.roles ?? [];
  const rolesRefined = result.roles_source === 'ollama' || result.roles_source === 'ollama+rules';

  return (
    <Screen title="ATS checker" subtitle="How screening software reads your resume" skeleton="card">
      <Chips<Source>
        label="Resume"
        options={[
          { value: 'saved', label: 'Saved resume' },
          { value: 'upload', label: 'Temporary PDF' },
        ]}
        value={source}
        onChange={setSource}
      />
      {source === 'upload' ? (
        <ActionButton label={file ?? 'Choose PDF (5 MB max)'} variant="secondary" icon={Upload} onPress={() => void pick()} />
      ) : null}
      <Field
        label="Job keywords (optional, comma or line separated)"
        placeholder="Kubernetes, Terraform, Crossplane"
        value={keywords}
        onChangeText={setKeywords}
        max={MAX_KEYWORDS}
        error={error}
        multiline
      />
      <ActionButton
        label={checking ? 'Checking resume…' : 'Check my resume score'}
        icon={ScanSearch}
        loading={checking}
        onPress={check}
      />
      {!liveApi && source === 'upload' ? <Notice text="Demo scores for a temporary PDF reuse the saved resume skills." /> : null}

      {result.checked_at ? (
        <Card>
          <QuotaRing value={result.score} limit={100} label={`ATS score for ${result.filename}`} />
          <ThemedText variant="caption" tone="secondary">
            {NOT_EMPLOYER_NOTE}
          </ThemedText>
          {typeof result.keyword_coverage_pct === 'number' ? (
            <ThemedText strong tnum>{`${Math.round(result.keyword_coverage_pct)}% keyword match`}</ThemedText>
          ) : null}
          {docStats.length > 0 ? (
            <ThemedText variant="caption" tone="tertiary" tnum>
              {docStats.join(' · ')}
            </ThemedText>
          ) : null}
        </Card>
      ) : (
        <ThemedText variant="caption" tone="secondary">
          {NOT_EMPLOYER_NOTE}
        </ThemedText>
      )}

      {breakdownItems.length > 0 ? (
        <Card>
          <ThemedText variant="title" accessibilityRole="header">
            Score breakdown
          </ThemedText>
          {breakdownItems.map((item, idx) => {
            const maxPts = item.max > 0 ? item.max : 1;
            const pct = Math.max(0, Math.min(100, (item.points / maxPts) * 100));
            return (
              <View key={item.key || `${item.part}-${idx}`} style={styles.breakdownRow}>
                <View style={styles.breakdownLabel}>
                  <ThemedText style={styles.flex}>{item.part || formatKey(item.key)}</ThemedText>
                  <ThemedText strong tnum>
                    {item.max > 0 ? `${Math.round(item.points)} / ${Math.round(item.max)}` : String(Math.round(item.points))}
                  </ThemedText>
                </View>
                <View style={[styles.barTrack, { backgroundColor: colors.canvasSunken }]}>
                  <View style={[styles.barFill, { width: `${pct}%`, backgroundColor: colors.accent }]} />
                </View>
                {item.reason ? (
                  <ThemedText variant="caption" tone="secondary">
                    {item.reason}
                  </ThemedText>
                ) : null}
              </View>
            );
          })}
        </Card>
      ) : null}

      {fixes.length > 0 ? (
        <HairlineGroup title="Top fixes">
          {fixes.map((fix, idx) => (
            <HairlineRow key={`${idx}-${fix.slice(0, 16)}`} title={`${idx + 1}. ${fix}`} />
          ))}
        </HairlineGroup>
      ) : null}

      {roles.length > 0 ? (
        <View style={styles.section}>
          <ThemedText variant="title" accessibilityRole="header">
            Suggested roles
          </ThemedText>
          <View style={styles.chips}>
            {roles.map((role) => (
              <StatusChip key={role} tone="neutral" label={role} />
            ))}
          </View>
          {rolesRefined ? (
            <ThemedText variant="caption" tone="tertiary">
              Refined using your configured model
            </ThemedText>
          ) : null}
        </View>
      ) : null}

      <View style={styles.section}>
        <ThemedText variant="title" tnum>{`Found in resume · ${result.matched_keywords.length}`}</ThemedText>
        <View style={styles.chips}>
          {result.matched_keywords.map((word) => (
            <StatusChip key={word} tone="verified" label={word} />
          ))}
        </View>
      </View>

      <View style={styles.section}>
        <ThemedText variant="title" tnum>{`Missing keywords · ${result.missing_keywords.length}`}</ThemedText>
        <View style={styles.chips}>
          {result.missing_keywords.map((word) => (
            <StatusChip key={word} tone="attention" label={word} />
          ))}
        </View>
      </View>

      <HairlineGroup title="Format checks">
        {result.format_checks.map((item) => (
          <HairlineRow key={item.label} title={item.label} subtitle={item.note} value={item.passed ? 'Passed' : 'Check'} />
        ))}
      </HairlineGroup>

      {result.note ? <ThemedText variant="caption" tone="secondary">{result.note}</ThemedText> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  breakdownRow: { gap: spacing.micro },
  breakdownLabel: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  flex: { flex: 1 },
  barTrack: { height: 6, borderRadius: radius.full, overflow: 'hidden' },
  barFill: { height: '100%', borderRadius: radius.full },
});
