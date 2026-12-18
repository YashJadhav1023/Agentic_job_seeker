import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemStore implements SettingsStore {
  @override
  Future<ServerSettings> load() async => const ServerSettings(
    baseUrl: 'https://hub.example',
    token: 'test-token',
  );

  @override
  Future<void> save(ServerSettings s) async {}
}

Widget _wrap(http.Client mockHttp, {Future<bool> Function(Uri)? launch}) =>
    ProviderScope(
      overrides: [
        settingsStoreProvider.overrideWithValue(_MemStore()),
        httpClientProvider.overrideWithValue(mockHttp),
      ],
      child: MaterialApp(home: LinkAccountScreen(launchBrowser: launch)),
    );

void main() {
  testWidgets(
    'queued sign-in waits instead of opening a blank browser, then opens a fresh ticket once Chrome starts',
    (tester) async {
      var sessionCalls = 0;
      var runPolls = 0;
      final launched = <Uri>[];
      final mock = MockClient((req) async {
        final p = req.url.path;
        if (p == '/api/v1/accounts') {
          return http.Response(
            jsonEncode({
              'platforms': {'linkedin': false, 'naukri': true, 'indeed': false},
            }),
            200,
          );
        }
        if (p == '/api/v1/browser/session' && req.method == 'POST') {
          sessionCalls++;
          if (sessionCalls == 1) {
            return http.Response(
              jsonEncode({
                'platform': 'linkedin',
                'run_id': 'login-linkedin-queued-1',
                'queued': true,
                'reused': false,
                'position': 2,
                'url': 'https://hub.example/api/v1/browser/enter?t=stale_t1',
              }),
              200,
            );
          }
          return http.Response(
            jsonEncode({
              'platform': 'linkedin',
              'run_id': 'login-linkedin-queued-1',
              'queued': false,
              'reused': true,
              'position': 0,
              'url': 'https://hub.example/api/v1/browser/enter?t=fresh_t2',
            }),
            200,
          );
        }
        if (p == '/api/v1/runs/login-linkedin-queued-1') {
          runPolls++;
          return http.Response(
            jsonEncode(
              runPolls == 1
                  ? {
                      'run_id': 'login-linkedin-queued-1',
                      'queued': true,
                      'running': false,
                      'position': 2,
                      'state': 'queued',
                    }
                  : {
                      'run_id': 'login-linkedin-queued-1',
                      'queued': false,
                      'running': true,
                      'position': 0,
                    },
            ),
            200,
          );
        }
        return http.Response('{"error":"unexpected"}', 500);
      });

      await tester.pumpWidget(
        _wrap(
          mock,
          launch: (uri) async {
            launched.add(uri);
            return true;
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.widgetWithText(FilledButton, 'Link').first);
      await tester.pump();

      expect(launched, isEmpty);
      expect(find.textContaining('Waiting in queue'), findsOneWidget);
      expect(find.text('Cancel wait'), findsOneWidget);

      await tester.pump(const Duration(seconds: 2));
      expect(launched, isEmpty);

      await tester.pump(const Duration(seconds: 2));
      expect(launched.length, 1);
      expect(launched.single.queryParameters['t'], 'fresh_t2');
    },
  );

  testWidgets('Cancel wait cancels queued sign-in run and clears busy state', (
    tester,
  ) async {
    String? cancelledRunId;
    final launched = <Uri>[];
    final mock = MockClient((req) async {
      final p = req.url.path;
      if (p == '/api/v1/accounts') {
        return http.Response(
          jsonEncode({
            'platforms': {'linkedin': false, 'naukri': false, 'indeed': false},
          }),
          200,
        );
      }
      if (p == '/api/v1/browser/session') {
        return http.Response(
          jsonEncode({
            'platform': 'linkedin',
            'run_id': 'login-linkedin-q2',
            'queued': true,
            'position': 1,
            'url': 'https://hub.example/api/v1/browser/enter?t=t1',
          }),
          200,
        );
      }
      if (p == '/api/v1/tools/cancel_run') {
        cancelledRunId = jsonDecode(req.body)['run_id'] as String?;
        return http.Response(
          jsonEncode({
            'isError': false,
            'result': {'cancelled': true, 'queued': true},
          }),
          200,
        );
      }
      if (p == '/api/v1/runs/login-linkedin-q2') {
        return http.Response(
          jsonEncode({
            'run_id': 'login-linkedin-q2',
            'queued': true,
            'running': false,
            'position': 1,
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(
      _wrap(
        mock,
        launch: (uri) async {
          launched.add(uri);
          return true;
        },
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(FilledButton, 'Link').first);
    await tester.pump();

    await tester.tap(find.text('Cancel wait'));
    await tester.pump();

    expect(cancelledRunId, 'login-linkedin-q2');
    expect(launched, isEmpty);
    expect(find.textContaining('cancelled'), findsOneWidget);
    final linkBtn = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, 'Link').first,
    );
    expect(linkBtn.onPressed, isNotNull);
  });
}
