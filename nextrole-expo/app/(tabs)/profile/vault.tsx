import * as DocumentPicker from 'expo-document-picker';
import { Lock, Trash2, Upload } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import type { DocTier, DocumentItem } from '@/types';
import { formatBytes, formatRelativeTime } from '@/utils';

import { Card, Notice, Screen, verified } from '../agent/_layout';

const TIERS: Array<{ tier: Exclude<DocTier, 'blocked'>; title: string; note: string }> = [
  { tier: 'auto', title: 'Attached automatically', note: 'Used whenever a form asks for it.' },
  { tier: 'ask', title: 'Ask me first', note: 'Never attached without your approval.' },
];

type Picked = { filename: string; bytes: number };

export default function VaultScreen() {
  const { documents, deleteDocument, openReceipt, liveApi, syncNow } = useAppStore();
  // Files chosen this session. Mock mode keeps them on this screen only.
  const [added, setAdded] = useState<Record<string, Picked>>({});
  const [error, setError] = useState<string>();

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
    <Screen title="Document vault" subtitle="Files the agent may attach" emptyTitle="The vault is empty">
      {error ? <Notice tone="danger" text={error} /> : null}
      {TIERS.map(({ tier, title, note }) => (
        <React.Fragment key={tier}>
          <ThemedText variant="title" accessibilityRole="header">
            {title}
          </ThemedText>
          <ThemedText variant="caption" tone="secondary">
            {note}
          </ThemedText>
          {documents
            .filter((d) => d.tier === tier)
            .map((doc) => {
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
                      <StatusChip tone="verified" label={local ? 'Selected (not uploaded in mock)' : 'Stored'} />
                      <ThemedText variant="caption" tone="secondary" tnum>
                        {[
                          filename,
                          bytes ? formatBytes(bytes) : null,
                          !local && doc.uploaded_at ? formatRelativeTime(doc.uploaded_at) : null,
                        ]
                          .filter(Boolean)
                          .join('  ')}
                      </ThemedText>
                    </>
                  ) : (
                    <StatusChip label="Not added" />
                  )}
                  <ActionButton
                    label={filename ? 'Replace file' : 'Choose file'}
                    variant="secondary"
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
        </React.Fragment>
      ))}

      <Notice tone="attention" text="PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded." />
      <HairlineGroup title="Blocked" footer="The server rejects these with 403. The agent never asks for or attaches them.">
        {documents
          .filter((d) => d.tier === 'blocked')
          .map((doc) => (
            <HairlineRow key={doc.doc_type} title={doc.label} subtitle={doc.description} value="Blocked" icon={Lock} />
          ))}
      </HairlineGroup>
    </Screen>
  );
}
