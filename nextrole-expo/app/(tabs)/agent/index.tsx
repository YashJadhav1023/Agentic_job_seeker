import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { AlarmClock, FileText, LayoutTemplate, MessagesSquare, Search, Terminal } from 'lucide-react-native';
import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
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
import { TOOL_CATEGORIES } from '@/mocks';
import { useAppStore } from '@/state';
import { layout, spacing, useTheme } from '@/theme';
import type { Tool, ToolCategory } from '@/types';

import { Chips, Field } from './_layout';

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
  const { tools, openCommandPalette, adapterMode, toolsError, reloadTools, connectionMode } = useAppStore();
  const [reloading, setReloading] = useState(false);
  const reload = () => {
    setReloading(true);
    void reloadTools().finally(() => setReloading(false));
  };
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const bottom = useBottomClearance();
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('All');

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
  // A failed or empty list is a load problem, never "no tool matches your search".
  const failed = adapterMode === 'error' || (connectionMode === 'live' && toolsError !== null);
  const empty = !failed && (adapterMode === 'empty' || (ready && tools.length === 0));
  const side = { paddingStart: insets.left + spacing.s2, paddingEnd: insets.right + spacing.s2 };

  const header = (
    <View style={styles.header}>
      <HeroHeader
        title="Agent"
        subtitle={`${tools.length} tools in ${TOOL_CATEGORIES.length} groups`}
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
        <HairlineGroup>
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
        <Field label="Search tools" placeholder="apply, email, alarm" value={query} onChangeText={setQuery} autoCapitalize="none" />
        <Chips<Filter>
          options={[
            { value: 'All', label: 'All', count: tools.length },
            ...TOOL_CATEGORIES.map((c) => ({ value: c, label: c, count: tools.filter((t) => t.category === c).length })),
          ]}
          value={filter}
          onChange={setFilter}
        />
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

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={ready ? items : []}
        estimatedItemSize={spacing.s8 + spacing.s4}
        keyboardShouldPersistTaps="handled"
        keyExtractor={(item) => (item.kind === 'group' ? item.category : item.tool.name)}
        getItemType={(item) => item.kind}
        ListHeaderComponent={header}
        contentContainerStyle={{ paddingBottom: bottom }}
        renderItem={({ item }) => (
          <View style={side}>
            {item.kind === 'group' ? (
              <ThemedText variant="title" tnum accessibilityRole="header" style={styles.group}>
                {`${item.category}  ${item.count}`}
              </ThemedText>
            ) : (
              <ToolRow tool={item.tool} />
            )}
          </View>
        )}
      />
    </View>
  );
}

function ToolRow({ tool }: { tool: Tool }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.row, { borderBottomColor: colors.borderSubtle }]}>
      <HairlineRow
        title={tool.name}
        subtitle={tool.description}
        onPress={() => router.push(asHref(`/(tabs)/agent/tool/${tool.name}`))}
      />
      {tool.goesOut || tool.destructive ? (
        <View style={styles.badges}>
          {tool.goesOut ? <StatusChip tone="attention" label="Goes out" /> : null}
          {tool.destructive ? <StatusChip tone="danger" label="Destructive" /> : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s3 },
  controls: { gap: spacing.s2 },
  group: { paddingTop: spacing.s3, paddingBottom: spacing.s1 },
  row: { borderBottomWidth: StyleSheet.hairlineWidth, paddingVertical: spacing.micro },
  badges: { flexDirection: 'row', gap: spacing.s1, paddingHorizontal: spacing.s1, paddingBottom: spacing.s1 },
});
