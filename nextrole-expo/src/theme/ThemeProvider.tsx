import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { useColorScheme } from 'react-native';

import {
  getColors,
  type ColorMode,
  type ResolvedColorScheme,
  type SemanticColors,
} from './colors';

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
  const [colorMode, setColorMode] = useState<ColorMode>(initialMode);

  const resolvedScheme: ResolvedColorScheme = useMemo(() => {
    if (colorMode === 'system') {
      return systemScheme === 'light' ? 'light' : 'dark';
    }
    return colorMode;
  }, [colorMode, systemScheme]);

  const colors = useMemo(() => getColors(resolvedScheme), [resolvedScheme]);

  const toggleColorMode = useCallback(() => {
    setColorMode((prev) => {
      const current = prev === 'system' ? (systemScheme === 'light' ? 'light' : 'dark') : prev;
      return current === 'dark' ? 'light' : 'dark';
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
    [colorMode, resolvedScheme, colors, fontsLoaded, toggleColorMode]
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
