import { router } from 'expo-router';
import React from 'react';

import { asHref, ScreenScroll, StateView } from '@/components';
import { useStoreSelector } from '@/state';

export default function NotFoundScreen() {
  const paired = useStoreSelector((s) => s.paired);
  const destination = asHref(paired ? '/(tabs)/home' : '/(auth)/pair');

  // ScreenScroll renders the pinned StatusBarScrim above scrolled content.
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
