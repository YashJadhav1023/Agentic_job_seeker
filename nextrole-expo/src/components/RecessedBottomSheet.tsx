import {
  BottomSheetBackdrop,
  BottomSheetModal,
  BottomSheetScrollView,
  useBottomSheetSpringConfigs,
  useBottomSheetTimingConfigs,
  type BottomSheetBackdropProps,
  type BottomSheetBackgroundProps,
} from '@gorhom/bottom-sheet';
import React, { useCallback, useEffect, useRef } from 'react';
import { BackHandler, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useAnimatedReaction, useReducedMotion, useSharedValue } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { BORDER_CURVE, durations, easings, radius, shadows, spacing, springV3, useTheme } from '@/theme';

import { useRecessIndexMap } from './RecessedSheetRoot';

let nextSheetKey = 0;

export interface RecessedBottomSheetProps {
  visible: boolean;
  onClose: () => void;
  children: React.ReactNode;
  /** Omit for content-height sizing. */
  snapPoints?: Array<string | number>;
  /** Blocks swipe, scrim tap and hardware back (use while sending). */
  locked?: boolean;
  /** Set false for destructive sheets so a stray scrim tap cannot close them. */
  dismissOnScrim?: boolean;
}

function SheetBackground({ style }: BottomSheetBackgroundProps) {
  const { colors } = useTheme();
  return (
    <View
      style={[
        style,
        styles.background,
        { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop },
      ]}
    />
  );
}

export function RecessedBottomSheet({
  visible,
  onClose,
  children,
  snapPoints,
  locked = false,
  dismissOnScrim = true,
}: RecessedBottomSheetProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  const reduceMotion = useReducedMotion();
  const sheetKeyRef = useRef<string | null>(null);
  if (sheetKeyRef.current === null) {
    nextSheetKey += 1;
    sheetKeyRef.current = `s_${nextSheetKey}`;
  }
  const sheetKey = sheetKeyRef.current;
  const indexMap = useRecessIndexMap();
  const animatedIndex = useSharedValue(-1);
  const ref = useRef<BottomSheetModal>(null);
  const presented = useRef(false);
  const visibleRef = useRef(visible);
  visibleRef.current = visible;

  useAnimatedReaction(
    () => animatedIndex.value,
    (index) => {
      'worklet';
      const prev = indexMap.value;
      if (prev[sheetKey] === index) return;
      const next: Record<string, number> = {};
      for (const k in prev) {
        next[k] = prev[k];
      }
      next[sheetKey] = index;
      indexMap.value = next;
    },
    [sheetKey]
  );

  const springOpen = useBottomSheetSpringConfigs(springV3.sheet);
  const springClose = useBottomSheetSpringConfigs(springV3.sheetClose);
  const fade = useBottomSheetTimingConfigs({ duration: durations.exitFast, easing: easings.uiOut });

  useEffect(() => {
    if (visible && !presented.current) {
      presented.current = true;
      ref.current?.present();
    } else if (!visible && presented.current) {
      presented.current = false;
      ref.current?.dismiss(reduceMotion ? fade : springClose);
    }
  }, [visible, reduceMotion, fade, springClose]);

  useEffect(() => {
    if (!visible) return;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (!locked) onClose();
      return true;
    });
    return () => sub.remove();
  }, [visible, locked, onClose]);

  const handleDismiss = useCallback(() => {
    const prev = indexMap.value;
    if (prev[sheetKey] !== -1) {
      indexMap.value = { ...prev, [sheetKey]: -1 };
    }
    presented.current = false;
    // Swipe or scrim dismissal: tell the owner. Programmatic dismissal already has visible=false.
    if (visibleRef.current) onClose();
  }, [sheetKey, indexMap, onClose]);

  const renderBackdrop = useCallback(
    (props: BottomSheetBackdropProps) => (
      <BottomSheetBackdrop
        {...props}
        appearsOnIndex={0}
        disappearsOnIndex={-1}
        opacity={1}
        pressBehavior={locked || !dismissOnScrim ? 'none' : 'close'}
        style={[props.style, { backgroundColor: colors.scrim }]}
      />
    ),
    [locked, dismissOnScrim, colors.scrim]
  );

  return (
    <BottomSheetModal
      ref={ref}
      animatedIndex={animatedIndex}
      animationConfigs={reduceMotion ? fade : springOpen}
      snapPoints={snapPoints}
      enableDynamicSizing={!snapPoints}
      maxDynamicContentSize={height - insets.top - spacing.s6}
      topInset={insets.top}
      enablePanDownToClose={!locked}
      enableContentPanningGesture={!locked}
      enableHandlePanningGesture={!locked}
      keyboardBehavior="interactive"
      keyboardBlurBehavior="restore"
      android_keyboardInputMode="adjustResize"
      backdropComponent={renderBackdrop}
      backgroundComponent={SheetBackground}
      handleIndicatorStyle={[styles.grabber, { backgroundColor: colors.inkTertiary }]}
      onDismiss={handleDismiss}
    >
      <BottomSheetScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + spacing.s3 }]}
      >
        {children}
      </BottomSheetScrollView>
    </BottomSheetModal>
  );
}

const styles = StyleSheet.create({
  background: {
    borderTopLeftRadius: radius.sheet,
    borderTopRightRadius: radius.sheet,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
    boxShadow: shadows.sheet,
  },
  grabber: { width: spacing.s4, height: spacing.micro },
  content: { paddingHorizontal: spacing.s2, paddingTop: spacing.s1, gap: spacing.s2 },
});
