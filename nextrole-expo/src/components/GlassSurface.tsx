import { BlurView } from 'expo-blur';
import React from 'react';
import { Platform, StyleSheet, View, type StyleProp, type ViewProps, type ViewStyle } from 'react-native';

import { BORDER_CURVE, glass, radius, useTheme } from '@/theme';

export interface GlassSurfaceProps extends ViewProps {
  /** Corner radius of the shell. */
  corner?: number;
  /** Use solid surfacePanel (WebView, remote viewer, video frames). */
  forceOpaque?: boolean;
  style?: StyleProp<ViewStyle>;
  contentStyle?: StyleProp<ViewStyle>;
}

// dimezisBlurView on Android 36 Fabric clips/hides sibling subtrees behind absolute overlays.
const canBlur = Platform.OS === 'ios';

export function GlassSurface({
  corner = radius.lg,
  forceOpaque = false,
  style,
  contentStyle,
  children,
  ...rest
}: GlassSurfaceProps) {
  const { colors, isDark } = useTheme();
  const blur = canBlur && !forceOpaque;

  return (
    <View
      {...rest}
      style={[styles.shell, { borderRadius: corner }, !blur && { backgroundColor: colors.surfacePanel }, style]}
    >
      {blur ? (
        <>
          <BlurView
            intensity={glass.blurIntensity}
            tint={isDark ? 'dark' : 'light'}
            experimentalBlurMethod="dimezisBlurView"
            style={StyleSheet.absoluteFill}
          />
          <View style={[StyleSheet.absoluteFill, { backgroundColor: colors.glassOverlay }]} />
        </>
      ) : null}
      <View style={contentStyle}>{children}</View>
      <View
        pointerEvents="none"
        style={[styles.specular, { borderTopColor: colors.specularTop, borderRadius: corner }]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  shell: { overflow: 'hidden', borderCurve: BORDER_CURVE },
  specular: {
    ...StyleSheet.absoluteFillObject,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
});
