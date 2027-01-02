import * as FileSystem from 'expo-file-system';
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useColorScheme } from 'react-native';

import {
  getColors,
  type ColorMode,
  type ResolvedColorScheme,
  type SemanticColors,
} from './colors';

const THEME_PREF_FILE = FileSystem.documentDirectory ? `${FileSystem.documentDirectory}theme-pref.json` : null;

function isColorMode(value: unknown): value is ColorMode {
  return value === 'light' || value === 'dark' || value === 'system';
}

async function readSavedColorMode(): Promise<ColorMode | null> {
  if (!THEME_PREF_FILE) return null;
  try {
    const info = await FileSystem.getInfoAsync(THEME_PREF_FILE);
    if (!info.exists) return null;
    const raw = await FileSystem.readAsStringAsync(THEME_PREF_FILE);
    const parsed = JSON.parse(raw) as { colorMode?: unknown };
    return isColorMode(parsed?.colorMode) ? parsed.colorMode : null;
  } catch {
    return null;
  }
}

async function writeSavedColorMode(mode: ColorMode): Promise<void> {
  if (!THEME_PREF_FILE) return;
  try {
    await FileSystem.writeAsStringAsync(THEME_PREF_FILE, JSON.stringify({ colorMode: mode }));
  } catch {
    // Non-fatal: preference stays in memory for this session.
  }
}

export interface ThemeContextValue {
  colorMode: ColorMode;
  resolvedScheme: ResolvedColorScheme;
  colors: SemanticColors;
  isDark: boolean;
  fontsLoaded: boolean;
  setColorMode: (mode: ColorMode) => void;
  toggleColorMode: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export interface ThemeProviderProps {
  children: React.ReactNode;
  initialMode?: ColorMode;
  fontsLoaded?: boolean;
}

export function ThemeProvider({
  children,
  initialMode = 'light',
  fontsLoaded = false,
}: ThemeProviderProps) {
  const systemScheme = useColorScheme();
  // Warm Ivory & Deep Forest Green light mode is the default unless user switches explicitly
  const [colorMode, setColorModeState] = useState<ColorMode>(initialMode);
  const userChangedRef = useRef(false);

  useEffect(() => {
    let active = true;
    void readSavedColorMode().then((saved) => {
      if (active && saved && !userChangedRef.current) {
        setColorModeState(saved);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const setColorMode = useCallback((mode: ColorMode) => {
    userChangedRef.current = true;
    setColorModeState(mode);
    void writeSavedColorMode(mode);
  }, []);

  const resolvedScheme: ResolvedColorScheme = useMemo(() => {
    if (colorMode === 'system') {
      return systemScheme === 'light' ? 'light' : 'dark';
    }
    return colorMode;
  }, [colorMode, systemScheme]);

  const colors = useMemo(() => getColors(resolvedScheme), [resolvedScheme]);

  const toggleColorMode = useCallback(() => {
    userChangedRef.current = true;
    setColorModeState((prev) => {
      const current = prev === 'system' ? (systemScheme === 'light' ? 'light' : 'dark') : prev;
      const next: ColorMode = current === 'dark' ? 'light' : 'dark';
      void writeSavedColorMode(next);
      return next;
    });
  }, [systemScheme]);

  const value = useMemo<ThemeContextValue>(
    () => ({
      colorMode,
      resolvedScheme,
      colors,
      isDark: resolvedScheme === 'dark',
      fontsLoaded,
      setColorMode,
      toggleColorMode,
    }),
    [colorMode, resolvedScheme, colors, fontsLoaded, setColorMode, toggleColorMode]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return ctx;
}

export function useThemeColors(): SemanticColors {
  return useTheme().colors;
}
