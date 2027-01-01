import 'dart:async';

import 'package:agentic_job_seeker/native/fake_native_bridge.dart';
import 'package:agentic_job_seeker/native/native_bridge.dart';
import 'package:agentic_job_seeker/native/native_start.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

class _Store implements SettingsStore {
  _Store(this.loaded);
  final Future<ServerSettings> loaded;
  @override
  Future<ServerSettings> load() => loaded;
  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  test('the look of the last start is read from the arguments', () {
    final plum = startLook(const ['--other', '--look=plum-dark']);
    expect(plum.palette, NrPalette.plum);
    expect(plum.dark, isTrue);
    expect(
      plum.ground,
      NrColors.forTheme(NrPalette.plum, Brightness.dark).ground,
    );
    for (final wrong in [
      const <String>[],
      const ['--look='],
      const ['--look=teal-dark'],
      const ['--look=plum'],
    ]) {
      expect(startLook(wrong), NativeLook.of(NrPalette.blue, Brightness.light));
    }
  });

  testWidgets('Android hears the saved theme, and never a guess', (t) async {
    final phone = FakeNativeBridge();
    final saved = Completer<ServerSettings>();
    final container = ProviderContainer(
      overrides: [
        nativeBridgeProvider.overrideWithValue(phone),
        settingsStoreProvider.overrideWithValue(_Store(saved.future)),
      ],
    );
    addTearDown(container.dispose);
    startNative(container);
    await t.pump();
    expect(phone.looks, isEmpty);
    saved.complete(const ServerSettings(themeMode: ThemeMode.dark));
    await container.read(settingsProvider.future);
    await container.pump();
    final dark = NativeLook.of(NrPalette.blue, Brightness.dark);
    expect(phone.looks, [dark]);
    container.read(paletteProvider.notifier).setPalette(NrPalette.plum);
    await t.pump();
    await container.pump();
    expect(phone.looks.last, NativeLook.of(NrPalette.plum, Brightness.dark));
    expect(phone.looks, hasLength(2));
  });

  for (final (name, slow) in [
    ('the splash stays until the settings are read', false),
    ('a phone that is slow does not wait for ever', true),
  ]) {
    testWidgets(name, (t) async {
      final ready = Completer<void>();
      var released = false;
      unawaited(
        holdFirstFrame(t.binding, ready.future).then((_) => released = true),
      );
      await t.pumpWidget(const SizedBox());
      await t.pump(const Duration(milliseconds: 1900));
      expect(released, isFalse);
      if (slow) {
        await t.pump(const Duration(milliseconds: 200));
      } else {
        ready.complete();
      }
      await t.pump();
      await t.pump();
      expect(released, isTrue);
      expect(t.binding.sendFramesToEngine, isTrue);
    });
  }

  testWidgets('settings that cannot be read still open the app', (t) async {
    final ready = Future<void>.error(StateError('locked'));
    var released = false;
    unawaited(holdFirstFrame(t.binding, ready).then((_) => released = true));
    await t.pumpWidget(const SizedBox());
    await t.pump();
    await t.pump();
    expect(released, isTrue);
  });

  testWidgets('back belongs to the app on every page but Home', (t) async {
    // With predictive back Android only asks the app when it was told to.
    bool? app;
    t.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'SystemNavigator.setFrameworkHandlesBack') {
          app = call.arguments as bool;
        }
        return null;
      },
    );
    addTearDown(
      () => t.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    final router = buildRouter();
    addTearDown(router.dispose);
    await t.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(
            _Store(Future.value(const ServerSettings())),
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    Future<void> settle() async {
      for (var i = 0; i < 6; i++) {
        await t.pump(const Duration(milliseconds: 200));
      }
    }

    // Flutter tells Android nothing before the app is on the screen.
    t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await settle();
    expect(app, isNot(isTrue), reason: 'Home leaves the app');
    for (final tab in ['/search', '/jobs', '/runs', '/menu', '/documents']) {
      router.go(tab);
      await settle();
      expect(app, isTrue, reason: tab);
      router.go('/');
      await settle();
      expect(app, isFalse, reason: 'Home after $tab');
    }
    unawaited(router.push('/settings'));
    await settle();
    expect(app, isTrue, reason: 'a page over Home');
    await t.binding.handlePopRoute();
    await settle();
    expect(app, isFalse, reason: 'back on Home');
    expect(GoRouter.of(t.element(find.byType(Scaffold).first)), router);
    await t.pumpWidget(const SizedBox());
    await t.pump(const Duration(seconds: 20));
  }, variant: TargetPlatformVariant.only(TargetPlatform.android));
}
