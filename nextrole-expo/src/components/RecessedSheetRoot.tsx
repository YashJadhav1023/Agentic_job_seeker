import React, { createContext, useContext } from 'react';
import { Platform, StyleSheet, useWindowDimensions, View } from 'react-native';
import Animated, {
  Extrapolation,
  interpolate,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  type SharedValue,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { BORDER_CURVE, radius, useTheme } from '@/theme';

const SKIP_ANDROID_RECESS = Platform.OS === 'android';

/** animatedIndex of every mounted sheet, keyed by sheet key. -1 closed, 0 presented. */
export type RecessIndexMap = SharedValue<Record<string, number>>;

const RecessContext = createContext<RecessIndexMap | null>(null);

export function useRecessIndexMap(): RecessIndexMap {
  const ctx = useContext(RecessContext);
  if (!ctx) throw new Error('useRecessIndexMap must be used within a RecessedSheetRoot');
  return ctx;
}

export interface RecessedSheetRootProps {
  /** The app shell that scales back while a sheet is open. */
  children: React.ReactNode;
  /** Chrome and global sheets that share the context but never scale. */
  overlay?: React.ReactNode;
}

export function RecessedSheetRoot({ children, overlay }: RecessedSheetRootProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const reduceMotion = useReducedMotion();
  const { height } = useWindowDimensions();
  const indexMap = useSharedValue<Record<string, number>>({});

  const recess = useAnimatedStyle(() => {
    'worklet';
    if (SKIP_ANDROID_RECESS || reduceMotion || height === 0) return {};
    const map = indexMap.value;
    let index = -1;
    for (const k in map) {
      if (map[k] > index) index = map[k];
    }
    const clamp = Extrapolation.CLAMP;
    return {
      borderRadius: interpolate(index, [-1, 0], [0, radius.sheet], clamp),
      opacity: interpolate(index, [-1, 0], [1, 0.84], clamp),
      transform: [
        { scale: interpolate(index, [-1, 0], [1, 0.9], clamp) },
        { translateY: interpolate(index, [-1, 0], [0, insets.top * 0.25], clamp) },
      ],
    };
  }, [reduceMotion, insets.top, height]);

  return (
    <RecessContext.Provider value={indexMap}>
      <View style={[styles.fill, { backgroundColor: SKIP_ANDROID_RECESS ? colors.canvas : colors.canvasSunken }]}>
        {SKIP_ANDROID_RECESS ? (
          <View style={[styles.shell, { backgroundColor: colors.canvas }]}>{children}</View>
        ) : (
          <Animated.View style={[styles.shell, { backgroundColor: colors.canvas }, recess]}>
            {children}
          </Animated.View>
        )}
        {overlay}
      </View>
    </RecessContext.Provider>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  shell: { flex: 1, overflow: 'hidden', borderCurve: BORDER_CURVE },
});
