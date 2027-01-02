import { router } from 'expo-router';
import React from 'react';

import { asHref, ScreenScroll, StateView } from '@/components';
import { useAppStore } from '@/state';

export default function NotFoundScreen() {
  const { paired } = useAppStore();
  const destination = asHref(paired ? '/(tabs)/home' : '/(auth)/pair');


  return (
    <ScreenScroll>
      <StateView
        state="empty"
        title="This screen does not exist"
        message="The link may be old. Your data is unchanged."
        actionLabel={paired ? 'Go to Home' : 'Pair a server'}
        onAction={() => router.replace(destination)}
      />
    </ScreenScroll>
  );
}
