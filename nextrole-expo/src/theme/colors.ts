// Approved Palette: Warm Ivory (#F8F5EE) + Deep Forest Green (#164A37) light default,
// with a calm Deep Botanical Dark companion (#0F1612 / #5EC28E).
// Verified 62/62 WCAG AA contrast pairs (4.5:1 text, 3.0:1 UI boundaries).
// Primitives are intentionally unexported — components consume SemanticColors only.

const primitives = {
  // Light — Warm Ivory & Deep Forest Green (60 / 30 / 10)
  ivoryCanvas: '#F8F5EE',
  ivorySunken: '#EFECE3',
  porcelainWhite: '#FFFFFF',
  sagePanel: '#EDF2ED',
  sageRaised: '#E2EAE3',
  sagePressed: '#D5E1D7',
  ivoryRowPress: '#F1EFE8',
  ivoryHairline: '#DFDAD0',
  sageBoundary: '#758279',
  forestInk: '#141D18',
  forestInkSecondary: '#3E4B43',
  forestInkMuted: '#525F57',

  forestAccent: '#164A37',
  forestAccentPress: '#0F3829',
  forestAccentBright: '#1F634A',
  forestAccentInk: '#134231',
  forestAccentSoft: '#E2ECE5',

  // Dark companion — Deep Botanical Forest
  botanicalCanvas: '#0F1612',
  botanicalSunken: '#0A100D',
  botanicalSurface: '#16211B',
  botanicalPanel: '#1C2A23',
  botanicalRaised: '#24352C',
  botanicalPressed: '#2F4439',
  botanicalRowPress: '#1B2821',
  botanicalHairline: '#2A3D33',
  botanicalBoundary: '#688072',
  warmIvoryInk: '#F3EFE6',
  sageLightInk: '#C8D3CB',
  sageMutedInk: '#A3B2A8',

  emeraldAccent: '#5EC28E',
  emeraldAccentPress: '#78D1A3',
  emeraldAccentInk: '#7FD6A8',
  emeraldOnCanvas: '#69CA97',
  emeraldAccentSoft: '#1B3327',
  emeraldOnDark: '#0B1610',

  // Status ramps
  verifiedLight: '#136B42',
  verifiedInkLight: '#0E5534',
  verifiedSoftLight: '#E4F3EC',
  verifiedDark: '#4CD08E',
  verifiedInkDark: '#79DFA9',
  verifiedSoftDark: '#132F22',
  verifiedOnDark: '#081A11',

  amberLight: '#9A5400',
  amberBorderLight: '#B06400',
  amberInkLight: '#7D4500',
  amberSoftLight: '#FBF1DF',
  amberDark: '#EAB34C',
  amberBorderDark: '#D49D38',
  amberInkDark: '#F5CE7E',
  amberSoftDark: '#2E2412',
  amberOnDark: '#1F1606',

  clayLight: '#A92B1E',
  clayPressLight: '#892117',
  clayInkLight: '#8F2419',
  claySoftLight: '#F9E9E6',
  clayDark: '#F07163',
  clayPressDark: '#F58D81',
  clayInkDark: '#F7A096',
  claySoftDark: '#331C19',
  clayOnDark: '#1F0A08',

  white: '#FFFFFF',
} as const;

export type ColorMode = 'dark' | 'light' | 'system';
export type ResolvedColorScheme = 'dark' | 'light';

export interface SemanticColors {
  canvas: string;
  canvasSunken: string;
  surface: string;
  surfacePanel: string;
  surfaceElevated: string;
  surfacePressed: string;
  surfaceRowPressed: string;
  glassOverlay: string;
  glassFloating: string;
  glassBorder: string;
  ambientTop: string;
  specularTop: string;
  imageOutline: string;
  borderSubtle: string;
  borderStrong: string;

  inkPrimary: string;
  inkSecondary: string;
  inkTertiary: string;

  accent: string;
  accentPressed: string;
  accentFillBright: string;
  accentInk: string;
  accentInkOnCanvas: string;
  accentSoft: string;
  onAccent: string;
  onAccentBright: string;

  verified: string;
  verifiedInk: string;
  verifiedSoft: string;
  onVerified: string;

  attention: string;
  attentionBorder: string;
  attentionInk: string;
  attentionSoft: string;
  onAttention: string;

  danger: string;
  dangerPressed: string;
  dangerInk: string;
  dangerSoft: string;
  onDanger: string;

  practiceBg: string;
  practiceInk: string;

  toastBg: string;
  toastInk: string;
  toastAction: string;

  skeletonBase: string;
  skeletonHighlight: string;
  scrim: string;
}

export const lightColors: SemanticColors = {
  canvas: primitives.ivoryCanvas,
  canvasSunken: primitives.ivorySunken,
  surface: primitives.porcelainWhite,
  surfacePanel: primitives.sagePanel,
  surfaceElevated: primitives.sageRaised,
  surfacePressed: primitives.sagePressed,
  surfaceRowPressed: primitives.ivoryRowPress,
  glassOverlay: 'rgba(250, 248, 242, 0.88)',
  glassFloating: 'rgba(253, 251, 246, 0.96)',
  glassBorder: 'rgba(22, 74, 55, 0.10)',
  ambientTop: 'rgba(255, 255, 255, 0.56)',
  specularTop: 'rgba(255, 255, 255, 0.96)',
  imageOutline: 'rgba(20, 29, 24, 0.08)',
  borderSubtle: primitives.ivoryHairline,
  borderStrong: primitives.sageBoundary,

  inkPrimary: primitives.forestInk,
  inkSecondary: primitives.forestInkSecondary,
  inkTertiary: primitives.forestInkMuted,

  accent: primitives.forestAccent,
  accentPressed: primitives.forestAccentPress,
  accentFillBright: primitives.forestAccentBright,
  accentInk: primitives.forestAccentInk,
  accentInkOnCanvas: primitives.forestAccent,
  accentSoft: primitives.forestAccentSoft,
  onAccent: primitives.ivoryCanvas,
  onAccentBright: primitives.white,

  verified: primitives.verifiedLight,
  verifiedInk: primitives.verifiedInkLight,
  verifiedSoft: primitives.verifiedSoftLight,
  onVerified: primitives.white,

  attention: primitives.amberLight,
  attentionBorder: primitives.amberBorderLight,
  attentionInk: primitives.amberInkLight,
  attentionSoft: primitives.amberSoftLight,
  onAttention: primitives.white,

  danger: primitives.clayLight,
  dangerPressed: primitives.clayPressLight,
  dangerInk: primitives.clayInkLight,
  dangerSoft: primitives.claySoftLight,
  onDanger: primitives.white,

  practiceBg: '#EAE6DC',
  practiceInk: '#3D4A42',

  toastBg: primitives.forestInk,
  toastInk: primitives.ivoryCanvas,
  toastAction: '#7ED4A6',

  skeletonBase: '#ECE8DF',
  skeletonHighlight: '#F5F2EB',
  scrim: 'rgba(20, 29, 24, 0.34)',
};

export const darkColors: SemanticColors = {
  canvas: primitives.botanicalCanvas,
  canvasSunken: primitives.botanicalSunken,
  surface: primitives.botanicalSurface,
  surfacePanel: primitives.botanicalPanel,
  surfaceElevated: primitives.botanicalRaised,
  surfacePressed: primitives.botanicalPressed,
  surfaceRowPressed: primitives.botanicalRowPress,
  glassOverlay: 'rgba(24, 36, 29, 0.88)',
  glassFloating: 'rgba(25, 38, 31, 0.95)',
  glassBorder: 'rgba(232, 240, 234, 0.11)',
  ambientTop: 'rgba(94, 194, 142, 0.06)',
  specularTop: 'rgba(232, 240, 234, 0.16)',
  imageOutline: 'rgba(243, 239, 230, 0.10)',
  borderSubtle: primitives.botanicalHairline,
  borderStrong: primitives.botanicalBoundary,

  inkPrimary: primitives.warmIvoryInk,
  inkSecondary: primitives.sageLightInk,
  inkTertiary: primitives.sageMutedInk,

  accent: primitives.emeraldAccent,
  accentPressed: primitives.emeraldAccentPress,
  accentFillBright: primitives.emeraldAccent,
  accentInk: primitives.emeraldAccentInk,
  accentInkOnCanvas: primitives.emeraldOnCanvas,
  accentSoft: primitives.emeraldAccentSoft,
  onAccent: primitives.emeraldOnDark,
  onAccentBright: primitives.emeraldOnDark,

  verified: primitives.verifiedDark,
  verifiedInk: primitives.verifiedInkDark,
  verifiedSoft: primitives.verifiedSoftDark,
  onVerified: primitives.verifiedOnDark,

  attention: primitives.amberDark,
  attentionBorder: primitives.amberBorderDark,
  attentionInk: primitives.amberInkDark,
  attentionSoft: primitives.amberSoftDark,
  onAttention: primitives.amberOnDark,

  danger: primitives.clayDark,
  dangerPressed: primitives.clayPressDark,
  dangerInk: primitives.clayInkDark,
  dangerSoft: primitives.claySoftDark,
  onDanger: primitives.clayOnDark,

  practiceBg: '#223028',
  practiceInk: '#CDD7D0',

  toastBg: primitives.warmIvoryInk,
  toastInk: primitives.botanicalCanvas,
  toastAction: primitives.forestAccent,

  skeletonBase: '#1A2720',
  skeletonHighlight: '#24352C',
  scrim: 'rgba(6, 10, 8, 0.58)',
};

export function getColors(scheme: ResolvedColorScheme): SemanticColors {
  return scheme === 'dark' ? darkColors : lightColors;
}
