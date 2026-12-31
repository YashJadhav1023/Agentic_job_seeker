// What the emulator showed when the owner connects for the first time.
import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Store implements SettingsStore {
  ServerSettings current = const ServerSettings();
  @override
  Future<ServerSettings> load() async => current;
  @override
  Future<void> save(ServerSettings s) async => current = s;
}

Future<_Store> _connect(
  WidgetTester tester,
  Future<http.Response> Function(http.Request) answer,
) async {
  final store = _Store();
  tester.view.physicalSize = const Size(1170, 2532);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        settingsStoreProvider.overrideWithValue(store),
        httpClientProvider.overrideWithValue(MockClient(answer)),
      ],
      child: MaterialApp(
        theme: AppTheme.lightTheme,
        home: const Scaffold(body: SettingsScreen()),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 300));
  await tester.enterText(
    find.byKey(const ValueKey('server-url-field')),
    'https://jobs.example.com',
  );
  await tester.enterText(find.byType(TextField).at(1), 'x' * 40);
  expect(tester.testTextInput.isVisible, isTrue);
  await tester.tap(find.text('Test and connect'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  return store;
}

void main() {
  testWidgets('a good address and code connect without an error', (t) async {
    final store = await _connect(
      t,
      (r) async => http.Response(
        jsonEncode({
          'ok': true,
          'version': '6.4.0',
          'tools': <Object>[],
          'result': <String, Object>{},
          'tool': 'hub_status',
          'runs': <Object>[],
        }),
        200,
      ),
    );
    expect(t.takeException(), isNull);
    expect(find.textContaining('Connected to server v6.4.0'), findsOneWidget);
    expect(find.text('Technical details'), findsNothing);
    expect(store.current.baseUrl, 'https://jobs.example.com');
    expect(
      t.testTextInput.isVisible,
      isFalse,
      reason: 'the keyboard hides the result below the button',
    );
  });

  testWidgets('a refused code is said in plain words', (t) async {
    await _connect(
      t,
      (r) async => r.url.path == '/health'
          ? http.Response('{"ok":true}', 200)
          : http.Response('{"detail":"invalid token"}', 401),
    );
    expect(find.textContaining('did not accept this access code'), findsOne);
    expect(find.textContaining('invalid token'), findsNothing);
    await t.ensureVisible(find.text('Technical details'));
    await t.pump();
    await t.tap(find.text('Technical details'));
    await t.pump();
    expect(find.textContaining('invalid token'), findsOne);
  });

  testWidgets('a server out of reach shows no code words', (t) async {
    await _connect(
      t,
      (r) async => throw const SocketException('Connection refused'),
    );
    expect(find.textContaining('Could not reach jobs.example.com'), findsOne);
    expect(find.textContaining('SocketException'), findsNothing);
    await t.ensureVisible(find.text('Technical details'));
    await t.pump();
    await t.tap(find.text('Technical details'));
    await t.pump();
    expect(find.textContaining('SocketException'), findsOne);
  });

  test('Android draws no focus frame of its own around the app', () {
    for (final folder in ['values', 'values-night']) {
      final styles = File('android/app/src/main/res/$folder/styles.xml')
          .readAsStringSync();
      expect(
        styles.substring(styles.indexOf('name="NormalTheme"')),
        contains('defaultFocusHighlightEnabled">false<'),
      );
    }
  });
}
