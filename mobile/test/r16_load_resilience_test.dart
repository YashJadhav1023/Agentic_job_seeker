// Loop 4: load, stress and resilience checks that run in CI.
//
// Timings are printed (LOAD: ...) so the Flow guide can quote them; the
// assertions use generous ceilings so slow CI machines do not flake.
import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/contacts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'ui_regression_test.dart'
    show testApp, testClient, sampleJob, sampleStatus;

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.625;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<int> _timed(Future<void> Function() body) async {
  final sw = Stopwatch()..start();
  await body();
  return sw.elapsedMilliseconds;
}

void main() {
  testWidgets('1,000-job pipeline pages, filters and scrolls without errors', (
    tester,
  ) async {
    _phone(tester);
    final all = [
      for (var i = 0; i < 1000; i++)
        {
          ...sampleJob,
          'id': i + 1,
          'title': 'Role ${i + 1}',
          'company': 'Company ${i % 97}',
          'status': i.isEven ? 'scored' : 'applied',
        },
    ];
    final ms = await _timed(() async {
      await tester.pumpWidget(
        testApp(
          const JobsScreen(),
          jobs: (f) async {
            final rows = f.status == null || f.status == jobsToApplyGroup
                ? all
                : f.status == jobsAppliedGroup
                ? all
                      .where((j) => jobsAppliedStatuses.contains(j['status']))
                      .toList()
                : all.where((j) => j['status'] == f.status).toList();
            return {
              'jobs': rows.skip(f.offset).take(30).toList(),
              'total': rows.length,
              'offset': f.offset,
              'has_more': f.offset + 30 < rows.length,
              'next_offset': f.offset + 30,
            };
          },
        ),
      );
      await tester.pumpAndSettle();
    });
    // The page range stands under the list, between Previous and Next.
    Future<void> toEnd(String range) => tester.dragUntilVisible(
      find.text(range),
      find.byType(Scrollable).last,
      const Offset(0, -600),
    );
    await toEnd('1–30 of 1000 jobs');
    expect(find.text('1–30 of 1000 jobs'), findsOneWidget);
    await tester.drag(find.byType(Scrollable).last, const Offset(0, 9000));
    await tester.pumpAndSettle();
    final filter = await _timed(() async {
      final applied = find.byKey(const ValueKey('jobs-stage:applied'));
      await tester.ensureVisible(applied);
      await tester.pumpAndSettle();
      await tester.tap(applied);
      await tester.pumpAndSettle();
    });
    await toEnd('1–30 of 500 jobs');
    expect(find.text('1–30 of 500 jobs'), findsOneWidget);
    final scroll = await _timed(() async {
      for (var i = 0; i < 10; i++) {
        await tester.fling(
          find.byType(Scrollable).last,
          const Offset(0, -1500),
          3000,
        );
        await tester.pumpAndSettle();
      }
    });
    expect(tester.takeException(), isNull);
    // ignore: avoid_print
    print(
      'LOAD: jobs 1000 first-render ${ms}ms, 10 flings ${scroll}ms, filter ${filter}ms',
    );
    expect(ms, lessThan(15000));
    expect(filter, lessThan(5000));
  });

  testWidgets('250 HR contacts render and scroll smoothly', (tester) async {
    _phone(tester);
    final contacts = [
      for (var i = 0; i < 250; i++)
        {
          'email': 'hr$i@company$i.example',
          'company': 'Company $i',
          'confidence': i.isEven ? 'high' : 'medium',
          'status': 'new',
        },
    ];
    final ms = await _timed(() async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(testClient()),
            contactsProvider.overrideWith((ref) async => contacts),
          ],
          child: const MaterialApp(home: ContactsScreen()),
        ),
      );
      await tester.pumpAndSettle();
    });
    final scroll = await _timed(() async {
      for (var i = 0; i < 15; i++) {
        await tester.fling(
          find.byType(Scrollable).last,
          const Offset(0, -1500),
          3000,
        );
        await tester.pumpAndSettle();
      }
    });
    expect(tester.takeException(), isNull);
    // ignore: avoid_print
    print('LOAD: contacts 250 first-render ${ms}ms, 15 flings ${scroll}ms');
    expect(ms, lessThan(15000));
  });

  testWidgets('120 run entries on the Live Timeline filter instantly', (
    tester,
  ) async {
    _phone(tester);
    final runs = [
      for (var i = 0; i < 120; i++)
        {
          'run_id': 'run-$i',
          'kind': i % 3 == 0 ? 'applications-selected' : 'search-global',
          // Two live runs (6 slots max in practice), the rest history.
          'state': i < 2 ? 'running' : (i % 3 == 1 ? 'failed' : 'ok'),
          'running': i < 2,
          'exit_code': i >= 2 && i % 3 == 1 ? 1 : 0,
          'dry_run': true,
          'started':
              '2026-12-21T10:${(i % 60).toString().padLeft(2, '0')}:00+05:30',
        },
    ];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith((ref) async => runs),
          queueProvider.overrideWith(
            (ref) async => {
              'running': const [],
              'queued': const [],
              'max_parallel': 6,
            },
          ),
        ],
        child: const MaterialApp(home: RunsScreen()),
      ),
    );
    await tester.pumpAndSettle();
    final ms = await _timed(() async {
      for (final key in [
        'runs-filter:failed',
        'runs-filter:active',
        'runs-filter:all',
      ]) {
        await tester.tap(find.byKey(const ValueKey('runs-filter-pills')));
        await tester.pumpAndSettle(const Duration(milliseconds: 50));
        final f = find.byKey(ValueKey(key));
        expect(f, findsOneWidget, reason: key);
        await tester.tap(f);
        await tester.pumpAndSettle(const Duration(milliseconds: 50));
      }
    });
    for (var i = 0; i < 8; i++) {
      await tester.fling(
        find.byType(Scrollable).last,
        const Offset(0, -1500),
        3000,
      );
      await tester.pump(const Duration(milliseconds: 300));
    }
    expect(tester.takeException(), isNull);
    // ignore: avoid_print
    print('LOAD: runs 120 filter switches ${ms}ms');
    // Stop the 5 s refresh timer before the test ends.
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('60 rapid tab switches keep state and throw nothing', (
    tester,
  ) async {
    _phone(tester);
    final router = buildRouter();
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          statusProvider.overrideWith((ref) async => sampleStatus),
          runsProvider.overrideWith((ref) async => const []),
          queueProvider.overrideWith(
            (ref) async => {
              'running': const [],
              'queued': const [],
              'max_parallel': 6,
            },
          ),
          attentionProvider.overrideWith((ref) async => const []),
          jobsProvider.overrideWith(
            (ref, f) async => {'jobs': const [], 'total': 0, 'has_more': false},
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    const tabs = ['Home', 'Search', 'Jobs', 'Runs', 'Menu'];
    final ms = await _timed(() async {
      for (var i = 0; i < 60; i++) {
        await tester.tap(find.byKey(ValueKey('nav:${tabs[i % tabs.length]}')));
        await tester.pump(const Duration(milliseconds: 16));
      }
      await tester.pumpAndSettle();
    });
    expect(tester.takeException(), isNull);
    expect(router.routerDelegate.currentConfiguration.uri.path, '/menu');
    // ignore: avoid_print
    print('LOAD: 60 tab switches ${ms}ms');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('double-tapping Run sends exactly one request', (tester) async {
    _phone(tester);
    final gate = Completer<http.Response>();
    var posts = 0;
    await tester.pumpWidget(
      testApp(
        const ToolRunScreen(name: 'verify_email'),
        client: testClient(
          handler: (r) async {
            if (r.method == 'GET') {
              return http.Response(
                jsonEncode({
                  'tools': [
                    {
                      'name': 'verify_email',
                      'description': 'Check an address.',
                      'inputSchema': {
                        'type': 'object',
                        'properties': {
                          'email': {'type': 'string'},
                        },
                        'required': ['email'],
                      },
                      'annotations': {'readOnlyHint': true},
                    },
                  ],
                }),
                200,
              );
            }
            posts++;
            return gate.future;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField).first, 'hr@acme.example');
    await tester.tap(find.text('Start now'));
    await tester.pump();
    await tester.tap(find.text('Running…'), warnIfMissed: false);
    await tester.tap(find.text('Running…'), warnIfMissed: false);
    await tester.pump();
    expect(posts, 1);
    gate.complete(
      http.Response(
        jsonEncode({
          'tool': 'verify_email',
          'is_error': false,
          'result': {'result': 'valid'},
        }),
        200,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Deliverable'), findsOneWidget);
  });

  group('network errors are shown, never crash', () {
    Future<void> runWith(
      WidgetTester tester,
      Future<http.Response> Function(http.Request) handler,
      String? message,
    ) async {
      _phone(tester);
      final client = ApiClient(
        baseUrl: 'https://example.invalid',
        token: 'test-token',
        httpClient: MockClient(handler),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(home: ToolRunScreen(name: 'verify_email')),
        ),
      );
      await tester.pumpAndSettle();
      // The app asks again by itself for a while. The still skeleton no longer
      // keeps the test clock running, so the time passes here.
      for (var i = 0; i < 60; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
      expect(tester.takeException(), isNull);
      // An unreachable server is explained first; the cause is one tap away.
      final details = find.text('Technical details');
      if (details.evaluate().isNotEmpty) {
        expect(find.text('Could not reach your server'), findsOneWidget);
        await tester.ensureVisible(details);
        await tester.tap(details);
        await tester.pump();
      }
      if (message != null) {
        expect(find.textContaining(message), findsWidgets);
      }
      expect(find.text('Try again'), findsWidgets);
    }

    testWidgets('HTTP 401 bad token', (tester) async {
      await runWith(
        tester,
        (_) async =>
            http.Response(jsonEncode({'detail': 'invalid token'}), 401),
        'invalid token',
      );
    });

    testWidgets('HTTP 500 server error', (tester) async {
      await runWith(tester, (_) async => http.Response('boom', 500), null);
    });

    testWidgets('offline / DNS failure', (tester) async {
      await runWith(
        tester,
        (_) async => throw const SocketLikeException('Failed host lookup'),
        'Failed host lookup',
      );
    });
  });
}

class SocketLikeException implements Exception {
  const SocketLikeException(this.message);
  final String message;
  @override
  String toString() => message;
}
