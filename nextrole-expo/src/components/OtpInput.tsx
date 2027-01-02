import React, { useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { BORDER_CURVE, radius, spacing, tabularNumsStyle, textVariants, useTheme, variantWeightFamilies, fallbackWeightFamilies } from '@/theme';

import { ThemedText } from './ThemedText';

export interface OtpInputProps extends Omit<TextInputProps, 'value' | 'onChangeText' | 'style'> {
  value: string;
  onChangeText: (digits: string) => void;
  label?: string;
  error?: string;
  maxDigits?: number;
}

/** One field, never per-digit boxes: keeps SMS autofill, paste and TalkBack working. */
export function OtpInput({ value, onChangeText, label = 'Verification code', error, maxDigits = 8, onFocus, onBlur, ...rest }: OtpInputProps) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.wrap}>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      <TextInput
        {...rest}
        value={value}
        // No maxLength: it would truncate a pasted "123 456" before the digits are extracted.
        onChangeText={(text) => onChangeText(text.replace(/\D/g, '').slice(0, maxDigits))}
        textContentType="oneTimeCode"
        autoComplete="sms-otp"
        keyboardType="number-pad"
        accessibilityLabel={label}
        onFocus={(e) => {
          setFocused(true);
          onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          onBlur?.(e);
        }}
        style={[
          textVariants.display,
          fontsLoaded
            ? { fontFamily: variantWeightFamilies.mono.medium }
            : { fontFamily: fallbackWeightFamilies.mono.fontFamily },
          tabularNumsStyle,
          styles.input,
          {
            color: colors.inkPrimary,
            backgroundColor: colors.canvasSunken,
            borderColor: error ? colors.danger : focused ? colors.accent : colors.borderStrong,
            borderWidth: error || focused ? spacing.micro / 2 : StyleSheet.hairlineWidth,
          },
        ]}
      />
      {error ? (
        <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </ThemedText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.micro },
  input: {
    minHeight: spacing.s7,
    paddingHorizontal: spacing.s2,
    textAlign: 'center',
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
});
