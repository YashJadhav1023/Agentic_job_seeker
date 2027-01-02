import React from 'react';
import { Platform, Text, type TextProps, type TextStyle } from 'react-native';

import {
  fallbackWeightFamilies,
  tabularNumsStyle,
  textVariants,
  useTheme,
  variantWeightFamilies,
  type SemanticColors,
  type TextVariant,
} from '@/theme';
import { balanceHeadline } from '@/utils';

export type TextTone =
  | 'primary'
  | 'secondary'
  | 'tertiary'
  | 'accent'
  | 'verified'
  | 'attention'
  | 'danger'
  | 'onAccent';

const toneColor: Record<TextTone, keyof SemanticColors> = {
  primary: 'inkPrimary',
  secondary: 'inkSecondary',
  tertiary: 'inkTertiary',
  accent: 'accentInk',
  verified: 'verifiedInk',
  attention: 'attentionInk',
  danger: 'dangerInk',
  onAccent: 'onAccent',
};

const variantWeight = { display: 'bold', title: 'semibold', body: 'regular', caption: 'medium' } as const;

export interface ThemedTextProps extends TextProps {
  variant?: TextVariant;
  strong?: boolean;
  mono?: boolean;
  tnum?: boolean;
  balanced?: boolean;
  tone?: TextTone;
  /** A SemanticColors value. Overrides `tone`. */
  color?: string;
}

export function ThemedText({
  variant = 'body',
  strong = false,
  mono = false,
  tnum = false,
  balanced,
  tone = 'primary',
  color,
  style,
  children,
  ...rest
}: ThemedTextProps) {
  const { colors, fontsLoaded } = useTheme();
  const isHeadline = variant === 'display' || variant === 'title';
  const shouldBalance = balanced ?? isHeadline;
  const weight = strong && !isHeadline ? 'semibold' : variantWeight[variant];
  const family = mono ? 'mono' : 'sans';

  const fontStyle: TextStyle = fontsLoaded
    ? { fontFamily: variantWeightFamilies[family][weight] }
    : {
        fontFamily: fallbackWeightFamilies[family].fontFamily,
        fontWeight: fallbackWeightFamilies[family][weight],
      };

  const content =
    shouldBalance && Platform.OS === 'ios' && typeof children === 'string'
      ? balanceHeadline(children)
      : children;

  return (
    <Text
      textBreakStrategy={shouldBalance ? 'balanced' : 'highQuality'}
      {...rest}
      style={[
        textVariants[variant],
        fontStyle,
        { color: color ?? colors[toneColor[tone]] },
        tnum && tabularNumsStyle,
        style,
      ]}
    >
      {content}
    </Text>
  );
}
