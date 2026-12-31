import 'dart:async';

import 'package:agentic_job_seeker/ui/widgets/direct_update.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Future<void> _now() async {}

void main() {
  const bridge = MethodChannel('nextrole/updates');
  late List<String> calls;
  late Map<String, Object> release;
  String? failure;
  bool needsPermission = false;

  setUp(() {
    calls = [];
    failure = null;
    needsPermission = false;
    release = {
      'installed': 20,
      'code': 21,
      'name': '1.0.0',
      'notes': 'A safer update',
      'bytes': 60470847,
    };
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(bridge, (call) async {
          calls.add(call.method);
          if (failure == call.method) {
            throw PlatformException(
              code: 'untrusted',
              message: 'do not show internal trace',
            );
          }
          if (call.method == 'check') return release;
          if (call.method == 'install') {
            return needsPermission ? 'permission' : 'opened';
          }
          return null;
        });
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(bridge, null);
  });

  Future<void> show(WidgetTester t, {bool settings = false}) async {
    Future<void> ready() async {}
    await t.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: SizedBox(
                width: 292,
                child: DirectUpdatePanel(
                  settings: settings,
                  afterFirstFrame: ready,
                ),
              ),
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
  }

  Future<void> tap(WidgetTester t, String title) async {
    await t.tap(find.text(title));
    await t.pumpAndSettle();
  }

  testWidgets('build number decides, never download without a tap', (t) async {
    await show(t);
    // The build and its notes open with the row.
    await tap(t, 'New version ready');
    expect(find.textContaining('Build 21'), findsOneWidget);
    expect(find.text('A safer update'), findsOneWidget);
    expect(calls, ['check']);
    await tap(t, 'Download');
    expect(calls, ['check', 'download']);
    await tap(t, 'Install update');
    expect(calls.last, 'install');
    expect(t.takeException(), isNull);
  });

  testWidgets(
    'a delayed Home check cannot block Settings or overwrite a newer result',
    (t) async {
      final waiting = Completer<Object?>();
      var count = 0;
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(bridge, (call) async {
            if (count++ == 0) return waiting.future;
            return {...release, 'code': 20};
          });
      await t.pumpWidget(
        const ProviderScope(
          child: MaterialApp(
            home: Scaffold(
              body: Column(
                children: [
                  DirectUpdatePanel(afterFirstFrame: _now),
                  DirectUpdatePanel(settings: true),
                ],
              ),
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.byType(LinearProgressIndicator), findsNothing);
      await tap(t, 'Check for updates');
      waiting.complete(release);
      await t.pumpAndSettle();
      expect(find.textContaining('up to date'), findsOneWidget);
      expect(find.text('Download'), findsNothing);
    },
  );

  for (final code in [19, 20]) {
    testWidgets('no home banner for build $code', (t) async {
      release['code'] = code;
      await show(t);
      expect(find.text('Download'), findsNothing);
      expect(find.byKey(const ValueKey('direct-update')), findsNothing);
      expect(calls, ['check']);
    });
  }

  testWidgets('settings checks explicitly and reports installed build', (
    t,
  ) async {
    release['code'] = 20;
    await show(t, settings: true);
    await tap(t, 'Check for updates');
    expect(find.textContaining('up to date'), findsOneWidget);
    expect(find.text('Download'), findsNothing);
  });

  testWidgets(
    'untrusted manifest does not enable download or expose internals',
    (t) async {
      failure = 'check';
      await show(t, settings: true);
      await tap(t, 'Check for updates');
      expect(find.textContaining('verification failed'), findsOneWidget);
      expect(find.textContaining('internal trace'), findsNothing);
      expect(find.text('Download'), findsNothing);
    },
  );

  testWidgets('failed verification cannot open installer', (t) async {
    failure = 'download';
    await show(t);
    await tap(t, 'Download');
    expect(find.text('Install update'), findsNothing);
    expect(calls, ['check', 'download']);
  });

  testWidgets('permission requires explicit owner action, then retry', (
    t,
  ) async {
    needsPermission = true;
    await show(t);
    await tap(t, 'Download');
    await tap(t, 'Install update');
    expect(calls.last, 'install');
    expect(find.textContaining('Allow from this source'), findsOneWidget);
    await tap(t, 'Open Android settings');
    expect(calls.last, 'permission');
    needsPermission = false;
    await tap(t, 'Install update');
    expect(calls.last, 'install');
    expect(find.textContaining('Allow from this source'), findsNothing);
    expect(t.takeException(), isNull);
  });

  for (final code in ['settings', 'installer']) {
    testWidgets(
      '$code error preserves ready release state and Install button',
      (t) async {
        await show(t);
        await tap(t, 'Download');
        final action = code == 'settings' ? 'permission' : 'install';
        if (code == 'settings') {
          needsPermission = true;
          await tap(t, 'Install update');
        }
        t.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          const MethodChannel('nextrole/updates'),
          (call) async {
            calls.add(call.method);
            if (call.method == action) {
              throw PlatformException(code: code);
            }
            return null;
          },
        );
        await tap(
          t,
          code == 'settings' ? 'Open Android settings' : 'Install update',
        );
        expect(find.text('Install update'), findsOneWidget);
        expect(
          find.textContaining(
            code == 'settings'
                ? 'Install unknown apps'
                : 'could not open the installer',
          ),
          findsOneWidget,
        );
        expect(t.takeException(), isNull);
      },
    );
  }

  Widget host(Widget panel) => ProviderScope(
    child: MaterialApp(home: Scaffold(body: panel)),
  );

  testWidgets('silent check waits for the first rasterized frame', (t) async {
    final gate = Completer<void>();
    await t.pumpWidget(
      host(DirectUpdatePanel(afterFirstFrame: () => gate.future)),
    );
    await t.pumpAndSettle();
    expect(calls, isEmpty);
    gate.complete();
    await t.pumpAndSettle();
    expect(calls, ['check']);
  });

  testWidgets('unmounting before first frame prevents the silent check', (
    t,
  ) async {
    final gate = Completer<void>();
    await t.pumpWidget(
      host(DirectUpdatePanel(afterFirstFrame: () => gate.future)),
    );
    await t.pumpWidget(host(const SizedBox()));
    gate.complete();
    await t.pumpAndSettle();
    expect(calls, isEmpty);
  });

  testWidgets('a failing frame wait is ignored', (t) async {
    await t.pumpWidget(
      host(DirectUpdatePanel(afterFirstFrame: () => Future.error('boom'))),
    );
    await t.pumpAndSettle();
    expect(calls, isEmpty);
    expect(t.takeException(), isNull);
  });

  testWidgets('manual settings check does not wait for rasterization', (
    t,
  ) async {
    await t.pumpWidget(
      host(
        DirectUpdatePanel(
          settings: true,
          afterFirstFrame: () => Completer<void>().future,
        ),
      ),
    );
    await t.pumpAndSettle();
    await tap(t, 'Check for updates');
    expect(calls, ['check']);
  });
}
