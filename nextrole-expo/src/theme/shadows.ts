// Neutral elevation shadows ONLY — zero colored glow
export const shadows = {
  none: 'none',
  dock: '0 8px 24px rgba(20, 29, 24, 0.14)',
  sheet: '0 -4px 24px rgba(20, 29, 24, 0.12)',
  toast: '0 8px 24px rgba(20, 29, 24, 0.18)',
} as const;

export const elevationFallback = {
  none: 0,
  dock: 4,
  sheet: 8,
  toast: 6,
} as const;

export const glass = {
  blurIntensity: 32,
  tintOpacity: 0.90,
  minBlurAndroidApi: 31,
} as const;
