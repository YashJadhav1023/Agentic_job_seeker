import { BottomSheetTextInput } from '@gorhom/bottom-sheet';
import { router } from 'expo-router';
import { Briefcase, LayoutGrid, Settings, ShieldAlert, Wrench, type LucideIcon } from 'lucide-react-native';
import React, { useEffect, useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { useAppStore } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';
import type { QuickFindEntry, QuickFindEntryKind, Tool } from '@/types';
import { buildQuickFindIndex, searchQuickFind } from '@/utils';

import { RecessedBottomSheet } from './RecessedBottomSheet';
import { asHref } from './routes';
import { ThemedText } from './ThemedText';

const kindIcon: Record<QuickFindEntryKind, LucideIcon> = {
  screen: LayoutGrid,
  action: LayoutGrid,
  setting: Settings,
  job: Briefcase,
  tool: Wrench,
};

const SNAP_POINTS = ['85%'];

/** Open with `useAppStore().openCommandPalette()`. */
export function CommandPalette() {
  const { colors, fontsLoaded } = useTheme();
  const { commandPaletteOpen, closeCommandPalette, jobs, tools, getToolByName, openReceipt } = useAppStore();
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (commandPaletteOpen) setQuery('');
  }, [commandPaletteOpen]);

  const index = useMemo(() => buildQuickFindIndex(jobs, tools), [jobs, tools]);
  const results = useMemo(() => searchQuickFind(index, query), [index, query]);

  const openToolReceipt = (tool: Tool) => {
    const required = tool.required.join(', ');
    openReceipt({
      id: `tool:${tool.name}`,
      title: `Run ${tool.name}`,
      subtitle: tool.description,
      slideLabel: 'Slide to run tool',
      fallbackButtonLabel: `Run ${tool.name}`,
      verifiedTitle: 'Tool finished',
      tone: tool.destructive ? 'danger' : 'accent',
      details: [
        { label: 'Tool', value: tool.name, mono: true, selectable: true },
        { label: 'Reach', value: tool.goesOut ? 'Acts outside the hub' : 'Changes hub data', tone: 'danger' },
        { label: 'Required inputs', value: required || 'None' },
      ],
      payload: { required, acceptsDryRun: tool.acceptsDryRun },
      simulateOutcome: 'queued',
      onConfirm: async () =>
        required
          ? { status: 'failed', title: 'Nothing was sent', message: `Add ${required} in the tool inputs first.`, ctaLabel: 'Close' }
          : undefined,
    });
  };

  // Selecting never executes: risky tools open the receipt, everything else navigates.
  const select = (entry: QuickFindEntry) => {
    closeCommandPalette();
    const tool = entry.toolName ? getToolByName(entry.toolName) : undefined;
    if (tool && (tool.goesOut || tool.destructive)) openToolReceipt(tool);
    else if (entry.route) router.push(asHref(entry.route));
  };

  return (
    <RecessedBottomSheet visible={commandPaletteOpen} onClose={closeCommandPalette} snapPoints={SNAP_POINTS}>
      <BottomSheetTextInput
        value={query}
        onChangeText={setQuery}
        autoFocus
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType="go"
        onSubmitEditing={() => {
          if (results[0]) select(results[0]);
        }}
        onKeyPress={(e) => {
          if (e.nativeEvent.key === 'Escape') closeCommandPalette();
        }}
        accessibilityLabel="Search screens, jobs and tools"
        placeholder="resume, Platform Engineer, send_email"
        placeholderTextColor={colors.inkTertiary}
        style={[
          textVariants.body,
          !fontsLoaded && styles.systemFont,
          styles.input,
          { color: colors.inkPrimary, borderColor: colors.borderStrong, backgroundColor: colors.canvasSunken },
        ]}
      />
      <View>
        {results.length === 0 ? (
          <ThemedText tone="secondary" accessibilityLiveRegion="polite">
            {`No screens, jobs or tools match “${query}”.`}
          </ThemedText>
        ) : null}
        {results.map((entry) => {
          const Icon = kindIcon[entry.kind];
          return (
            <Pressable
              key={entry.id}
              accessibilityRole="button"
              accessibilityLabel={`${entry.title}${entry.goesOut ? ', live action' : ''}`}
              onPress={() => select(entry)}
              style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surfaceRowPressed }]}
            >
              <Icon size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              <View style={styles.text}>
                <ThemedText strong numberOfLines={1}>
                  {entry.title}
                </ThemedText>
                <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
                  {entry.subtitle}
                </ThemedText>
              </View>
              {entry.goesOut ? (
                <View style={[styles.badge, { backgroundColor: colors.attentionSoft }]}>
                  <ShieldAlert size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
                  <ThemedText variant="caption" tone="attention">
                    Live action
                  </ThemedText>
                </View>
              ) : null}
            </Pressable>
          );
        })}
      </View>
    </RecessedBottomSheet>
  );
}

const styles = StyleSheet.create({
  input: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.s2,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  systemFont: { fontFamily: undefined },
  row: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    padding: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  text: { flex: 1, gap: spacing.micro },
  badge: { flexDirection: 'row', alignItems: 'center', gap: spacing.micro, padding: spacing.micro, borderRadius: radius.sm },
});
