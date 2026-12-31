import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Store implements SettingsStore {
  @override
  Future<ServerSettings> load() async => const ServerSettings(
    baseUrl: 'https://hub.example',
    token: 'fixture-only',
  );
  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  testWidgets('a missing run ID cannot open a sign-in browser', (t) async {
    final client = MockClient(
      (r) async => http.Response(
        r.url.path == '/api/v1/accounts'
            ? '{"platforms":{"linkedin":true}}'
            : '{"url":"https://hub.example/start","queued":false}',
        200,
      ),
    );
    var opened = false;
    await t.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(_Store()),
          httpClientProvider.overrideWithValue(client),
        ],
        child: MaterialApp(
          home: LinkAccountScreen(
            launchBrowser: (u) async {
              opened = true;
              return true;
            },
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    await t.tap(find.widgetWithText(NrButton, 'Re-link').first);
    await t.pumpAndSettle();
    expect(opened, isFalse);
    expect(find.textContaining('Missing sign-in run'), findsOneWidget);
  });

  testWidgets(
    'A failed sign-in launch cannot confirm a new link from old state',
    (t) async {
      var launchAttempts = 0;
      var runChecks = 0;
      final client = MockClient((r) async {
        if (r.url.path == '/api/v1/accounts') {
          return http.Response(
            jsonEncode({
              'platforms': {'linkedin': true, 'indeed': false, 'naukri': false},
            }),
            200,
          );
        }
        if (r.url.path == '/api/v1/browser/session') {
          return http.Response(
            jsonEncode({
              'platform': 'linkedin',
              'run_id': 'login-fixture',
              'queued': false,
              'url': 'https://hub.example/start',
            }),
            200,
          );
        }
        if (r.url.path == '/api/v1/runs/login-fixture') {
          runChecks++;
          return http.Response(
            runChecks == 1
                ? '{"running":true}'
                : '{"running":false,"exit_code":0}',
            200,
          );
        }
        return http.Response('{}', 200);
      });
      await t.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_Store()),
            httpClientProvider.overrideWithValue(client),
          ],
          child: MaterialApp(
            home: LinkAccountScreen(
              launchBrowser: (u) async {
                launchAttempts++;
                return launchAttempts > 1;
              },
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(NrButton, 'Re-link').first);
      await t.pump();
      await t.pump(const Duration(milliseconds: 100));
      expect(launchAttempts, 1);
      expect(find.textContaining('Could not open'), findsOneWidget);
      await t.pump(const Duration(seconds: 4));
      await t.pumpAndSettle();
      expect(find.text('LinkedIn is linked.'), findsNothing);
      expect(runChecks, 0);
      await t.tap(find.text('Open sign-in page'));
      await t.pump();
      await t.pump(const Duration(seconds: 3));
      expect(runChecks, 1);
      expect(find.text('LinkedIn is linked.'), findsNothing);
      await t.pump(const Duration(seconds: 3));
      await t.pumpAndSettle();
      expect(find.text('LinkedIn is linked.'), findsOneWidget);
    },
  );
}
