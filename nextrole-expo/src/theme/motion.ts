import { Easing, ReduceMotion } from 'react-native-reanimated';

// Exact Reanimated 3.16 (v3) & v4 matched motion configs — DESIGN.md Sec 5.2
export const easings = {
  uiOut: Easing.bezier(0.23, 1, 0.32, 1),
  inOut: Easing.bezier(0.77, 0, 0.175, 1),
  sheet: Easing.bezier(0.32, 0.72, 0, 1),
  linear: Easing.linear,
} as const;

export const springs = {
  settle: {
    v4: { duration: 400, dampingRatio: 1.0, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 247, damping: 31.4, reduceMotion: ReduceMotion.System },
  },
  snapBack: {
    v4: { duration: 400, dampingRatio: 0.8, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 247, damping: 25.1, reduceMotion: ReduceMotion.System },
  },
  sheet: {
    v4: { duration: 300, dampingRatio: 0.8, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 439, damping: 33.5, reduceMotion: ReduceMotion.System },
  },
  sheetClose: {
    v4: { duration: 300, dampingRatio: 1.0, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 439, damping: 41.9, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
  dockMorph: {
    v4: { duration: 280, dampingRatio: 1.0, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 504, damping: 44.9, reduceMotion: ReduceMotion.System },
  },
  slideThumb: {
    v4: { duration: 260, dampingRatio: 0.9, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 584, damping: 43.5, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
  pillDismiss: {
    v4: { duration: 250, dampingRatio: 1.0, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 632, damping: 50.3, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
} as const;

// Direct Reanimated 3.16 shorthand for SDK 52 components
export const springV3 = {
  settle: springs.settle.v3,
  snapBack: springs.snapBack.v3,
  sheet: springs.sheet.v3,
  sheetClose: springs.sheetClose.v3,
  dockMorph: springs.dockMorph.v3,
  slideThumb: springs.slideThumb.v3,
  pillDismiss: springs.pillDismiss.v3,
} as const;

export const durations = {
  press: 120,
  exitFast: 150,
  state: 200,
  iconMorph: 300,
  shimmer: 1200,
  undoToastMs: 6000,
  imageCrossfade: 180,
} as const;

export const ENABLE_EXPERIMENTAL_SHARED_TRANSITIONS = false;
export const DEFAULT_BLURHASH = 'L24x^R9F00~q4n%M?b%M00WB00of';

export function projectVelocity(velocityPxPerSec: number, deceleration = 0.998): number {
  'worklet';
  return ((velocityPxPerSec / 1000) * deceleration) / (1 - deceleration);
}

export function rubberband(overshoot: number, dimension: number, resistance = 0.55): number {
  'worklet';
  if (dimension <= 0) return 0;
  return (overshoot * dimension * resistance) / (dimension + resistance * Math.abs(overshoot));
}
