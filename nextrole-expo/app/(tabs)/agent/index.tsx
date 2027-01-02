import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { AlarmClock, FileText, LayoutTemplate, MessagesSquare, Search, Terminal } from 'lucide-react-native';
import React, { memo, useCallback, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  StateView,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { StatusBarScrim } from '@/components/StatusBarScrim';
import { TOOL_CATEGORIES } from '@/mocks';
import { shallowEqual, useStoreSelector } from '@/state';
import { layout, radius, spacing, useTheme } from '@/theme';
import type { Tool, ToolCategory } from '@/types';
import { hapticSelection } from '@/utils';

import { Field, goBack } from './_layout';

type Filter = 'All' | ToolCategory;
type Item = { kind: 'group'; category: ToolCategory; count: number } | { kind: 'tool'; tool: Tool };

const LINKS = [
  { title: 'Form questions', subtitle: 'Pending answers and memory vault', path: 'questions', icon: MessagesSquare },
  { title: 'Alarms', subtitle: 'Scheduled runs and scheduler health', path: 'alarms', icon: AlarmClock },
  { title: 'Master prompt', subtitle: 'How answers are written', path: 'master-prompt', icon: FileText },
  { title: 'Form layouts', subtitle: 'Saved structural recipes', path: 'layouts', icon: LayoutTemplate },
  { title: 'MCP inspector', subtitle: 'Raw JSON-RPC diagnostics', path: 'mcp-inspector', icon: Terminal },
];

export default function AgentScreen() {
  const { tools, openCommandPalette, adapterMode, toolsError, reloadTools, connectionMode } = useStoreSelector(
    (s) => ({
      tools: s.tools,
      openCommandPalette: s.openCommandPalette,
      adapterMode: s.adapterMode,
      toolsError: s.toolsError,
      reloadTools: s.reloadTools,
      connectionMode: s.connectionMode,
    }),
    shallowEqual
  );
  const [reloading, setReloading] = useState(false);
  const reload = useCallback(() => {
    setReloading(true);
    void reloadTools().finally(() => setReloading(false));
  }, [reloadTools]);
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const bottom = useBottomClearance();
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('All');

  const countsByCategory = useMemo(() => {
    const map = new Map<ToolCategory, number>();
    for (const c of TOOL_CATEGORIES) map.set(c, 0);
    for (const t of tools) map.set(t.category, (map.get(t.category) ?? 0) + 1);
    return map;
  }, [tools]);

  const items = useMemo<Item[]>(() => {
    const q = query.trim().toLowerCase();
    return TOOL_CATEGORIES.flatMap((category) => {
      if (filter !== 'All' && filter !== category) return [];
      const matches = tools.filter(
        (t) => t.category === category && (!q || `${t.name} ${t.description}`.toLowerCase().includes(q))
      );
      if (matches.length === 0) return [];
      return [
        { kind: 'group', category, count: matches.length } as const,
        ...matches.map((tool) => ({ kind: 'tool', tool }) as const),
      ];
    });
  }, [tools, query, filter]);

  const ready = adapterMode === 'content' || adapterMode === 'stale';
  const failed = adapterMode === 'error' || (connectionMode === 'live' && toolsError !== null);
  const empty = !failed && (adapterMode === 'empty' || (ready && tools.length === 0));
  const side = useMemo(
    () => ({ paddingStart: insets.left + spacing.s2, paddingEnd: insets.right + spacing.s2 }),
    [insets.left, insets.right]
  );

  const chipOptions: Array<{ value: Filter; label: string; count: number }> = useMemo(
    () => [
      { value: 'All', label: 'All', count: tools.length },
      ...TOOL_CATEGORIES.map((c) => ({ value: c, label: c, count: countsByCategory.get(c) ?? 0 })),
    ],
    [tools.length, countsByCategory]
  );

  const openTool = useCallback((name: string) => {
    router.push(asHref(`/(tabs)/agent/tool/${name}`));
  }, []);

  const header = (
    <View style={styles.header}>
      <HeroHeader
        title="All tools"
        subtitle={`${tools.length} developer tools in ${TOOL_CATEGORIES.length} groups`}
        onBack={goBack}
        trailing={
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Open command palette"
            hitSlop={spacing.s2}
            onPress={openCommandPalette}
          >
            <Search size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
          </Pressable>
        }
      />
      <View style={[styles.controls, side]}>
        <HairlineGroup title="Shortcuts">
          {LINKS.map((link) => (
            <HairlineRow
              key={link.path}
              title={link.title}
              subtitle={link.subtitle}
              icon={link.icon}
              onPress={() => router.push(asHref(`/(tabs)/agent/${link.path}`))}
            />
          ))}
        </HairlineGroup>
        <Field
          label="Search tools"
          placeholder="apply, email, alarm"
          value={query}
          onChangeText={setQuery}
          autoCapitalize="none"
          autoCorrect={false}
        />
      </View>

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={[styles.chipRow, side]}
      >
        {chipOptions.map((option) => {
          const selected = filter === option.value;
          return (
            <Pressable
              key={option.value}
              accessibilityRole="radio"
              accessibilityState={{ checked: selected }}
              accessibilityLabel={`${option.label}, ${option.count}`}
              onPress={() => {
                hapticSelection();
                setFilter(option.value);
              }}
              style={[
                styles.chip,
                {
                  backgroundColor: selected ? colors.accentSoft : colors.surfaceElevated,
                  borderColor: selected ? colors.accent : colors.borderSubtle,
                },
              ]}
            >
              <ThemedText variant="caption" tone={selected ? 'accent' : 'secondary'} tnum numberOfLines={1}>
                {`${option.label}  ${option.count}`}
              </ThemedText>
            </Pressable>
          );
        })}
      </ScrollView>

      <View style={[styles.controls, side]}>
        {adapterMode === 'stale' ? <StatusChip tone="attention" label="Showing saved tool list" /> : null}
        {adapterMode === 'loading' || reloading ? <StateView state="loading" /> : null}
        {!reloading && (failed || empty) ? (
          <StateView
            state={failed ? 'error' : 'empty'}
            title={failed ? 'Could not load tools' : 'No tools reported'}
            message={failed ? (toolsError ?? undefined) : undefined}
            actionLabel="Reload tools"
            onAction={reload}
          />
        ) : null}
        {ready && tools.length > 0 && items.length === 0 ? (
          <StateView
            state="empty"
            title={`No tools match "${query.trim()}"`}
            actionLabel="Clear filters"
            onAction={() => {
              setQuery('');
              setFilter('All');
            }}
          />
        ) : null}
      </View>
    </View>
  );

  const renderItem = useCallback(
    ({ item }: { item: Item }) => (
      <View style={side}>
        {item.kind === 'group' ? (
          <ThemedText variant="title" tnum accessibilityRole="header" style={styles.group}>
            {`${item.category} · ${item.count}`}
          </ThemedText>
        ) : (
          <ToolRow tool={item.tool} onOpen={openTool} borderColor={colors.borderSubtle} pressedColor={colors.surfaceRowPressed} />
        )}
      </View>
    ),
    [side, openTool, colors.borderSubtle, colors.surfaceRowPressed]
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <StatusBarScrim tone="panel" />
      <FlashList
        data={ready ? items : []}
        estimatedItemSize={76}
        keyboardShouldPersistTaps="handled"
        keyExtractor={(item) => (item.kind === 'group' ? `g:${item.category}` : item.tool.name)}
        getItemType={(item) => item.kind}
        ListHeaderComponent={header}
        contentContainerStyle={{ paddingBottom: bottom }}
        renderItem={renderItem}
      />
    </View>
  );
}

interface ToolRowProps {
  tool: Tool;
  onOpen: (name: string) => void;
  borderColor: string;
  pressedColor: string;
}

const ToolRow = memo(function ToolRow({ tool, onOpen, borderColor, pressedColor }: ToolRowProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${tool.name}. ${tool.description}`}
      onPress={() => onOpen(tool.name)}
      style={({ pressed }) => [
        styles.row,
        { borderBottomColor: borderColor },
        pressed && { backgroundColor: pressedColor },
      ]}
    >
      <View style={styles.rowText}>
        <ThemedText strong mono numberOfLines={1}>
          {tool.name}
        </ThemedText>
        <ThemedText variant="caption" tone="secondary" numberOfLines={2}>
          {tool.description}
        </ThemedText>
      </View>
      {tool.goesOut || tool.destructive ? (
        <View style={styles.badges}>
          {tool.goesOut ? <StatusChip tone="attention" label="Goes out" /> : null}
          {tool.destructive ? <StatusChip tone="danger" label="Destructive" /> : null}
        </View>
      ) : null}
    </Pressable>
  );
});

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s2 },
  controls: { gap: spacing.s2 },
  chipRow: { gap: spacing.s1, paddingVertical: spacing.micro },
  chip: {
    minHeight: 36,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: spacing.s2,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
  },
  group: { paddingTop: spacing.s3, paddingBottom: spacing.s1 },
  row: {
    borderBottomWidth: StyleSheet.hairlineWidth,
    paddingVertical: spacing.s1 + 2,
    paddingHorizontal: spacing.micro,
    gap: spacing.micro,
  },
  rowText: { gap: 2 },
  badges: { flexDirection: 'row', gap: spacing.s1, paddingTop: 2 },
});
