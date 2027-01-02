import { Tabs } from 'expo-router';
import { Briefcase, House, UserRound, Wrench, type LucideIcon } from 'lucide-react-native';
import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FloatingContextDock, GlassSurface, ThemedText } from '@/components';
import { useAppStore } from '@/state';
import { layout, radius, spacing, useTheme } from '@/theme';
import { hapticSelection } from '@/utils';

type TabBarProps = Parameters<NonNullable<React.ComponentProps<typeof Tabs>['tabBar']>>[0];

const TABS: Array<{ name: string; label: string; icon: LucideIcon }> = [
  { name: 'home', label: 'Home', icon: House },
  { name: 'jobs', label: 'Jobs', icon: Briefcase },
  { name: 'agent', label: 'Agent', icon: Wrench },
  { name: 'profile', label: 'Profile', icon: UserRound },
];

export default function TabsLayout() {
  const { colors } = useTheme();

  return (
    <View style={styles.fill}>
      <Tabs
        tabBar={(props) => <TabBar {...props} />}
        screenOptions={{ headerShown: false, animation: 'none', sceneStyle: { backgroundColor: colors.canvas } }}
      >
        {TABS.map((tab) => (
          <Tabs.Screen key={tab.name} name={tab.name} options={{ title: tab.label }} />
        ))}
      </Tabs>
      <FloatingContextDock />
    </View>
  );
}

function TabBar({ state, navigation }: TabBarProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { needsYouCount, formQuestions } = useAppStore();
  const badges: Record<string, { count: number; meaning: string }> = {
    home: { count: needsYouCount, meaning: 'need you' },
    agent: { count: formQuestions.filter((q) => q.status === 'pending').length, meaning: 'questions to answer' },
  };

  return (
    <GlassSurface
      corner={0}
      style={styles.bar}
      contentStyle={[styles.row, { paddingBottom: insets.bottom, paddingStart: insets.left, paddingEnd: insets.right }]}
    >
      {TABS.map(({ name, label, icon: Icon }) => {
        const index = state.routes.findIndex((r) => r.name === name);
        const route = state.routes[index];
        if (!route) return null;
        const focused = state.index === index;
        const badge = badges[name];
        const count = badge?.count ?? 0;

        return (
          <Pressable
            key={route.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: focused }}
            accessibilityLabel={count > 0 ? `${label}, ${count} ${badge?.meaning}` : label}
            style={styles.item}
            onPress={() => {
              const event = navigation.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
              if (!focused && !event.defaultPrevented) {
                hapticSelection();
                navigation.navigate(route.name, route.params);
              }
            }}
            onLongPress={() => navigation.emit({ type: 'tabLongPress', target: route.key })}
          >
            {focused ? <View style={[styles.indicator, { backgroundColor: colors.accent }]} /> : null}
            <View>
              <Icon size={layout.iconMd} strokeWidth={1.75} color={focused ? colors.accent : colors.inkTertiary} />
              {count > 0 ? (
                <View style={[styles.badge, { backgroundColor: colors.attention }]}>
                  <ThemedText variant="caption" tnum color={colors.onAttention} style={styles.badgeText}>
                    {count > 99 ? '99+' : count}
                  </ThemedText>
                </View>
              ) : null}
            </View>
            <ThemedText variant="caption" tone={focused ? 'primary' : 'tertiary'} numberOfLines={1} style={styles.label}>
              {label}
            </ThemedText>
          </Pressable>
        );
      })}
    </GlassSurface>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  // Absolute so content scrolls under the glass; ScreenScroll reserves the clearance.
  bar: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  row: { flexDirection: 'row' },
  item: {
    flex: 1,
    minHeight: layout.tabBarHeight + spacing.micro,
    paddingTop: spacing.s1,
    paddingBottom: spacing.micro,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.micro,
  },
  indicator: { position: 'absolute', top: 0, width: spacing.s3, height: 3, borderRadius: radius.full },
  badge: {
    position: 'absolute',
    top: -spacing.micro,
    start: spacing.s2,
    minWidth: spacing.s2,
    paddingHorizontal: spacing.micro,
    borderRadius: radius.full,
    alignItems: 'center',
  },
  badgeText: { includeFontPadding: false },
  label: { includeFontPadding: false },
});
