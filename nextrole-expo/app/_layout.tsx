import { BottomSheetModalProvider } from '@gorhom/bottom-sheet';
// Subpath imports keep Metro from bundling the italic and heavy TTFs.
import { JetBrainsMono_400Regular } from '@expo-google-fonts/jetbrains-mono/400Regular';
import { JetBrainsMono_500Medium } from '@expo-google-fonts/jetbrains-mono/500Medium';
import { SourceSans3_400Regular } from '@expo-google-fonts/source-sans-3/400Regular';
import { SourceSans3_500Medium } from '@expo-google-fonts/source-sans-3/500Medium';
import { SourceSans3_600SemiBold } from '@expo-google-fonts/source-sans-3/600SemiBold';
import { SourceSans3_700Bold } from '@expo-google-fonts/source-sans-3/700Bold';
import { useFonts } from 'expo-font';
import * as Notifications from 'expo-notifications';
import { router, Stack, useNavigationContainerRef, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import React, { useEffect, useRef } from 'react';
import { StyleSheet } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { KeyboardProvider } from 'react-native-keyboard-controller';
import { useReducedMotion } from 'react-native-reanimated';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import {
  asHref,
  CommandPalette,
  HairlineReceiptSheet,
  LiveActivityPill,
  RecessedSheetRoot,
  UndoToastHost,
} from '@/components';
import { configureForegroundNotifications, pushDataOf, routeForPush } from '@/notifications';
import { AppMockStoreProvider, shallowEqual, useStoreSelector } from '@/state';
import { ThemeProvider, useTheme } from '@/theme';

configureForegroundNotifications();

/** Opens the screen for a tapped push, including the tap that cold-started the app. Navigation only. */
function usePushRouting() {
  const { booting, showUndoToast } = useStoreSelector(
    (s) => ({ booting: s.booting, showUndoToast: s.showUndoToast }),
    shallowEqual
  );
  const navRef = useNavigationContainerRef();
  const handled = useRef(new Set<string>());
  const toast = useRef(showUndoToast);
  toast.current = showUndoToast;

  useEffect(() => {
    if (booting) return;
    let alive = true;
    const open = (response: Notifications.NotificationResponse | null) => {
      if (!alive || !response || !navRef.isReady()) return;
      const id = response.notification.request.identifier;
      if (handled.current.has(id)) return;
      handled.current.add(id);
      const route = routeForPush(pushDataOf(response.notification));
      if (route) router.push(asHref(route));
      else toast.current({ message: 'Test notification received.', actionLabel: 'OK', onUndo: () => {} });
    };
    const timer = setTimeout(() => {
      Notifications.getLastNotificationResponseAsync().then(open).catch(() => {});
    }, 300);
    const sub = Notifications.addNotificationResponseReceivedListener(open);
    return () => {
      alive = false;
      clearTimeout(timer);
      sub.remove();
    };
  }, [booting, navRef]);
}

/** An unpaired phone sees only the pair screen, however it arrived. */
function useRequirePairing() {
  const { booting, paired } = useStoreSelector(
    (s) => ({ booting: s.booting, paired: s.paired }),
    shallowEqual
  );
  const navRef = useNavigationContainerRef();
  const first = (useSegments() as string[])[0];

  useEffect(() => {
    if (booting || paired || !first || first === '(auth)') return;
    if (navRef.isReady()) {
      router.replace(asHref('/(auth)/pair'));
      return;
    }
    const timer = setTimeout(() => {
      if (navRef.isReady()) router.replace(asHref('/(auth)/pair'));
    }, 200);
    return () => clearTimeout(timer);
  }, [booting, paired, first, navRef]);
}

export default function RootLayout() {
  // Text renders in system fonts until these resolve, and stays there if loading fails.
  const [fontsLoaded] = useFonts({
    SourceSans3_400Regular,
    SourceSans3_500Medium,
    SourceSans3_600SemiBold,
    SourceSans3_700Bold,
    JetBrainsMono_400Regular,
    JetBrainsMono_500Medium,
  });

  return (
    <GestureHandlerRootView style={styles.fill}>
      <SafeAreaProvider>
        <KeyboardProvider statusBarTranslucent navigationBarTranslucent>
          <ThemeProvider fontsLoaded={fontsLoaded}>
            <AppMockStoreProvider>
              <BottomSheetModalProvider>
                <AppShell />
              </BottomSheetModalProvider>
            </AppMockStoreProvider>
          </ThemeProvider>
        </KeyboardProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

function AppShell() {
  const { colors, isDark } = useTheme();
  const reduceMotion = useReducedMotion();
  usePushRouting();
  useRequirePairing();

  return (
    <>
      <StatusBar style={isDark ? 'light' : 'dark'} translucent backgroundColor="transparent" />
      <RecessedSheetRoot
        overlay={
          <>
            <LiveActivityPill />
            <UndoToastHost />
            <HairlineReceiptSheet />
            <CommandPalette />
          </>
        }
      >
        <Stack
          screenOptions={{
            headerShown: false,
            contentStyle: { backgroundColor: colors.canvas },
            animation: reduceMotion ? 'fade' : 'default',
          }}
        >
          <Stack.Screen name="(auth)" />
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="+not-found" />
        </Stack>
      </RecessedSheetRoot>
    </>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
});
