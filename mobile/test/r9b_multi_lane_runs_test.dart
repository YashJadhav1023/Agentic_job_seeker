import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/models/application_launch.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;

import 'application_flow_test.dart' show confirmPreview;
import 'ui_regression_test.dart' show sampleJob, testClient;

Map<String, dynamic> _job(
  int id, {
  String method = 'career',
  String status = 'scored',
  String? applicationState,
  String? activeRunId,
}) => {
  ...sampleJob,
  'id': id,
  'title': 'Role $id',
  'company': 'Company $id',
  'status': status,
  'application_method': method,
  'application_state': ?applicationState,
  'active_run_id': ?activeRunId,
};

Widget _routedApp({
  required Widget home,
  required ApiClient client,
  Future<Map<String, dynamic>> Function(JobFilter)? jobs,
  Future<Map<String, dynamic>> Function(String)? runDetail,
}) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (_, _) => home),
      GoRoute(path: '/jobs', builder: (_, _) => const JobsScreen()),
      GoRoute(
        path: '/runs',
        builder: (_, _) => const Scaffold(body: Text('all-runs')),
      ),
      GoRoute(
        path: '/runs/:id',
        builder: (_, state) =>
            RunDetailScreen(runId: state.pathParameters['id']!),
      ),
    ],
  );
  return ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(client),
      attentionProvider.overrideWith((ref) async => []),
      runsProvider.overrideWith((ref) async => []),
      queueProvider.overrideWith(
        (ref) async => {'running': [], 'queued': [], 'max_parallel': 2},
      ),
      if (jobs != null) jobsProvider.overrideWith((ref, f) => jobs(f)),
      if (runDetail != null)
        runDetailProvider.overrideWith((ref, id) => runDetail(id)),
    ],
    child: MaterialApp.router(theme: AppTheme.darkTheme, routerConfig: router),
  );
}

Future<void> _tapCardProgress(WidgetTester tester, int id) async {
  final card = find.byWidgetPredicate(
    (widget) => widget is JobCard && jobId(widget.job) == id,
  );
  // The row opens the job; its progress is one tap away in that sheet.
  await tester.ensureVisible(card);
  await tester.tap(card);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
  await tester.tap(
    find.descendant(
      of: find.byType(BottomSheet),
      matching: find.text('View progress'),
    ),
  );
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

Future<void> _stopOpenRun(WidgetTester tester) async {
  await tester.ensureVisible(find.text('Stop task'));
  await tester.tap(find.text('Stop task'));
  await tester.pump(const Duration(milliseconds: 400));
  await tester.tap(find.widgetWithText(FilledButton, 'Stop'));
  await tester.pump(const Duration(milliseconds: 400));
  await tester.pageBack();
  await tester.pumpAndSettle();
}

void main() {
  c7Tests();

  test('ApplicationLaunch parses per-job run ids and falls back to run_id', () {
    final multi = ApplicationLaunch.fromResult(
      {
        'run_id': 'run-lane-1',
        'run_ids': ['run-lane-1', 'run-lane-2', 'run-lane-3'],
        'job_run_ids': {
          '17': 'run-lane-1',
          '18': 'run-lane-2',
          '19': 'run-lane-3',
        },
        'routes': [
          {'job_id': 17},
          {'job_id': 18},
          {'job_id': 19},
        ],
      },
      [17, 18, 19],
    );
    expect(multi.runIdFor(17), 'run-lane-1');
    expect(multi.runIdFor(18), 'run-lane-2');
    expect(multi.runIdFor(19), 'run-lane-3');
    expect(multi.runIds, ['run-lane-1', 'run-lane-2', 'run-lane-3']);

    final legacy = ApplicationLaunch.fromResult(
      {
        'run_id': 'run-legacy',
        'routes': [
          {'job_id': 17},
          {'job_id': 18},
        ],
      },
      [17, 18],
    );
    expect(legacy.runIdFor(17), 'run-legacy');
    expect(legacy.runIdFor(18), 'run-legacy');
    expect(legacy.runIds, ['run-legacy']);
  });

  testWidgets(
    'JobsScreen links each card and latest-task notice to all three lanes and cancels each run independently',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var lane1Complete = false;
      final cancelledRuns = <String>[];
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          final tool = request.url.path.split('/').last;
          if (tool == 'apply_to_jobs') {
            return http.Response(
              jsonEncode({
                'tool': 'apply_to_jobs',
                'is_error': false,
                'result': {
                  'run_id': 'run-lane-1',
                  'run_ids': ['run-lane-1', 'run-lane-2', 'run-lane-3'],
                  'job_run_ids': {
                    '17': 'run-lane-1',
                    '18': 'run-lane-2',
                    '19': 'run-lane-3',
                  },
                  'routes': [
                    {'job_id': 17, 'application_method': 'career'},
                    {'job_id': 18, 'application_method': 'career'},
                    {'job_id': 19, 'application_method': 'linkedin'},
                  ],
                  'skipped': [],
                },
              }),
              200,
            );
          }
          if (tool == 'cancel_run') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            cancelledRuns.add('${body['run_id']}');
            return http.Response(
              jsonEncode({
                'tool': 'cancel_run',
                'is_error': false,
                'result': {'cancelled': true},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        _routedApp(
          home: const JobsScreen(),
          client: client,
          jobs: (_) async => {
            'jobs': [
              lane1Complete
                  ? _job(17, status: 'applied', applicationState: 'applied')
                  : _job(17),
              lane1Complete
                  ? _job(
                      18,
                      applicationState: 'running',
                      activeRunId: 'run-lane-2',
                    )
                  : _job(18),
              lane1Complete
                  ? _job(
                      19,
                      method: 'linkedin',
                      applicationState: 'queued',
                      activeRunId: 'run-lane-3',
                    )
                  : _job(19, method: 'linkedin'),
            ],
            'total': 3,
            'has_more': false,
          },
          runDetail: (id) async {
            final stopped =
                cancelledRuns.contains(id) ||
                (id == 'run-lane-1' && lane1Complete);
            return {
              'run_id': id,
              'kind': 'applications-selected',
              'state': cancelledRuns.contains(id)
                  ? 'cancelled'
                  : (id == 'run-lane-1' && lane1Complete)
                  ? 'ok'
                  : 'running',
              'running': !stopped,
              'queued': false,
              'dry_run': true,
              'log_tail': [],
            };
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Select all'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await confirmPreview(tester);

      // Multi-lane notice exposes all 3 lanes rather than linking only to lane 1.
      expect(find.text('View task 1'), findsOneWidget);
      expect(find.text('View task 2'), findsOneWidget);
      expect(find.text('View task 3'), findsOneWidget);
      await tester.tap(find.text('View task 2'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-2',
      );
      await tester.pageBack();
      await tester.pumpAndSettle();

      // Before lane 1 completes, pending cards already map to their own lanes.
      await _tapCardProgress(tester, 18);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-2',
      );
      await tester.pageBack();
      await tester.pumpAndSettle();

      // Complete lane 1, leave lanes 2 and 3 active, refresh JobsScreen.
      lane1Complete = true;
      // Refresh is in the menu of the header, which always stays in view.
      await tester.tap(find.byKey(const ValueKey('jobs-more')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();

      await _tapCardProgress(tester, 18);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-2',
      );
      await _stopOpenRun(tester);

      await _tapCardProgress(tester, 19);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-3',
      );
      await _stopOpenRun(tester);

      expect(cancelledRuns, ['run-lane-2', 'run-lane-3']);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'GlobalSearchScreen uses job_run_ids per card, shows multi-lane links, and falls back to run_id',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var includeJobRunIds = true;
      final cancelledRuns = <String>[];
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          if (request.url.path == '/api/v1/runs/search-3') {
            return http.Response(
              '{"state":"ok","running":false,"queued":false}',
              200,
            );
          }
          final tool = request.url.path.split('/').last;
          final data = switch (tool) {
            'global_search' => {'run_id': 'search-3'},
            'search_results' => {
              'jobs': [_job(17), _job(18), _job(19, method: 'linkedin')],
            },
            'apply_to_jobs' =>
              includeJobRunIds
                  ? {
                      'run_id': 'run-lane-1',
                      'run_ids': ['run-lane-1', 'run-lane-2', 'run-lane-3'],
                      'job_run_ids': {
                        '17': 'run-lane-1',
                        '18': 'run-lane-2',
                        '19': 'run-lane-3',
                      },
                      'routes': [
                        {'job_id': 17},
                        {'job_id': 18},
                        {'job_id': 19},
                      ],
                      'skipped': [],
                    }
                  : {
                      'run_id': 'run-fallback',
                      'routes': [
                        {'job_id': 17},
                      ],
                      'skipped': [],
                    },
            'cancel_run' => () {
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              cancelledRuns.add('${body['run_id']}');
              return {'cancelled': true};
            }(),
            _ => <String, dynamic>{},
          };
          return http.Response(
            jsonEncode({'tool': tool, 'is_error': false, 'result': data}),
            200,
          );
        },
      );

      await tester.pumpWidget(
        _routedApp(
          home: const GlobalSearchScreen(),
          client: client,
          runDetail: (id) async => {
            'run_id': id,
            'kind': 'applications-selected',
            'state': cancelledRuns.contains(id) ? 'cancelled' : 'running',
            'running': !cancelledRuns.contains(id),
            'queued': false,
            'dry_run': true,
            'log_tail': [],
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Find jobs'));
      await tester.tap(find.text('Find jobs'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Select all'));
      await tester.pumpAndSettle();
      expect(find.text('3 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await confirmPreview(tester);

      expect(find.text('View task 1'), findsOneWidget);
      expect(find.text('View task 2'), findsOneWidget);
      expect(find.text('View task 3'), findsOneWidget);

      await _tapCardProgress(tester, 18);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-2',
      );
      await _stopOpenRun(tester);

      await _tapCardProgress(tester, 19);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-3',
      );
      await _stopOpenRun(tester);

      expect(cancelledRuns, ['run-lane-2', 'run-lane-3']);

      // Verify fallback to run_id when job_run_ids is absent (older server).
      includeJobRunIds = false;
      await tester.tap(find.byTooltip('New search'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Find jobs'));
      await tester.tap(find.text('Find jobs'));
      await tester.pumpAndSettle();
      await tester.longPress(find.byType(JobCard).first);
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await confirmPreview(tester);
      expect(find.text('Follow application progress'), findsOneWidget);
      await _tapCardProgress(tester, 17);
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-fallback',
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'N15: bulk Review retry of three lanes keeps all lanes reachable and cancellable after lane 1 finishes',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var retried = false;
      var lane1Complete = false;
      final cancelledRuns = <String>[];
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          if (request.url.path == '/api/v1/review') {
            final items = retried
                ? <Map<String, dynamic>>[]
                : [
                    {
                      ..._job(17, status: 'failed'),
                      'job_id': 17,
                      'need': 'error',
                      'reason': 'Timed out',
                    },
                    {
                      ..._job(18, status: 'failed'),
                      'job_id': 18,
                      'need': 'error',
                      'reason': 'Timed out',
                    },
                    {
                      ..._job(19, method: 'linkedin', status: 'login_required'),
                      'job_id': 19,
                      'need': 'sign_in',
                      'reason': 'Sign in',
                    },
                  ];
            return http.Response(
              jsonEncode({'counts': {}, 'items': items}),
              200,
            );
          }
          if (request.url.path == '/api/v1/review/actions') {
            retried = true;
            return http.Response(
              jsonEncode({
                'done': [17, 18, 19],
                'skipped': [],
                'run_id': 'run-lane-1',
                'run_ids': ['run-lane-1', 'run-lane-2', 'run-lane-3'],
                'lanes': [
                  {'lane': 'career-1', 'run_id': 'run-lane-1', 'jobs': 1},
                  {'lane': 'career-2', 'run_id': 'run-lane-2', 'jobs': 1},
                  {'lane': 'board', 'run_id': 'run-lane-3', 'jobs': 1},
                ],
                'job_run_ids': {
                  '17': 'run-lane-1',
                  '18': 'run-lane-2',
                  '19': 'run-lane-3',
                },
              }),
              200,
            );
          }
          if (request.url.path.split('/').last == 'cancel_run') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            cancelledRuns.add('${body['run_id']}');
            return http.Response(
              jsonEncode({
                'tool': 'cancel_run',
                'is_error': false,
                'result': {'cancelled': true},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        _routedApp(
          home: const JobsScreen(reviewOnly: true),
          client: client,
          runDetail: (id) async {
            final stopped =
                cancelledRuns.contains(id) ||
                (id == 'run-lane-1' && lane1Complete);
            return {
              'run_id': id,
              'kind': 'applications-selected',
              'state': cancelledRuns.contains(id)
                  ? 'cancelled'
                  : (id == 'run-lane-1' && lane1Complete)
                  ? 'ok'
                  : 'running',
              'running': !stopped,
              'queued': false,
              'dry_run': true,
              'log_tail': [],
            };
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.longPress(find.text('Role 17'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Role 18'));
      await tester.tap(find.text('Role 19'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      await confirmPreview(tester);

      expect(find.text('View task 1'), findsOneWidget);
      expect(find.text('View task 2'), findsOneWidget);
      expect(find.text('View task 3'), findsOneWidget);

      // Finish lane 1 and verify lanes 2 and 3 remain reachable and cancellable.
      lane1Complete = true;

      await tester.tap(find.text('View task 2'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-2',
      );
      await _stopOpenRun(tester);

      await tester.tap(find.text('View task 3'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-lane-3',
      );
      await _stopOpenRun(tester);

      expect(cancelledRuns, ['run-lane-2', 'run-lane-3']);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'N15: showReviewActionFeedback opens /runs for multi-lane retry and /runs/:id for single-lane',
    (tester) async {
      final client = testClient(handler: (_) async => http.Response('{}', 200));
      await tester.pumpWidget(
        _routedApp(
          home: Scaffold(
            body: Builder(
              builder: (context) => Column(
                children: [
                  TextButton(
                    onPressed: () => showReviewActionFeedback(context, {
                      'done': [1, 2],
                      'skipped': [],
                      'run_id': 'run-lane-1',
                      'run_ids': ['run-lane-1', 'run-lane-2'],
                    }),
                    child: const Text('Multi'),
                  ),
                  TextButton(
                    onPressed: () => showReviewActionFeedback(context, {
                      'done': [1],
                      'skipped': [],
                      'run_id': 'run-single',
                    }),
                    child: const Text('Single'),
                  ),
                ],
              ),
            ),
          ),
          client: client,
          runDetail: (id) async => {
            'run_id': id,
            'kind': 'applications-selected',
            'state': 'ok',
            'running': false,
            'queued': false,
            'dry_run': true,
            'log_tail': [],
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Single'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(find.text('View progress'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(
        tester.widget<RunDetailScreen>(find.byType(RunDetailScreen)).runId,
        'run-single',
      );
      await tester.pageBack();
      await tester.pumpAndSettle();

      await tester.tap(find.text('Multi'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(find.text('View progress'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.text('all-runs'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}

// Review pass 3 (C7): with several lane runs, a job the server did not map must not be linked to the first lane.
void c7Tests() {
  test('a job without a mapping gets no run when several lanes started', () {
    final launch = ApplicationLaunch.fromResult(
      {
        'run_id': 'run-a',
        'run_ids': ['run-a', 'run-b'],
        'job_run_ids': {'1': 'run-a'},
      },
      [1, 2],
    );
    expect(launch.runIdFor(1), 'run-a');
    expect(launch.runIdFor(2), isNull);
  });

  test('lanes or job_run_ids that name a second run also stop the guess', () {
    final viaLanes = ApplicationLaunch.fromResult(
      {
        'run_id': 'run-a',
        'lanes': [
          {'run_id': 'run-a'},
          {'run_id': 'run-b'},
        ],
      },
      [1, 2],
    );
    expect(viaLanes.runIdFor(2), isNull);
    final viaMap = ApplicationLaunch.fromResult(
      {
        'run_id': 'run-a',
        'job_run_ids': {'1': 'run-b'},
      },
      [1, 2],
    );
    expect(viaMap.runIdFor(1), 'run-b');
    expect(viaMap.runIdFor(2), isNull);
  });

  test('an older server with one run still links every job to it', () {
    final launch = ApplicationLaunch.fromResult({'run_id': 'run-a'}, [1, 2]);
    expect(launch.runIdFor(1), 'run-a');
    expect(launch.runIdFor(2), 'run-a');
  });
}
