import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/queue_banner.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

http.Response _toolResponse(String tool, Map<String, dynamic> result) =>
    http.Response(
      jsonEncode({'tool': tool, 'is_error': false, 'result': result}),
      200,
    );

const _sampleAlarms = {
  'alarms': [],
  'tasks': {
    'linkedin_apply': 'LinkedIn Easy Apply',
    'naukri_apply': 'Naukri apply',
  },
  'server_time': '2026-12-25T10:00',
};

void _tallViewport(WidgetTester tester, {double height = 5000}) {
  tester.view.physicalSize = Size(800, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Widget _wrapRuns(
  List<Map<String, dynamic>> runs, {
  http.Client? client,
  GoRouter? router,
}) {
  final overrides = [
    clientProvider.overrideWithValue(
      testClient(
        handler: client == null
            ? null
            : (req) => client.send(req).then(http.Response.fromStream),
      ),
    ),
    queueProvider.overrideWith(
      (ref) async => {
        'running': const [],
        'queued': const [],
        'max_parallel': 6,
      },
    ),
    runsProvider.overrideWith((ref) async => runs),
  ];
  if (router != null) {
    return ProviderScope(
      overrides: overrides,
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
      ),
    );
  }
  return ProviderScope(
    overrides: overrides,
    child: MaterialApp(theme: AppTheme.lightTheme, home: const RunsScreen()),
  );
}

final _historyRows = find.byWidgetPredicate((w) {
  final key = w.key;
  return key is ValueKey<String> && key.value.startsWith('run-row:');
});

/// Picks the practice choice of "Run all daily tasks now".
Future<void> _tapPracticeRunAll(WidgetTester tester) async {
  final row = find.byKey(const ValueKey('schedule:run-all'));
  await tester.ensureVisible(row);
  await tester.pumpAndSettle();
  await tester.tap(row);
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('run-all:practice')));
}

void main() {
  testWidgets(
    'M1: running runs keep cards first and queued runs collapse into one card',
    (tester) async {
      _tallViewport(tester, height: 2400);
      final runs = <Map<String, dynamic>>[
        {
          'run_id': 'run-1',
          'kind': 'apply-linkedin',
          'state': 'running',
          'running': true,
        },
        {
          'run_id': 'run-2',
          'kind': 'apply-naukri',
          'state': 'running',
          'running': true,
        },
        for (var i = 1; i <= 5; i++)
          {
            'run_id': 'q-$i',
            'kind': 'career',
            'state': 'queued',
            'queued': true,
            'log_tail': ['queued (position $i)'],
          },
      ];
      await tester.pumpWidget(_wrapRuns(runs));
      await tester.pumpAndSettle();

      // Running cards stay rendered above the single queued card.
      final run1Top = tester
          .getTopLeft(find.byKey(const ValueKey('runs-live:run-1')))
          .dy;
      final run2Top = tester
          .getTopLeft(find.byKey(const ValueKey('runs-live:run-2')))
          .dy;
      final queuedCard = find.byKey(const ValueKey('runs-queued-card'));
      expect(queuedCard, findsOneWidget);
      final queuedTop = tester.getTopLeft(queuedCard).dy;
      expect(run1Top, lessThan(queuedTop));
      expect(run2Top, lessThan(queuedTop));

      // No tall live cards for queued runs.
      expect(find.byKey(const ValueKey('runs-live:q-1')), findsNothing);
      expect(find.text('5 waiting to start'), findsOneWidget);
      expect(find.text('Show'), findsOneWidget);
      expect(find.byKey(const ValueKey('runs-stop:q-1')), findsNothing);

      // Expand to see compact rows with title and Stop button.
      await tester.tap(find.byKey(const ValueKey('runs-queued-toggle')));
      await tester.pumpAndSettle();
      expect(find.text('Hide'), findsOneWidget);
      for (var i = 1; i <= 5; i++) {
        expect(find.byKey(ValueKey('runs-stop:q-$i')), findsOneWidget);
      }
      expect(find.text('Company job discovery'), findsNWidgets(5));

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'M1: the Progress screen does not repeat the queue summary card',
    (tester) async {
      _tallViewport(tester, height: 2400);
      await tester.pumpWidget(
        _wrapRuns([
          {
            'run_id': 'run-1',
            'kind': 'apply-linkedin',
            'state': 'running',
            'running': true,
          },
        ]),
      );
      await tester.pumpAndSettle();

      expect(find.byType(QueueBanner), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'M1: queued run Stop opens confirmation dialog and calls cancel_run',
    (tester) async {
      _tallViewport(tester, height: 1600);
      final calls = <String>[];
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(
                handler: (request) async {
                  calls.add(request.url.path);
                  return _toolResponse('cancel_run', {'cancelled': true});
                },
              ),
            ),
            queueProvider.overrideWith(
              (ref) async => {
                'running': const [],
                'queued': const [],
                'max_parallel': 6,
              },
            ),
            runsProvider.overrideWith(
              (ref) async => [
                {
                  'run_id': 'q-stop-1',
                  'kind': 'career',
                  'state': 'queued',
                  'queued': true,
                },
              ],
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const RunsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('runs-queued-toggle')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('runs-stop:q-stop-1')));
      await tester.pumpAndSettle();
      expect(find.text('Stop this task?'), findsOneWidget);
      expect(calls, isEmpty);
      await tester.tap(find.text('Stop task'));
      await tester.pumpAndSettle();
      expect(calls.single, endsWith('/cancel_run'));

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('M1: tapping a queued run line opens /runs/<id>', (tester) async {
    _tallViewport(tester, height: 1600);
    final router = GoRouter(
      routes: [
        GoRoute(path: '/', builder: (_, _) => const RunsScreen()),
        GoRoute(
          path: '/runs/:id',
          builder: (_, state) =>
              Scaffold(body: Text('DETAIL:${state.pathParameters['id']}')),
        ),
      ],
    );
    addTearDown(router.dispose);

    await tester.pumpWidget(
      _wrapRuns([
        {
          'run_id': 'q-nav-1',
          'kind': 'career',
          'state': 'queued',
          'queued': true,
        },
      ], router: router),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('runs-queued-toggle')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Company job discovery'));
    await tester.pumpAndSettle();
    expect(find.text('DETAIL:q-nav-1'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'M2: All filter history does not repeat running or queued runs while other filters keep them',
    (tester) async {
      _tallViewport(tester, height: 2400);
      final runs = <Map<String, dynamic>>[
        {
          'run_id': 'r-1',
          'kind': 'apply-linkedin',
          'state': 'running',
          'running': true,
        },
        {'run_id': 'q-1', 'kind': 'career', 'state': 'queued', 'queued': true},
        {'run_id': 'f-1', 'kind': 'post-scan', 'state': 'ok'},
        {
          'run_id': 'bad-1',
          'kind': 'search-global',
          'state': 'failed',
          'exit_code': 1,
        },
      ];
      await tester.pumpWidget(_wrapRuns(runs));
      await tester.pumpAndSettle();

      // Under All: running card shows once (live only), queued card collapsed (not repeated in history).
      expect(find.text('LinkedIn applications'), findsOneWidget);
      expect(find.text('Company job discovery'), findsNothing);
      expect(find.text('Running'), findsNothing);
      expect(find.text('Waiting'), findsNothing);
      expect(find.text('Hiring post discovery'), findsOneWidget);
      expect(find.text('Job discovery'), findsOneWidget);

      // Under Running filter: behaves as today and lists active runs.
      await tester.tap(find.byKey(const ValueKey('runs-filter:active')));
      await tester.pumpAndSettle();
      expect(find.text('Running'), findsOneWidget);
      expect(find.text('Waiting'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'M3: history shows 10 items, Show more adds 20, changing filter resets to 10',
    (tester) async {
      _tallViewport(tester, height: 6000);
      final runs = [
        for (var i = 0; i < 35; i++)
          {'run_id': 'h-$i', 'kind': 'post-scan', 'state': 'ok'},
      ];
      await tester.pumpWidget(_wrapRuns(runs));
      await tester.pumpAndSettle();

      expect(_historyRows, findsNWidgets(10));
      final showMore = find.byKey(const ValueKey('runs-show-more'));
      expect(showMore, findsOneWidget);

      await tester.tap(showMore);
      await tester.pumpAndSettle();
      expect(_historyRows, findsNWidgets(30));
      expect(showMore, findsOneWidget);

      await tester.tap(showMore);
      await tester.pumpAndSettle();
      expect(_historyRows, findsNWidgets(35));
      expect(showMore, findsNothing);

      // Changing filter resets visible count to 10.
      await tester.tap(find.byKey(const ValueKey('runs-filter:failed')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('runs-filter:all')));
      await tester.pumpAndSettle();
      expect(_historyRows, findsNWidgets(10));
      expect(showMore, findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'M4: ScheduleScreen ignores extra Run-now taps while a request is in flight',
    (tester) async {
      final calls = <Map<String, dynamic>>[];
      Completer<http.Response>? pending;
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(
                handler: (request) async {
                  if (request.url.path.endsWith('/alarm_list')) {
                    return _toolResponse('alarm_list', _sampleAlarms);
                  }
                  if (request.url.path.endsWith('/hub_status')) {
                    return _toolResponse('hub_status', {});
                  }
                  if (!request.url.path.endsWith('/alarm_run_now')) {
                    return _toolResponse('other', {});
                  }
                  calls.add(jsonDecode(request.body) as Map<String, dynamic>);
                  if (pending != null) return pending.future;
                  return _toolResponse('alarm_run_now', {
                    'started': [
                      {
                        'task': 'linkedin',
                        'run_id': 'r-after',
                        'queued': false,
                      },
                    ],
                  });
                },
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const ScheduleScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      pending = Completer<http.Response>();
      await _tapPracticeRunAll(tester);
      await tester.pump();

      // Second tap while first request is still in flight.
      await _tapPracticeRunAll(tester);
      await tester.pump();

      expect(calls.length, 1);

      pending.complete(
        _toolResponse('alarm_run_now', {
          'started': [
            {'task': 'linkedin', 'run_id': 'r-1', 'queued': false},
          ],
        }),
      );
      pending = null;
      await tester.pumpAndSettle();
      expect(find.text('Started 1 task(s)'), findsOneWidget);

      // After completion, a new tap works again.
      await _tapPracticeRunAll(tester);
      await tester.pumpAndSettle();
      expect(calls.length, 2);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('M4: ScheduleScreen snackbar counts duplicate tasks separately', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(
              handler: (request) async {
                if (request.url.path.endsWith('/alarm_list')) {
                  return _toolResponse('alarm_list', _sampleAlarms);
                }
                return _toolResponse('alarm_run_now', {
                  'started': [
                    {'task': 'a', 'run_id': 'r-1'},
                    {'task': 'b', 'run_id': 'r-2'},
                    {'task': 'c', 'run_id': 'r-3', 'duplicate': true},
                    {'task': 'd', 'run_id': 'r-4', 'duplicate': true},
                    {'task': 'e', 'run_id': 'r-5', 'duplicate': true},
                  ],
                });
              },
            ),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const ScheduleScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await _tapPracticeRunAll(tester);
    await tester.pumpAndSettle();
    expect(
      find.text('Started 2 task(s), 3 already running or waiting'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'M4: ScheduleScreen snackbar says Nothing new when all entries are duplicates',
    (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(
                handler: (request) async {
                  if (request.url.path.endsWith('/alarm_list')) {
                    return _toolResponse('alarm_list', _sampleAlarms);
                  }
                  return _toolResponse('alarm_run_now', {
                    'started': [
                      {'task': 'a', 'run_id': 'r-1', 'duplicate': true},
                      {'task': 'b', 'run_id': 'r-2', 'duplicate': true},
                    ],
                  });
                },
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const ScheduleScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await _tapPracticeRunAll(tester);
      await tester.pumpAndSettle();
      expect(
        find.text('Nothing new: these tasks are already running or waiting.'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );
}
