import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../state/providers.dart';
import '../ui/theme.dart' show NrPalette;
import 'native_bridge.dart';
import 'run_notice.dart';

/// The theme of the last start, which Android hands over before the saved
/// settings are read. Morning Blue, light, when it knows none.
NativeLook startLook(List<String> arguments) {
  for (final argument in arguments) {
    if (!argument.startsWith('--look=')) continue;
    final parts = argument.substring(7).split('-');
    final palette = NrPalette.values.asNameMap()[parts.first];
    if (palette == null || parts.length != 2) break;
    return NativeLook.of(
      palette,
      parts.last == 'dark' ? Brightness.dark : Brightness.light,
    );
  }
  return NativeLook.of(NrPalette.blue, Brightness.light);
}

/// The theme the app started in. A page that must show before the settings are
/// read uses these colours, so it does not flash.
final startLookProvider = Provider<NativeLook>((ref) => startLook(const []));

/// Keeps the splash until the settings are read, so the first thing drawn is
/// the real page in the chosen theme. A phone that is slow at it does not wait
/// longer than [limit].
Future<void> holdFirstFrame(
  WidgetsBinding binding,
  Future<void> ready, {
  Duration limit = const Duration(seconds: 2),
}) async {
  binding.deferFirstFrame();
  try {
    await ready.timeout(limit);
  } catch (_) {
    // The app has its own page for settings that cannot be read.
  }
  // One pass to build with the settings before anything is shown.
  await binding.endOfFrame;
  binding.allowFirstFrame();
}

/// Everything that follows the app from its start. Call once, from main.
void startNative(ProviderContainer container) {
  final bridge = container.read(nativeBridgeProvider);
  container.listen(
    // Before the settings are read nothing is known, and nothing is told.
    settingsProvider.select((s) {
      final settings = s.value;
      return settings == null
          ? null
          : NativeLook.of(
              settings.palette,
              settings.themeMode == ThemeMode.dark
                  ? Brightness.dark
                  : Brightness.light,
            );
    }),
    (_, look) {
      if (look != null) unawaited(bridge.setLook(look));
    },
    fireImmediately: true,
  );
  container.listen(runNoticeProvider, (_, _) {});
}
