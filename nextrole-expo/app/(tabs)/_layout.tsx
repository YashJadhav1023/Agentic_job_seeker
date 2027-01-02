import { StackActions } from '@react-navigation/native';
import { Tabs } from 'expo-router';
import { Activity, Briefcase, House, LayoutGrid, Search, type LucideIcon } from 'lucide-react-native';
import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FloatingContextDock, GlassSurface, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { layout, radius, spacing, useTheme } from '@/theme';
import { hapticSelection } from '@/utils';

type TabBarProps = Parameters<NonNullable<React.ComponentProps<typeof Tabs>['tabBar']>>[0];

const TABS: Array<{ name: string; label: string; icon: LucideIcon }> = [
  { name: 'home', label: 'Home', icon: House },
  { name: 'search', label: 'Search', icon: Search },
  { name: 'jobs', label: 'Jobs', icon: Briefcase },
  { name: 'runs', label: 'Runs', icon: Activity },
  { name: 'more', label: 'Menu', icon: LayoutGrid },
];

// Hidden tab stacks keep deep links like /(tabs)/agent/... and /(tabs)/profile/... working.
const HIDDEN_TABS = ['agent', 'profile'] as const;

export default function TabsLayout() {
  const { colors } = useTheme();

  return (
    <View style={styles.fill}>
      <Tabs
        tabBar={(props) => <TabBar {...props} />}
        screenOptions={{
          headerShown: false,
          animation: 'none',
          lazy: true,
          freezeOnBlur: true,
          sceneStyle: { backgroundColor: colors.canvas },
        }}
      >
        {TABS.map((tab) => (
          <Tabs.Screen key={tab.name} name={tab.name} options={{ title: tab.label }} />
        ))}
        {HIDDEN_TABS.map((name) => (
          <Tabs.Screen key={name} name={name} options={{ href: null }} />
        ))}
      </Tabs>
      <FloatingContextDock />
    </View>
  );
}

interface TabBadge {
  count: number;
  meaning: string;
  tone: 'attention' | 'accent';
}

function TabBar({ state, navigation }: TabBarProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { homeBadgeCount, activeRuns, pendingQuestions } = useStoreSelector(
    (s) => ({
      homeBadgeCount: s.needsYouCount + s.pendingReviewCount,
      activeRuns: s.queueSnapshot.running.length + s.queueSnapshot.queued.length,
      pendingQuestions: s.formQuestions.filter((q) => q.status === 'pending').length,
    }),
    shallowEqual
  );

  const badges: Record<string, TabBadge> = {
    home: { count: homeBadgeCount, meaning: 'need you', tone: 'attention' },
    runs: { count: activeRuns, meaning: 'active runs', tone: 'accent' },
    more: { count: pendingQuestions, meaning: 'questions to answer', tone: 'attention' },
  };

  return (
    <GlassSurface
      corner={0}
      style={styles.bar}
      contentStyle={[
        styles.row,
        { paddingBottom: insets.bottom, paddingStart: insets.left, paddingEnd: insets.right },
      ]}
    >
      {TABS.map(({ name, label, icon: Icon }) => {
        const index = state.routes.findIndex((r) => r.name === name);
        const route = state.routes[index];
        if (!route) return null;
        const focused = state.index === index;
        const badge = badges[name];
        const count = badge?.count ?? 0;
        const badgeBg = badge?.tone === 'accent' ? colors.accent : colors.attention;
        const badgeInk = badge?.tone === 'accent' ? colors.onAccent : colors.onAttention;

        return (
          <Pressable
            key={route.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: focused }}
            accessibilityLabel={count > 0 ? `${label}, ${count} ${badge?.meaning}` : label}
            style={styles.item}
            onPress={() => {
              const event = navigation.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
              if (event.defaultPrevented) return;
              const nested = route.state;
              const isDeep = Boolean(
                nested &&
                  nested.type === 'stack' &&
                  typeof nested.index === 'number' &&
                  nested.index > 0 &&
                  typeof nested.key === 'string'
              );
              if (focused) {
                if (isDeep && nested?.key) {
                  hapticSelection();
                  navigation.dispatch({ ...StackActions.popToTop(), target: nested.key });
                }
                return;
              }
              hapticSelection();
              const paramsScreen =
                route.params && typeof route.params === 'object' && 'screen' in route.params
                  ? (route.params as { screen?: unknown }).screen
                  : undefined;
              if (isDeep || (paramsScreen && paramsScreen !== 'index')) {
                if (isDeep && nested?.key) {
                  navigation.dispatch({ ...StackActions.popToTop(), target: nested.key });
                }
                navigation.navigate(route.name, { screen: 'index' });
              } else {
                navigation.navigate(route.name);
              }
            }}
            onLongPress={() => navigation.emit({ type: 'tabLongPress', target: route.key })}
          >
            {focused ? <View style={[styles.indicator, { backgroundColor: colors.accent }]} /> : null}
            <View style={styles.iconWrap}>
              <Icon size={22} strokeWidth={focused ? 2 : 1.75} color={focused ? colors.accent : colors.inkTertiary} />
              {count > 0 ? (
                <View style={[styles.badge, { backgroundColor: badgeBg, borderColor: colors.canvas }]}>
                  <ThemedText variant="caption" tnum color={badgeInk} style={styles.badgeText}>
                    {count > 99 ? '99+' : count}
                  </ThemedText>
                </View>
              ) : null}
            </View>
            <ThemedText
              variant="caption"
              strong={focused}
              tone={focused ? 'accent' : 'tertiary'}
              numberOfLines={1}
              style={styles.label}
            >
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
    minHeight: layout.tabBarHeight,
    paddingTop: spacing.s1,
    paddingBottom: spacing.micro,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.micro,
  },
  indicator: {
    position: 'absolute',
    top: 0,
    width: spacing.s3 + spacing.micro,
    height: 3,
    borderBottomLeftRadius: radius.full,
    borderBottomRightRadius: radius.full,
  },
  iconWrap: {
    width: spacing.s3 + spacing.micro,
    height: spacing.s3,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badge: {
    position: 'absolute',
    top: -6,
    start: 14,
    minWidth: 20,
    minHeight: 20,
    paddingHorizontal: spacing.micro,
    borderRadius: radius.full,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badgeText: {
    includeFontPadding: false,
  },
  label: {
    includeFontPadding: false,
  },
});
