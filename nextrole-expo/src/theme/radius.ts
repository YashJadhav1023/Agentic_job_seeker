// Concentric continuous corners — DESIGN.md Sec 2.4
// Borderless nesting: R_in = R_out - pad
// Bordered nesting:   R_in = R_out - pad - borderWidth
export const radius = {
  sm: 8,         // Icon wells, compact tags (12 - 4)
  md: 12,        // Inputs, buttons, rows in grouped wells (20 - 8)
  dockInner: 16, // Action pills inside floating dock (24 - 8)
  lg: 20,        // Section groups, receipt card, standalone panels (28 - 8)
  dock: 24,      // Floating contextual action dock shell
  sheet: 28,     // Bottom sheets & recessed background root frame
  full: 9999,    // Capsules: Live Activity Pill, Slide-to-Confirm track/thumb, filter chips
} as const;

export const BORDER_CURVE = 'continuous' as const;

export const concentricRadii = {
  sheetToGroup: radius.lg,       // 28 - 8 = 20
  groupToRow: radius.md,         // 20 - 8 = 12
  rowToIconWell: radius.sm,      // 12 - 4 = 8
  dockToPill: radius.dockInner,  // 24 - 8 = 16
  pillToIcon: radius.sm,         // 16 - 8 = 8
  borderedWellInner: 11,         // 20 - 8 - 1 = 11
} as const;

export function innerRadius(outer: number, pad: number, borderWidth = 0): number {
  return Math.max(0, outer - pad - borderWidth);
}
