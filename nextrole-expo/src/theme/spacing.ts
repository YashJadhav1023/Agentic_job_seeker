// Strict 8px spacing grid (4px micro-optical only) — DESIGN.md Sec 2.1
export const spacing = {
  none: 0,
  micro: 4,
  s1: 8,
  s2: 16,
  s3: 24,
  s4: 32,
  s5: 40,
  s6: 48,
  s7: 56,
  s8: 64,
} as const;

export const layout = {
  tabBarHeight: spacing.s7, // 56dp inner height excluding bottom safe-area inset
  dockHeight: spacing.s7, // 56dp min height
  dockOffsetAboveTabs: spacing.s2, // 16dp above grounded 4-tab bar
  dockMaxWidth: 440,
  readingMaxWidth: 680,
  tabletBreakpoint: 600,
  minTouchTarget: spacing.s6, // 48dp Android Material baseline
  iconSm: 20,
  iconMd: 24,
  pillVisualHeight: spacing.s5, // 40dp visual, 48dp hitSlop
} as const;

export type SpacingToken = keyof typeof spacing;
