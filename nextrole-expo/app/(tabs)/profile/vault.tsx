import * as DocumentPicker from 'expo-document-picker';
import { Lock, RefreshCw, Trash2, Upload } from 'lucide-react-native';
import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { layout, spacing, useTheme } from '@/theme';
import type { DocTier, DocumentItem } from '@/types';
import { formatBytes, formatRelativeTime } from '@/utils';

import { Card, Notice, Screen, verified } from '../agent/_layout';

const TIERS: Array<{ tier: Exclude<DocTier, 'blocked'>; title: string; note: string }> = [
  {
    tier: 'auto',
    title: 'Attached when a form asks',
    note: 'Safe to share. The agent attaches these automatically when a job form asks for one.',
  },
  {
    tier: 'ask',
    title: 'Asks you first',
    note: 'Salary and HR records. The agent always asks you in the app before attaching any of these.',
  },
];

type Picked = { filename: string; bytes: number };

export default function VaultScreen() {
  const { documents, deleteDocument, openReceipt, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      documents: s.documents,
      deleteDocument: s.deleteDocument,
      openReceipt: s.openReceipt,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  // Files chosen this session. Mock mode keeps them on this screen only.
  const [added, setAdded] = useState<Record<string, Picked>>({});
  const [error, setError] = useState<string>();
  const [refreshing, setRefreshing] = useState(false);

  const storable = useMemo(() => documents.filter((d) => d.tier !== 'blocked'), [documents]);
  const isStored = (doc: DocumentItem) => Boolean(added[doc.doc_type]?.filename ?? (doc.uploaded ? doc.filename : undefined));
  const missingCount = storable.filter((d) => !isStored(d)).length;

  const refresh = async () => {
    setRefreshing(true);
    setError(undefined);
    try {
      await syncNow();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not refresh documents.');
    } finally {
      setRefreshing(false);
    }
  };

  const upload = async (doc: DocumentItem) => {
    if (doc.tier === 'blocked') return;
    setError(undefined);
    try {
      const result = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: liveApi !== null });
      if (result.canceled) return;
      const file = result.assets[0];
      if (!doc.allowed_extensions.some((ext) => file.name.toLowerCase().endsWith(ext))) {
        return setError(`${doc.label} accepts ${doc.allowed_extensions.join(', ')}.`);
      }
      if (liveApi) {
        try {
          await liveApi.uploadDocument(doc.doc_type, {
            uri: file.uri,
            name: file.name,
            type: file.mimeType ?? 'application/octet-stream',
            size: file.size,
          });
          await syncNow();
        } catch (failure) {
          setError(failure instanceof Error ? failure.message : 'The server did not answer.');
        }
        return;
      }
      setAdded((prev) => ({ ...prev, [doc.doc_type]: { filename: file.name, bytes: file.size ?? 0 } }));
    } catch {
      setError('Could not open the file picker.');
    }
  };

  const remove = (doc: DocumentItem, filename: string) =>
    openReceipt({
      id: `delete-doc-${doc.doc_type}`,
      title: `Delete ${doc.label}`,
      subtitle: 'The stored file is removed permanently.',
      slideLabel: 'Slide to delete file',
      fallbackButtonLabel: 'Confirm: delete file',
      verifiedTitle: 'File deleted',
      tone: 'danger',
      details: [
        { label: 'Type', value: doc.doc_type },
        { label: 'File', value: filename },
      ],
      onConfirm: async () => {
        deleteDocument(doc.doc_type);
        setAdded((prev) => {
          const next = { ...prev };
          delete next[doc.doc_type];
          return next;
        });
        return verified('File deleted', `${filename} is gone from the vault.`);
      },
    });

  return (
    <Screen
      title="Document vault"
      subtitle="Files the agent may attach"
      emptyTitle="The vault is empty"
      trailing={
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Refresh documents"
          hitSlop={spacing.s2}
          disabled={refreshing}
          onPress={() => void refresh()}
        >
          <RefreshCw size={layout.iconMd} strokeWidth={1.75} color={refreshing ? colors.inkTertiary : colors.inkPrimary} />
        </Pressable>
      }
    >
      {storable.length > 0 ? (
        <Card>
          <ThemedText variant="title" tnum>
            {missingCount === 0
              ? `All ${storable.length} documents saved`
              : `${missingCount} of ${storable.length} missing`}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary">
            {missingCount === 0
              ? 'Every document is ready to use.'
              : 'Upload each one once. Missing files are listed first.'}
          </ThemedText>
        </Card>
      ) : null}

      {error ? <Notice tone="danger" text={error} /> : null}

      {TIERS.map(({ tier, title, note }) => {
        const items = documents
          .filter((d) => d.tier === tier)
          .sort((a, b) => Number(isStored(a)) - Number(isStored(b)));
        if (items.length === 0) return null;
        return (
          <View key={tier} style={styles.section}>
            <View style={styles.sectionHead}>
              <ThemedText variant="title" accessibilityRole="header">
                {title}
              </ThemedText>
              <ThemedText variant="caption" tone="secondary">
                {note}
              </ThemedText>
            </View>
            {items.map((doc) => {
              const local = added[doc.doc_type];
              const filename = local?.filename ?? (doc.uploaded ? doc.filename : undefined);
              const bytes = local?.bytes ?? doc.bytes;
              return (
                <Card key={doc.doc_type}>
                  <ThemedText strong>{doc.label}</ThemedText>
                  <ThemedText variant="caption" tone="secondary">
                    {doc.description}
                  </ThemedText>
                  {filename ? (
                    <>
                      <StatusChip tone="verified" label={local ? 'Selected (not uploaded in demo)' : 'Saved'} />
                      <ThemedText variant="caption" tone="secondary" tnum>
                        {[
                          filename,
                          bytes ? formatBytes(bytes) : null,
                          !local && doc.uploaded_at ? formatRelativeTime(doc.uploaded_at) : null,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </ThemedText>
                    </>
                  ) : (
                    <StatusChip tone="attention" label="Missing" />
                  )}
                  <ActionButton
                    label={filename ? 'Replace file' : 'Choose file'}
                    variant={filename ? 'secondary' : 'primary'}
                    icon={Upload}
                    accessibilityLabel={`${filename ? 'Replace' : 'Choose'} ${doc.label}`}
                    onPress={() => void upload(doc)}
                  />
                  {filename ? (
                    <ActionButton
                      label="Delete file"
                      variant="quiet"
                      icon={Trash2}
                      accessibilityLabel={`Delete ${doc.label}`}
                      onPress={() => remove(doc, filename)}
                    />
                  ) : null}
                </Card>
              );
            })}
          </View>
        );
      })}

      <Notice tone="attention" text="PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded." />
      <HairlineGroup title="Never stored here" footer="The server rejects these with 403. Share them yourself if requested.">
        {documents
          .filter((d) => d.tier === 'blocked')
          .map((doc) => (
            <HairlineRow key={doc.doc_type} title={doc.label} subtitle={doc.description} value="Blocked" icon={Lock} />
          ))}
      </HairlineGroup>
    </Screen>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing.s2 },
  sectionHead: { gap: spacing.micro },
});
