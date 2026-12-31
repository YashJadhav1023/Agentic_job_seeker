import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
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
    'in-app mode opens RemoteViewScreen seam without launching VNC and refreshes accounts only on success',
    (tester) async {
      final launched = <Uri>[];
      final openedInApp = <(int, String, String)>[];
      final seenModes = <String?>[];
      var attentionPolls = 0;
      var runExit = 1;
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
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          seenModes.add(body['mode'] as String?);
          return http.Response(
            jsonEncode({
              'platform': body['platform'],
              'mode': 'inapp',
              'run_id': 'login-naukri-inapp-1',
              'queued': false,
            }),
            200,
          );
        }
        if (p == '/api/v1/browser/session/login-naukri-inapp-1/attention') {
          attentionPolls++;
          return http.Response(
            jsonEncode({
              'run_id': 'login-naukri-inapp-1',
              'attention_id': attentionPolls == 1 ? null : 42,
              'status': attentionPolls == 1 ? 'starting' : 'open',
            }),
            200,
          );
        }
        if (p == '/api/v1/runs/login-naukri-inapp-1') {
          if (openedInApp.isEmpty) {
            return http.Response(
              jsonEncode({'exit_code': null, 'running': true, 'state': 'running'}),
              200,
            );
          }
          return http.Response(
            jsonEncode({'exit_code': runExit, 'running': false, 'state': 'done'}),
            200,
          );
        }
        return http.Response('{}', 200);
      });

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_MemStore()),
            httpClientProvider.overrideWithValue(mock),
          ],
          child: MaterialApp(
            home: LinkAccountScreen(
              launchBrowser: (u) async {
                launched.add(u);
                return true;
              },
              openInAppViewer: (id, platform, label) async {
                openedInApp.add((id, platform, label));
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      // Re-link Naukri (already true in accounts): cancelled/failed exit must NOT say linked.
      await tester.tap(find.text('Re-link'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();

      expect(seenModes, ['inapp']);
      expect(launched, isEmpty);
      expect(openedInApp, [(42, 'naukri', 'Naukri')]);
      expect(find.text('New sign-in could not be confirmed. Tap Link to try again.'), findsOneWidget);

      // Now simulate successful sign-in.
      runExit = 0;
      await tester.tap(find.text('Re-link'));
      await tester.pumpAndSettle();
      expect(find.text('Naukri is linked.'), findsOneWidget);
    },
  );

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

      await tester.tap(find.widgetWithText(NrButton, 'Link').first);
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

    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();

    await tester.tap(find.text('Cancel wait'));
    await tester.pump();

    expect(cancelledRunId, 'login-linkedin-q2');
    expect(launched, isEmpty);
    expect(find.textContaining('cancelled'), findsOneWidget);
    final linkBtn = tester.widget<NrButton>(
      find.widgetWithText(NrButton, 'Link').first,
    );
    expect(linkBtn.onPressed, isNotNull);
  });

  testWidgets('queued poll stops cleanly on HTTP 404 without infinite retries', (
    tester,
  ) async {
    var pollCount = 0;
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
            'run_id': 'login-linkedin-404',
            'queued': true,
            'position': 1,
            'url': 'https://hub.example/api/v1/browser/enter?t=t1',
          }),
          200,
        );
      }
      if (p == '/api/v1/runs/login-linkedin-404') {
        pollCount++;
        return http.Response('{"detail":"unknown run_id"}', 404);
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(_wrap(mock, launch: (_) async => true));
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();

    expect(pollCount, 1);
    await tester.pump(const Duration(seconds: 6));
    expect(pollCount, 1);
    expect(find.widgetWithText(NrButton, 'Link').first, isNotNull);
    final linkBtn = tester.widget<NrButton>(
      find.widgetWithText(NrButton, 'Link').first,
    );
    expect(linkBtn.onPressed, isNotNull);
  });

  testWidgets('Cancel wait ignores late in-flight queue poll response', (
    tester,
  ) async {
    final inflight = Completer<http.Response>();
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
            'run_id': 'login-linkedin-race',
            'queued': true,
            'position': 1,
            'url': 'https://hub.example/api/v1/browser/enter?t=t1',
          }),
          200,
        );
      }
      if (p == '/api/v1/runs/login-linkedin-race') {
        return inflight.future;
      }
      if (p == '/api/v1/tools/cancel_run') {
        return http.Response(
          jsonEncode({
            'isError': false,
            'result': {'cancelled': true},
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(
      _wrap(
        mock,
        launch: (u) async {
          launched.add(u);
          return true;
        },
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();
    // Fire the first 2s poll so client.run() is in flight
    await tester.pump(const Duration(seconds: 2));
    // Cancel before the in-flight poll resolves
    await tester.tap(find.text('Cancel wait'));
    await tester.pump();

    inflight.complete(
      http.Response(
        jsonEncode({
          'run_id': 'login-linkedin-race',
          'queued': false,
          'running': true,
        }),
        200,
      ),
    );
    await tester.pumpAndSettle();

    expect(launched, isEmpty);
    expect(find.textContaining('cancelled'), findsOneWidget);
  });

  testWidgets('Open sign-in page requests a fresh single-use ticket', (
    tester,
  ) async {
    var sessionCalls = 0;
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
        sessionCalls++;
        return http.Response(
          jsonEncode({
            'platform': 'linkedin',
            'run_id': 'login-linkedin-manual',
            'queued': false,
            'reused': sessionCalls > 1,
            'url': 'https://hub.example/api/v1/browser/enter?t=tok_$sessionCalls',
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(
      _wrap(
        mock,
        launch: (u) async {
          launched.add(u);
          return true;
        },
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();

    await tester.tap(find.text('Open sign-in page'));
    await tester.pump();

    expect(launched.map((u) => u.queryParameters['t']).toList(), [
      'tok_1',
      'tok_2',
    ]);
  });

  testWidgets('restarted queued wait ignores stale error from prior run', (
    tester,
  ) async {
    final staleError = Completer<http.Response>();
    var sessionCalls = 0;
    var secondRunPolls = 0;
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
        sessionCalls++;
        if (sessionCalls <= 2) {
          return http.Response(
            jsonEncode({
              'platform': 'linkedin',
              'run_id': sessionCalls == 1 ? 'run-old' : 'run-new',
              'queued': true,
              'position': 1,
              'url': 'https://hub.example/api/v1/browser/enter?t=t_$sessionCalls',
            }),
            200,
          );
        }
        return http.Response(
          jsonEncode({
            'platform': 'linkedin',
            'run_id': 'run-new',
            'queued': false,
            'reused': true,
            'url': 'https://hub.example/api/v1/browser/enter?t=t_fresh',
          }),
          200,
        );
      }
      if (p == '/api/v1/runs/run-old') return staleError.future;
      if (p == '/api/v1/runs/run-new') {
        secondRunPolls++;
        return http.Response(
          jsonEncode(
            secondRunPolls == 1
                ? {'run_id': 'run-new', 'queued': true, 'running': false, 'position': 1}
                : {'run_id': 'run-new', 'queued': false, 'running': true},
          ),
          200,
        );
      }
      if (p == '/api/v1/tools/cancel_run') {
        return http.Response(
          jsonEncode({'isError': false, 'result': {'cancelled': true}}),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(
      _wrap(
        mock,
        launch: (u) async {
          launched.add(u);
          return true;
        },
      ),
    );
    await tester.pumpAndSettle();

    // Start first queued session and kick off poll in flight
    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();
    await tester.pump(const Duration(seconds: 2));

    // Cancel and immediately start a second queued session while first poll is still pending
    await tester.tap(find.text('Cancel wait'));
    await tester.pump();
    await tester.tap(find.widgetWithText(NrButton, 'Link').first);
    await tester.pump();

    // Resolve stale poll with terminal 404 — must NOT cancel the new session's timer!
    staleError.complete(http.Response('{"detail":"unknown"}', 404));
    await tester.pump();

    // New session polls normally and launches t_fresh when ready
    await tester.pump(const Duration(seconds: 2));
    await tester.pump(const Duration(seconds: 2));
    expect(launched.map((u) => u.queryParameters['t']).toList(), ['t_fresh']);
  });
}
