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
import { runOnUI, useAnimatedReaction, useReducedMotion, useSharedValue } from 'react-native-reanimated';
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
  const { colors, isDark } = useTheme();
  return (
    <View
      style={[
        style,
        styles.background,
        { backgroundColor: colors.surfacePanel, borderTopColor: isDark ? colors.specularTop : colors.borderSubtle },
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
  const active = useSharedValue(true);
  const ref = useRef<BottomSheetModal>(null);
  const presented = useRef(false);
  const pendingDismiss = useRef(false);
  const reopenQueued = useRef(false);
  const visibleRef = useRef(visible);
  visibleRef.current = visible;

  useAnimatedReaction(
    () => (active.value ? animatedIndex.value : -1),
    (index) => {
      'worklet';
      if (!active.value) return;
      const prev = indexMap.value;
      if (prev[sheetKey] === index) return;
      const next: Record<string, number> = {};
      for (const k in prev) {
        next[k] = prev[k];
      }
      next[sheetKey] = index;
      indexMap.value = next;
    },
    [sheetKey, active, indexMap]
  );

  // Remove this sheet's indexMap entry on unmount without synchronous JS shared-value reads.
  useEffect(() => {
    active.set(true);
    return () => {
      active.set(false);
      presented.current = false;
      pendingDismiss.current = false;
      reopenQueued.current = false;
      runOnUI((key: string) => {
        'worklet';
        const prev = indexMap.value;
        if (!(key in prev)) return;
        const next: Record<string, number> = {};
        for (const k in prev) {
          if (k !== key) next[k] = prev[k];
        }
        indexMap.value = next;
      })(sheetKey);
    };
  }, [active, indexMap, sheetKey]);

  const springOpen = useBottomSheetSpringConfigs(springV3.sheet);
  const springClose = useBottomSheetSpringConfigs(springV3.sheetClose);
  const fade = useBottomSheetTimingConfigs({ duration: durations.exitFast, easing: easings.uiOut });

  useEffect(() => {
    if (visible) {
      if (pendingDismiss.current) {
        // Wait for the in-flight programmatic dismiss to finish before re-presenting.
        reopenQueued.current = true;
      } else if (!presented.current) {
        reopenQueued.current = false;
        presented.current = true;
        ref.current?.present();
      }
    } else {
      reopenQueued.current = false;
      if (presented.current) {
        presented.current = false;
        pendingDismiss.current = true;
        ref.current?.dismiss(reduceMotion ? fade : springClose);
      }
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

  const clearIndexOnUI = useCallback(() => {
    animatedIndex.set(-1);
    runOnUI((key: string) => {
      'worklet';
      const prev = indexMap.value;
      if (!(key in prev) || prev[key] === -1) return;
      const next: Record<string, number> = {};
      for (const k in prev) {
        next[k] = prev[k];
      }
      next[key] = -1;
      indexMap.value = next;
    })(sheetKey);
  }, [animatedIndex, indexMap, sheetKey]);

  const handleChange = useCallback(
    (index: number) => {
      if (index === -1) {
        presented.current = false;
        clearIndexOnUI();
      }
    },
    [clearIndexOnUI]
  );

  const handleDismiss = useCallback(() => {
    clearIndexOnUI();
    presented.current = false;
    const wasProgrammaticDismiss = pendingDismiss.current;
    pendingDismiss.current = false;
    if (wasProgrammaticDismiss) {
      // Rapid true -> false -> true: re-present now that the previous close completed.
      if (reopenQueued.current && visibleRef.current) {
        reopenQueued.current = false;
        presented.current = true;
        ref.current?.present();
      }
      return;
    }
    reopenQueued.current = false;
    // Swipe or scrim dismissal: tell the owner. Programmatic dismissal already returned above.
    if (visibleRef.current) onClose();
  }, [clearIndexOnUI, onClose]);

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
      onChange={handleChange}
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
