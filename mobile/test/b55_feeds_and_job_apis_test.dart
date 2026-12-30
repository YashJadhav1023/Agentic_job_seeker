import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'screen_regressions_test.dart' show openBoards;

class _MemStore extends SettingsStore {
  @override
  Future<ServerSettings> load() async => ServerSettings(
    baseUrl: 'https://jobs.example.com',
    token: 't' * 40,
    fcmPermissionPrompted: true,
    themeMode: ThemeMode.light,
  );

  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  testWidgets('Search boards shows Free Feeds chip and updated API note', (
    tester,
  ) async {
    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 't' * 40,
      httpClient: MockClient(
        (_) async => http.Response(jsonEncode({'result': {}}), 200),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(_MemStore()),
          clientProvider.overrideWithValue(client),
          statusProvider.overrideWith(
            (ref) async => {
              'locations': ['London, UK', 'Remote'],
              'keywords': ['Marketing Manager'],
              'credentials': {},
            },
          ),
        ],
        child: const MaterialApp(home: GlobalSearchScreen()),
      ),
    );
    await tester.pumpAndSettle();
    await openBoards(tester);
    expect(find.text('Free Feeds'), findsOneWidget);
    expect(find.textContaining('often block the server'), findsNothing);
    expect(find.textContaining('OpenWeb Ninja'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'Settings shows OpenWeb Ninja and SerpApi key tiles with cooldown',
    (tester) async {
      tester.view.physicalSize = const Size(800, 2000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient(
          (_) async => http.Response(jsonEncode({'result': {}}), 200),
        ),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_MemStore()),
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith(
              (ref) async => {
                'credentials': {
                  'openwebninja_api_key': true,
                  'serpapi_api_key': false,
                },
                'key_cooldowns': {
                  'openwebninja': 'openwebninja credits exhausted',
                },
                'key_env_overrides': {},
                'llm': {
                  'provider': 'openai',
                  'display_provider': 'gemini',
                  'model': 'gemini-3.5-flash-lite',
                  'ready': true,
                },
                'resume': {'exists': true},
                'scheduler': {'alarms': []},
              },
            ),
          ],
          child: const MaterialApp(home: SettingsScreen()),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-advanced-ai')));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('settings-openwebninja-key')),
        findsOneWidget,
      );
      expect(
        find.byKey(const ValueKey('settings-serpapi-key')),
        findsOneWidget,
      );
      expect(find.text('OpenWeb Ninja API key'), findsOneWidget);
      expect(find.text('SerpApi API key'), findsOneWidget);
      expect(find.text('Smart assistant: Gemini'), findsOneWidget);
      expect(
        find.textContaining('openwebninja credits exhausted'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );
}
