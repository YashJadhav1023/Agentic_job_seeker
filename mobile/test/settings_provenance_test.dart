import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _FakeSettingsStore implements SettingsStore {
  @override
  Future<ServerSettings> load() async => ServerSettings(
    baseUrl: 'https://example.invalid',
    token: 't' * 40,
  );

  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  testWidgets('SettingsScreen displays app build and server commit', (
    tester,
  ) async {
    final client = ApiClient(
      baseUrl: 'https://example.invalid',
      token: 't' * 40,
      httpClient: MockClient((req) async {
        if (req.url.path == '/health') {
          return http.Response(
            jsonEncode({
              'ok': true,
              'version': '1.0.0',
              'tools': 10,
              'commit': 'abc123def456',
            }),
            200,
          );
        }
        if (req.url.path == '/api/v1/tools/hub_status') {
          return http.Response(
            jsonEncode({'tool': 'hub_status', 'is_error': false, 'result': {}}),
            200,
          );
        }
        return http.Response('{}', 200);
      }),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(_FakeSettingsStore()),
          clientProvider.overrideWithValue(client),
        ],
        child: const MaterialApp(home: SettingsScreen()),
      ),
    );

    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.textContaining('Server commit:'),
      300,
      scrollable: find.byType(Scrollable).first,
    );

    expect(find.text('App build: local (local)'), findsOneWidget);
    expect(find.text('Server commit: abc123def456'), findsOneWidget);
  });
}
