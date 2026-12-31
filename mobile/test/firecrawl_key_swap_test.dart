import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

Widget _wrapSettings(dynamic client) => ProviderScope(
  overrides: [clientProvider.overrideWithValue(client)],
  child: MaterialApp(theme: AppTheme.darkTheme, home: const SettingsScreen()),
);

Map<String, dynamic> _statusPayload({
  bool firecrawlSaved = true,
  bool jinaSaved = false,
  Map<String, dynamic> cooldowns = const {},
  Map<String, dynamic> envOverrides = const {},
}) => {
  'tool': 'hub_status',
  'is_error': false,
  'result': {
    'credentials': {
      'gmail_app_password': true,
      'gmail_user': 'owner@example.test',
      'firecrawl_api_key': firecrawlSaved,
      'jina_api_key': jinaSaved,
    },
    'key_cooldowns': cooldowns,
    'key_env_overrides': envOverrides,
    'login_sessions_saved': {
      'linkedin': true,
      'naukri': false,
      'indeed': false,
    },
    'resume': {'exists': false},
    'llm': {'provider': 'groq', 'ready': true},
    'runs': {'running': [], 'queued': []},
    'today': {
      'applications': 0,
      'emails_sent': 0,
      'caps': {'applications': 10, 'emails': 20},
    },
  },
};

void _setPhone(WidgetTester tester) {
  tester.view.physicalSize = const Size(320, 720);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets(
    'a BYOK-capable server saves the chosen provider separately from the key',
    (tester) async {
      _setPhone(tester);
      Map<String, dynamic>? patch;
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/tools/hub_status') {
            final status = _statusPayload();
            (status['result'] as Map)['llm'] = {
              'provider': 'openai',
              'display_provider': 'openai',
              'model': 'gpt-4.1-mini',
              'byok_provider': '',
              'ready': true,
            };
            return http.Response(jsonEncode(status), 200);
          }
          if (request.method == 'PATCH' &&
              request.url.path == '/api/v1/profile') {
            patch = jsonDecode(request.body);
          }
          return http.Response('{}', 200);
        },
      );
      await tester.pumpWidget(_wrapSettings(client));
      await tester.pumpAndSettle();
      for (final key in ['settings-advanced-ai', 'settings-ai-provider']) {
        final item = find.byKey(ValueKey(key));
        await tester.dragUntilVisible(
          item,
          find.byType(ListView).first,
          const Offset(0, -260),
        );
        await tester.ensureVisible(item);
        await tester.pumpAndSettle();
        await tester.tap(item);
        await tester.pumpAndSettle();
      }
      await tester.tap(find.text('OpenAI').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Gemini').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(patch?['llm']['byok_provider'], 'gemini');
      expect(patch?['llm']['model'], 'gemini-2.5-flash');
      expect(jsonEncode(patch), isNot(contains('api_key')));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Firecrawl key cooldown surfaces swap action, masks input, clears cooldown, never leaks value',
    (tester) async {
      _setPhone(tester);
      Map<String, dynamic>? savedBody;
      var swapped = false;
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode(
                _statusPayload(
                  cooldowns: swapped
                      ? const {}
                      : const {
                          'firecrawl': 'firecrawl API key rejected by the provider (check the key)',
                        },
                ),
              ),
              200,
            );
          }
          if (request.method == 'PUT' &&
              request.url.path == '/api/v1/secrets/firecrawl_api_key') {
            savedBody = jsonDecode(request.body) as Map<String, dynamic>;
            swapped = true;
            return http.Response('{"saved":"firecrawl_api_key"}', 200);
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(_wrapSettings(client));
      await tester.pumpAndSettle();

      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-advanced-ai')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      expect(find.text('Action needed: swap API key'), findsOneWidget);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-advanced-ai')));
      await tester.pumpAndSettle();

      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-firecrawl-key')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      expect(find.textContaining('rejected by the provider'), findsOneWidget);
      expect(find.text('Swap'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-firecrawl-key')));
      await tester.pumpAndSettle();
      final dialogField = find.byType(TextField).last;
      expect(tester.widget<TextField>(dialogField).obscureText, isTrue);

      const fakeKey = 'fc-new-fake-key-123456';
      await tester.enterText(dialogField, fakeKey);
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(savedBody, {'value': fakeKey});
      expect(find.textContaining(fakeKey), findsNothing);
      expect(
        find.text('Firecrawl API key saved — any cooldown cleared'),
        findsOneWidget,
      );
      expect(find.textContaining('rejected by the provider'), findsNothing);
      expect(find.text('Action needed: swap API key'), findsNothing);
      expect(
        find.text('Saved on server · tap to swap when out of credits'),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Jina key failure keeps warning when PUT fails and succeeds on retry',
    (tester) async {
      _setPhone(tester);
      var failOnce = true;
      var swapped = false;
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode(
                _statusPayload(
                  firecrawlSaved: false,
                  jinaSaved: true,
                  cooldowns: swapped
                      ? const {}
                      : const {'jina': 'jina credits exhausted'},
                ),
              ),
              200,
            );
          }
          if (request.method == 'PUT' &&
              request.url.path == '/api/v1/secrets/jina_api_key') {
            if (failOnce) {
              failOnce = false;
              return http.Response('{"detail":"rejected"}', 422);
            }
            swapped = true;
            return http.Response('{"saved":"jina_api_key"}', 200);
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(_wrapSettings(client));
      await tester.pumpAndSettle();

      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-advanced-ai')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-advanced-ai')));
      await tester.pumpAndSettle();
      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-jina-key')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('settings-jina-key')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).last, 'jina_bad_key');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(find.text('Invalid Jina Reader API key format.'), findsOneWidget);
      expect(find.textContaining('jina credits exhausted'), findsOneWidget);
      expect(find.textContaining('jina_bad_key'), findsNothing);

      await tester.tap(find.byKey(const ValueKey('settings-jina-key')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byType(TextField).last,
        'jina_good_fake_key_1234567890',
      );
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(find.textContaining('jina credits exhausted'), findsNothing);
      expect(find.textContaining('jina_good_fake_key'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Env-overridden Firecrawl key warns that server .env must be updated',
    (tester) async {
      _setPhone(tester);
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode(
                _statusPayload(
                  cooldowns: const {'firecrawl': 'firecrawl credits exhausted'},
                  envOverrides: const {'firecrawl': true, 'jina': false},
                ),
              ),
              200,
            );
          }
          if (request.method == 'PUT' &&
              request.url.path == '/api/v1/secrets/firecrawl_api_key') {
            return http.Response('{"saved":"firecrawl_api_key"}', 200);
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(_wrapSettings(client));
      await tester.pumpAndSettle();

      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-advanced-ai')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-advanced-ai')));
      await tester.pumpAndSettle();
      await tester.dragUntilVisible(
        find.byKey(const ValueKey('settings-firecrawl-key')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      expect(find.textContaining('update .env to replace'), findsOneWidget);

      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('settings-firecrawl-key')));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Server .env currently overrides this key'),
        findsOneWidget,
      );
      await tester.enterText(
        find.byType(TextField).last,
        'fc-file-only-key-123',
      );
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'Firecrawl API key saved in secret file — update server .env to override',
        ),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    },
  );
}
