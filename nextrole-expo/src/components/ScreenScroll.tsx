import { useSegments } from 'expo-router';
import React from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { KeyboardAwareScrollView, type KeyboardAwareScrollViewProps } from 'react-native-keyboard-controller';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAppStore } from '@/state';
import { layout, spacing, useTheme } from '@/theme';

import { useDockHeight, useKeyboardOpen } from './dockMetrics';
import { useLivePillClearance } from './LiveActivityPill';
import { StatusBarScrim } from './StatusBarScrim';

export interface ScreenScrollProps extends KeyboardAwareScrollViewProps {
  /** Edge-to-edge node such as HeroHeader. When set, it owns the top safe area. */
  header?: React.ReactNode;
  bodyStyle?: StyleProp<ViewStyle>;
}

/** Bottom space to keep clear of the grounded tab bar and the floating dock. */
export function useBottomClearance(): number {
  const insets = useSafeAreaInsets();
  const segments = useSegments() as string[];
  const { activeDockMode } = useAppStore();
  const measured = useDockHeight();
  const keyboardOpen = useKeyboardOpen();
  if (segments[0] !== '(tabs)') return insets.bottom + spacing.s2;
  const dock =
    activeDockMode === 'idle' || keyboardOpen
      ? spacing.s2
      : Math.max(measured, layout.dockHeight) + layout.dockOffsetAboveTabs + spacing.s2;
  return layout.tabBarHeight + insets.bottom + dock;
}

export function ScreenScroll({ header, children, style, bodyStyle, contentContainerStyle, ...rest }: ScreenScrollProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const pillClearance = useLivePillClearance();
  const bottom = useBottomClearance();

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <KeyboardAwareScrollView
        contentInsetAdjustmentBehavior="never"
        keyboardShouldPersistTaps="handled"
        bottomOffset={spacing.s3}
        {...rest}
        style={[styles.fill, { backgroundColor: colors.canvas }, style]}
        contentContainerStyle={[{ paddingBottom: bottom }, contentContainerStyle]}
      >
        {header}
        <View
          style={[
            styles.body,
            {
              paddingTop: header ? spacing.s3 : insets.top + spacing.s2 + pillClearance,
              paddingStart: insets.left + spacing.s2,
              paddingEnd: insets.right + spacing.s2,
            },
            bodyStyle,
          ]}
        >
          {children}
        </View>
      </KeyboardAwareScrollView>
      <StatusBarScrim tone={header ? 'panel' : 'canvas'} />
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  body: { width: '100%', maxWidth: layout.readingMaxWidth, alignSelf: 'center', gap: spacing.s3 },
});
