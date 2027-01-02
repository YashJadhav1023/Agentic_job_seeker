import { Stack } from 'expo-router';
import React from 'react';

import { useThemeColors } from '@/theme';

export const unstable_settings = { initialRouteName: 'index' };

export default function RunsTabLayout() {
  const colors = useThemeColors();
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }} />;
}
