import { BlurView } from 'expo-blur';
import React from 'react';
import { Platform, StyleSheet, View, type StyleProp, type ViewProps, type ViewStyle } from 'react-native';

import { BORDER_CURVE, glass, radius, useTheme } from '@/theme';

export type GlassElevation = 'base' | 'raised' | 'floating';

export interface GlassSurfaceProps extends ViewProps {
  /** Corner radius of the shell. */
  corner?: number;
  /** Subtle tonal depth layer: base panel, raised inner card/pill, or floating chrome. */
  elevation?: GlassElevation;
  /** Use solid opaque panel fill (WebView, remote viewer, video frames). */
  forceOpaque?: boolean;
  /** Draw a crisp 1px hairline border around the shell (default true). */
  bordered?: boolean;
  /** Draw a delicate top ambient light band in both light and dark modes (default true). */
  ambient?: boolean;
  style?: StyleProp<ViewStyle>;
  contentStyle?: StyleProp<ViewStyle>;
}

// Android 36 Fabric clips/hides sibling subtrees behind absolute blur overlays, so Android uses
// layered translucent-tonal glass + hairline border + ambient top sheen instead of BlurView.
const canBlur = Platform.OS === 'ios';

export function GlassSurface({
  corner = radius.lg,
  elevation = 'base',
  forceOpaque = false,
  bordered = true,
  ambient = true,
  style,
  contentStyle,
  children,
  ...rest
}: GlassSurfaceProps) {
  const { colors, isDark } = useTheme();
  const blur = canBlur && !forceOpaque;

  const surfaceFill = forceOpaque
    ? colors.surfacePanel
    : elevation === 'floating'
      ? colors.glassFloating
      : elevation === 'raised'
        ? isDark
          ? colors.surfaceElevated
          : colors.surface
        : colors.surfacePanel;

  const overlayFill =
    elevation === 'floating' ? colors.glassFloating : colors.glassOverlay;

  const floatingShadow =
    elevation === 'floating' && !forceOpaque
      ? {
          boxShadow: isDark
            ? '0 6px 16px rgba(0, 0, 0, 0.30)'
            : '0 4px 12px rgba(20, 29, 24, 0.08)',
        }
      : null;

  return (
    <View
      {...rest}
      style={[
        styles.shell,
        { borderRadius: corner },
        bordered && { borderWidth: 1, borderColor: colors.glassBorder },
        !blur && { backgroundColor: surfaceFill },
        floatingShadow,
        style,
      ]}
    >
      {blur ? (
        <>
          <BlurView
            intensity={glass.blurIntensity}
            tint={isDark ? 'dark' : 'light'}
            style={StyleSheet.absoluteFill}
          />
          <View style={[StyleSheet.absoluteFill, { backgroundColor: overlayFill }]} />
        </>
      ) : null}
      {ambient && !forceOpaque ? (
        <View
          pointerEvents="none"
          style={[
            elevation === 'floating' ? styles.ambientCompact : styles.ambient,
            { backgroundColor: colors.ambientTop },
          ]}
        />
      ) : null}
      <View style={contentStyle}>{children}</View>
      {!forceOpaque ? (
        <View
          pointerEvents="none"
          style={[styles.specular, { borderTopColor: colors.specularTop, borderRadius: corner }]}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  shell: { overflow: 'hidden', borderCurve: BORDER_CURVE },
  ambient: { position: 'absolute', top: 0, left: 0, right: 0, height: 24 },
  ambientCompact: { position: 'absolute', top: 0, left: 0, right: 0, height: 16 },
  specular: {
    ...StyleSheet.absoluteFillObject,
    borderTopWidth: 1,
    borderCurve: BORDER_CURVE,
  },
});
