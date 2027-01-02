import React from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useTheme } from '@/theme';

export interface StatusBarScrimProps {
  /** 'panel' matches HeroHeader surface; 'canvas' matches standard screen background. */
  tone?: 'canvas' | 'panel';
  backgroundColor?: string;
  style?: StyleProp<ViewStyle>;
}

/** Pinned top scrim matching the status bar inset so scrolled content never overlaps system icons. */
export function StatusBarScrim({ tone = 'canvas', backgroundColor, style }: StatusBarScrimProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  if (insets.top <= 0) return null;

  const fill = backgroundColor ?? (tone === 'panel' ? colors.surfacePanel : colors.canvas);
  return (
    <View
      pointerEvents="none"
      importantForAccessibility="no"
      accessibilityElementsHidden
      style={[styles.scrim, { height: Math.ceil(insets.top), backgroundColor: fill }, style]}
    />
  );
}

const styles = StyleSheet.create({
  scrim: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    zIndex: 20,
  },
});
