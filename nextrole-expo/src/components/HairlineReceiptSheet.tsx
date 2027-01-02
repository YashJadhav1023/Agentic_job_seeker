import { router } from 'expo-router';
import { AlertTriangle, ShieldAlert } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { IrreversibleActionSpec, ReceiptDetailRow } from '@/types';

import { ActionButton } from './ActionButton';
import { RecessedBottomSheet } from './RecessedBottomSheet';
import { asHref, runDetailHref } from './routes';
import { SlideToConfirm } from './SlideToConfirm';
import { ThemedText } from './ThemedText';

/** Global receipt for irreversible actions. Open it with `useAppStore().openReceipt(spec)`. */
export function HairlineReceiptSheet() {
  const { colors } = useTheme();
  const { activeReceipt, receiptStatus, receiptResult, receiptIdempotencyKey, confirmReceipt, closeReceipt } =
    useAppStore();

  // Keep the last receipt on screen while the sheet animates away.
  const [shown, setShown] = useState<{ spec: IrreversibleActionSpec; key: string } | null>(null);
  useEffect(() => {
    if (activeReceipt && receiptIdempotencyKey) setShown({ spec: activeReceipt, key: receiptIdempotencyKey });
  }, [activeReceipt, receiptIdempotencyKey]);

  const [technical, setTechnical] = useState(false);
  useEffect(() => setTechnical(false), [receiptIdempotencyKey]);

  const spec = activeReceipt ?? shown?.spec;
  const idempotencyKey = receiptIdempotencyKey ?? shown?.key;
  const sending = receiptStatus === 'sending';
  const done = receiptStatus !== 'idle' && !sending;
  const toolName = spec?.id.startsWith('tool:') ? spec.id.slice('tool:'.length) : null;

  const handleResultPress = () => {
    const queued = receiptStatus === 'queued';
    const runId = queued ? receiptResult?.runId : undefined;
    const many = queued && (receiptResult?.runIds?.length ?? 0) > 1;
    closeReceipt();
    if (runId) router.push(runDetailHref(runId));
    else if (many) router.push(asHref('/(tabs)/home/runs'));
  };

  return (
    <RecessedBottomSheet
      visible={activeReceipt !== null}
      onClose={closeReceipt}
      locked={sending}
      dismissOnScrim={spec?.tone !== 'danger'}
    >
      {spec ? (
        <>
          <View style={styles.heading}>
            <ThemedText variant="title" accessibilityRole="header">
              {done && receiptResult ? receiptResult.title : spec.title}
            </ThemedText>
            <ThemedText tone="secondary" accessibilityLiveRegion="polite" selectable>
              {done && receiptResult ? receiptResult.message : spec.subtitle}
            </ThemedText>
          </View>

          <View style={[styles.details, { borderColor: colors.borderSubtle }]}>
            {spec.details.map((row) => (
              <DetailRow key={row.label} row={row} />
            ))}
          </View>

          {spec.warningNote && !done ? (
            <View style={[styles.warning, { backgroundColor: colors.attentionSoft, borderColor: colors.attentionBorder }]}>
              <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <ThemedText variant="caption" tone="attention" style={styles.flex}>
                {spec.warningNote}
              </ThemedText>
            </View>
          ) : null}

          <SlideToConfirm
            key={idempotencyKey}
            status={receiptStatus}
            label={spec.slideLabel}
            fallbackLabel={spec.fallbackButtonLabel}
            verifiedTitle={spec.verifiedTitle}
            tone={spec.tone}
            onConfirm={() => void confirmReceipt()}
          />

          {toolName && !sending ? (
            <ActionButton
              label="Open tool inputs"
              variant="quiet"
              onPress={() => {
                closeReceipt();
                router.push(asHref(`/(tabs)/agent/tool/${toolName}`));
              }}
            />
          ) : null}
          {done ? (
            <ActionButton label={receiptResult?.ctaLabel ?? 'Close'} onPress={handleResultPress} />
          ) : (
            <ActionButton label="Cancel" variant="quiet" disabled={sending} onPress={closeReceipt} />
          )}

          {idempotencyKey ? (
            <View style={styles.detail}>
              <ActionButton
                label={technical ? 'Hide technical details' : 'Technical details'}
                variant="quiet"
                accessibilityState={{ expanded: technical }}
                onPress={() => setTechnical((open) => !open)}
              />
              {technical ? (
                <>
                  <ThemedText variant="caption" tone="secondary">
                    Idempotency key
                  </ThemedText>
                  <View style={[styles.chip, { backgroundColor: colors.canvasSunken }]}>
                    <ThemedText variant="caption" mono selectable>
                      {idempotencyKey}
                    </ThemedText>
                  </View>
                </>
              ) : null}
            </View>
          ) : null}
        </>
      ) : null}
    </RecessedBottomSheet>
  );
}

function DetailRow({ row }: { row: ReceiptDetailRow }) {
  const { colors } = useTheme();
  const tone = row.tone === 'default' || !row.tone ? 'primary' : row.tone;
  return (
    <View style={styles.detail}>
      <ThemedText variant="caption" tone="secondary">
        {row.label}
      </ThemedText>
      <View style={styles.valueRow}>
        {row.tone === 'danger' ? (
          <ShieldAlert size={layout.iconSm} strokeWidth={1.75} color={colors.dangerInk} />
        ) : null}
        <ThemedText tone={tone} mono={row.mono} tnum={row.tnum} selectable={row.selectable} style={styles.value}>
          {row.value}
        </ThemedText>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  heading: { gap: spacing.s1 },
  details: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderBottomWidth: StyleSheet.hairlineWidth,
    paddingVertical: spacing.s2,
    gap: spacing.s2,
  },
  detail: { gap: spacing.micro },
  valueRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  value: { flexShrink: 1 },
  chip: { alignSelf: 'flex-start', borderRadius: radius.sm, padding: spacing.micro, borderCurve: BORDER_CURVE },
  warning: {
    flexDirection: 'row',
    gap: spacing.s1,
    padding: spacing.s1,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  flex: { flex: 1 },
});
