import { Redirect } from 'expo-router';
import React from 'react';

import { asHref } from '@/components';
import { useAppStore } from '@/state';

export default function Index() {
  const { paired, booting } = useAppStore();
  if (booting) return null;
  return <Redirect href={asHref(paired ? '/(tabs)/home' : '/(auth)/pair')} />;
}
