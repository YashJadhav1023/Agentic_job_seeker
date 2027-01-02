import * as DocumentPicker from 'expo-document-picker';
import { ScanSearch, Upload } from 'lucide-react-native';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, QuotaRing, StatusChip, ThemedText } from '@/components';
import { mapAts } from '@/api/liveMappers';
import { useAppStore } from '@/state';
import { spacing } from '@/theme';
import type { AtsResult } from '@/types';
import { codePointLength, formatBytes } from '@/utils';

import { Chips, Field, Notice, Screen } from '../agent/_layout';

const MAX_KEYWORDS = 12_000;
const MAX_BYTES = 5 * 1024 * 1024;
type Source = 'saved' | 'upload';

export default function AtsScreen() {
  const { atsResult, resumeMeta, liveApi } = useAppStore();
  const [upload, setUpload] = useState<{ uri: string; name: string; type: string; size?: number }>();
  const [source, setSource] = useState<Source>('saved');
  const [file, setFile] = useState<string | null>(null);
  const [keywords, setKeywords] = useState('');
  const [error, setError] = useState<string>();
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
    try {
      const reply = await liveApi.atsCheck(keywords, source === 'upload' ? upload : undefined);
      setResult(mapAts(reply, source === 'upload' ? upload!.name : resumeMeta.filename));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The server did not answer.');
    }
  };

  const check = () => {
    if (liveApi) return void checkLive();
    if (codePointLength(keywords) > MAX_KEYWORDS) return setError(`Keep keywords under ${MAX_KEYWORDS} characters.`);
    if (source === 'upload' && !file) return setError('Choose a PDF first.');
    setError(undefined);
    const words = Array.from(new Set(keywords.split(/[,\n]/).map((w) => w.trim()).filter(Boolean)));
    const known = resumeMeta.extracted_skills.map((s) => s.toLowerCase());
    // The mock can only compare against the saved resume's skill list.
    const matched = words.length ? words.filter((w) => known.includes(w.toLowerCase())) : atsResult.matched_keywords;
    const missing = words.length ? words.filter((w) => !known.includes(w.toLowerCase())) : atsResult.missing_keywords;
    setResult({
      ...atsResult,
      source,
      filename: source === 'upload' && file ? file : resumeMeta.filename,
      score: words.length ? Math.round((matched.length / words.length) * 100) : atsResult.score,
      matched_keywords: matched,
      missing_keywords: missing,
      checked_at: new Date().toISOString(),
    });
  };

  return (
    <Screen title="ATS checker" subtitle="How a screening system reads the PDF" skeleton="card">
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
        label="Keywords, comma or line separated"
        placeholder="Kubernetes, Terraform, Crossplane"
        value={keywords}
        onChangeText={setKeywords}
        max={MAX_KEYWORDS}
        error={error}
        multiline
      />
      <ActionButton label="Check resume" icon={ScanSearch} onPress={check} />
      {!liveApi && source === 'upload' ? <Notice text="Mock scores for a temporary PDF reuse the saved resume skills." /> : null}

      {result.checked_at ? <QuotaRing value={result.score} limit={100} label={`ATS score for ${result.filename}`} /> : null}

      <ThemedText variant="title" tnum>{`Matched  ${result.matched_keywords.length}`}</ThemedText>
      <View style={styles.chips}>
        {result.matched_keywords.map((word) => (
          <StatusChip key={word} tone="verified" label={word} />
        ))}
      </View>
      <ThemedText variant="title" tnum>{`Missing  ${result.missing_keywords.length}`}</ThemedText>
      <View style={styles.chips}>
        {result.missing_keywords.map((word) => (
          <StatusChip key={word} tone="attention" label={word} />
        ))}
      </View>

      <HairlineGroup title="Format checks">
        {result.format_checks.map((item) => (
          <HairlineRow key={item.label} title={item.label} subtitle={item.note} value={item.passed ? 'Passed' : 'Failed'} />
        ))}
      </HairlineGroup>
    </Screen>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
});
