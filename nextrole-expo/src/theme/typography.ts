import { Platform, type TextStyle } from 'react-native';

// Exact 4-font-size scale ONLY: 28 / 20 / 16 / 13 — DESIGN.md Sec 2.2
// Static font files set weight via fontFamily; omit fontWeight on custom fonts to prevent faux bold.
export const fontSizes = {
  display: 28,
  title: 20,
  body: 16,
  caption: 13,
} as const;

export const lineHeights = {
  display: 32, // 1.14x
  title: 26,   // 1.30x
  body: 24,    // 1.50x
  caption: 18, // 1.38x
} as const;

export const fontFamilies = {
  sansRegular: 'SourceSans3_400Regular',
  sansMedium: 'SourceSans3_500Medium',
  sansSemiBold: 'SourceSans3_600SemiBold',
  sansBold: 'SourceSans3_700Bold',
  monoRegular: 'JetBrainsMono_400Regular',
  monoMedium: 'JetBrainsMono_500Medium',
  fallbackSans: Platform.select({ ios: 'System', android: 'Roboto', default: 'System' }),
  fallbackMono: Platform.select({ ios: 'Menlo', android: 'monospace', default: 'monospace' }),
} as const;

export type TextVariant = 'display' | 'title' | 'body' | 'caption';

export const textVariants: Record<TextVariant, TextStyle> = {
  display: {
    fontSize: fontSizes.display,
    lineHeight: lineHeights.display,
    letterSpacing: -0.56,
    fontFamily: fontFamilies.sansBold,
  },
  title: {
    fontSize: fontSizes.title,
    lineHeight: lineHeights.title,
    letterSpacing: -0.2,
    fontFamily: fontFamilies.sansSemiBold,
  },
  body: {
    fontSize: fontSizes.body,
    lineHeight: lineHeights.body,
    letterSpacing: 0,
    fontFamily: fontFamilies.sansRegular,
  },
  caption: {
    fontSize: fontSizes.caption,
    lineHeight: lineHeights.caption,
    letterSpacing: 0,
    fontFamily: fontFamilies.sansMedium,
  },
};

export const variantWeightFamilies = {
  sans: {
    regular: fontFamilies.sansRegular,
    medium: fontFamilies.sansMedium,
    semibold: fontFamilies.sansSemiBold,
    bold: fontFamilies.sansBold,
  },
  mono: {
    regular: fontFamilies.monoRegular,
    medium: fontFamilies.monoMedium,
    semibold: fontFamilies.monoMedium,
    bold: fontFamilies.monoMedium,
  },
} as const;

export const fallbackWeightFamilies = {
  sans: {
    fontFamily: fontFamilies.fallbackSans,
    regular: '400' as const,
    medium: '500' as const,
    semibold: '600' as const,
    bold: '700' as const,
  },
  mono: {
    fontFamily: fontFamilies.fallbackMono,
    regular: '400' as const,
    medium: '500' as const,
    semibold: '600' as const,
    bold: '600' as const,
  },
} as const;

export const tabularNumsStyle: TextStyle = {
  fontVariant: ['tabular-nums'],
};
