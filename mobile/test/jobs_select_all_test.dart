import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show sampleJob, testApp, testClient;

Map<String, dynamic> _job(int id, {String status = 'scored'}) => {
  ...sampleJob,
  'id': id,
  'title': 'Role $id',
  'company': 'Company $id',
  'status': status,
};

Future<void> _pumpJobs(
  WidgetTester tester,
  List<Map<String, dynamic>> Function(int offset) page, {
  Future<http.Response> Function(http.Request)? handler,
}) async {
  tester.view.physicalSize = const Size(900, 4000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    testApp(
      const JobsScreen(),
      client: handler == null ? null : testClient(handler: handler),
      jobs: (filter) async => {
        'jobs': page(filter.offset),
        'total': 60,
        'offset': filter.offset,
        'has_more': filter.offset == 0,
        'next_offset': 30,
      },
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> _selectAll(WidgetTester tester) async {
  final start = find.text('Select several');
  if (start.evaluate().isNotEmpty) {
    await tester.tap(start);
    await tester.pumpAndSettle();
  }
  await tester.tap(find.text('Select all'));
}

int _checked(WidgetTester tester) => tester
    .widgetList<NrCheck>(find.byType(NrCheck))
    .where((box) => box.value == true)
    .length;

void main() {
  test('canSelectJob is the card checkbox rule', () {
    expect(canSelectJob(_job(1)), isTrue);
    expect(canSelectJob(_job(2, status: 'applied')), isFalse);
    expect(canSelectJob({..._job(3), 'active_run_id': 'run-1'}), isFalse);
    expect(canSelectJob(_job(5, status: 'form_submitted')), isFalse);
    expect(jobHasUncertainOutcome(_job(5, status: 'form_submitted')), isTrue);
    expect(jobNeedsReview(_job(5, status: 'form_submitted')), isTrue);
    expect(
      canSelectJob({..._job(4, status: 'applied'), 'need': 'answer'}),
      isTrue,
    );
  });

  testWidgets('Select all selects every selectable card and toggles to clear', (
    tester,
  ) async {
    await _pumpJobs(
      tester,
      (_) => [
        _job(1),
        _job(2),
        _job(3),
        _job(4, status: 'applied'),
        _job(5, status: 'form_submitted'),
      ],
    );
    expect(find.byType(NrCheck), findsNothing);
    expect(find.textContaining('selected'), findsNothing);

    await _selectAll(tester);
    await tester.pumpAndSettle();
    expect(find.text('3 selected'), findsOneWidget);
    expect(_checked(tester), 3);
    final applied = tester
        .widgetList<JobCard>(find.byType(JobCard))
        .singleWhere((card) => jobId(card.job) == 4);
    expect(applied.selected, isFalse, reason: 'unselectable card is skipped');
    final legacySubmitted = tester
        .widgetList<JobCard>(find.byType(JobCard))
        .singleWhere((card) => jobId(card.job) == 5);
    expect(
      legacySubmitted.selected,
      isFalse,
      reason: 'legacy form_submitted card is uncertain and unselectable',
    );
    // A job that cannot be selected has no box to tick at all.
    expect(
      find.descendant(
        of: find.byWidget(legacySubmitted),
        matching: find.byType(NrCheck),
      ),
      findsNothing,
    );
    expect(find.text('Clear selection'), findsOneWidget);
    expect(find.text('Select all'), findsNothing);

    await tester.tap(find.text('Clear selection'));
    await tester.pumpAndSettle();
    // Still selecting, with nothing ticked.
    expect(find.text('0 selected'), findsOneWidget);
    expect(_checked(tester), 0);
    expect(find.text('Select all'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('one manual pick still offers Select all for the rest', (
    tester,
  ) async {
    await _pumpJobs(tester, (_) => [_job(1), _job(2)]);
    await tester.longPress(find.byType(JobCard).first);
    await tester.pumpAndSettle();
    expect(find.text('1 selected'), findsOneWidget);
    expect(find.text('Select all'), findsOneWidget);
    await tester.tap(find.text('Select all'));
    await tester.pumpAndSettle();
    expect(find.text('2 selected'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('no Select all when no card on the page can be selected', (
    tester,
  ) async {
    await _pumpJobs(tester, (_) => [_job(4, status: 'applied')]);
    expect(find.text('Select several'), findsNothing);
    expect(find.text('Select all'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('changing page clears a Select all selection', (tester) async {
    await _pumpJobs(
      tester,
      (offset) => offset == 0 ? [_job(1), _job(2)] : [_job(31), _job(32)],
    );
    await _selectAll(tester);
    await tester.pumpAndSettle();
    expect(find.text('2 selected'), findsOneWidget);
    await tester.ensureVisible(find.text('Next'));
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    expect(find.text('Role 31'), findsOneWidget);
    expect(find.textContaining('selected'), findsNothing);
    expect(_checked(tester), 0);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'a full page goes in one apply call; per-route limit skips use the existing feedback',
    (tester) async {
      final calls = <Map<String, dynamic>>[];
      final page = [for (var id = 1; id <= 30; id++) _job(id)];
      await _pumpJobs(
        tester,
        (_) => page,
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          final ids = (jsonDecode(request.body)['job_ids'] as List).cast<int>();
          calls.add(jsonDecode(request.body) as Map<String, dynamic>);
          return http.Response(
            jsonEncode({
              'tool': 'apply_to_jobs',
              'is_error': false,
              'result': {
                'run_id': 'apply-page',
                'jobs': 5,
                'routes': [
                  for (final id in ids.take(5))
                    {'job_id': id, 'application_method': 'linkedin'},
                ],
                'skipped': [
                  for (final id in ids.skip(5))
                    {
                      'job_id': id,
                      'reason': 'The application limit for this route has been reached for this run.',
                    },
                ],
              },
            }),
            200,
          );
        },
      );
      await _selectAll(tester);
      await tester.pumpAndSettle();
      expect(find.text('30 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await tester.ensureVisible(
        find.byKey(const ValueKey('test-first-button')),
      );
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(find.byKey(const ValueKey('test-first-button')));
      await tester.pumpAndSettle();
      expect(calls, hasLength(1));
      expect(calls.single['job_ids'], hasLength(30));
      expect(calls.single['dry_run'], isTrue);
      expect(find.textContaining('25 skipped.'), findsOneWidget);
      expect(find.text('25 selected'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'refreshing disjoint pages reconciles selection and drops applied or running jobs',
    (tester) async {
      var round = 0;
      await _pumpJobs(tester, (_) {
        if (round < 4) {
          final base = round * 30 + 1;
          return [for (var i = 0; i < 30; i++) _job(base + i)];
        }
        return [
          _job(91),
          _job(92, status: 'applied'),
          {..._job(93), 'application_state': 'running', 'active_run_id': 'r1'},
        ];
      });

      for (var i = 0; i < 4; i++) {
        await _selectAll(tester);
        await tester.pumpAndSettle();
        expect(find.text('30 selected'), findsOneWidget);
        round++;
        // Pulling the list down refreshes it, also while selecting.
        unawaited(
          tester
              .state<RefreshIndicatorState>(find.byType(RefreshIndicator))
              .show(),
        );
        await tester.pumpAndSettle();
        if (i < 3) {
          expect(find.textContaining('selected'), findsNothing);
          expect(_checked(tester), 0);
        }
      }
      // After round 4 (91..93 with 92 applied and 93 running), 91 stays selected
      // and 92..120 are dropped.
      expect(find.text('1 selected'), findsOneWidget);
      expect(_checked(tester), 1);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'more than 100 selected jobs are blocked before review or apply',
    (tester) async {
      final calls = <http.Request>[];
      await _pumpJobs(
        tester,
        (_) => [for (var id = 1; id <= 105; id++) _job(id)],
        handler: (request) async {
          if (request.method == 'GET' && request.url.path == '/api/v1/review') {
            return http.Response('{"items":[]}', 200);
          }
          calls.add(request);
          return http.Response('{"profile":{}}', 200);
        },
      );
      await _selectAll(tester);
      await tester.pumpAndSettle();
      expect(find.text('105 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.text('Review your next move'), findsNothing);
      expect(find.textContaining('100'), findsWidgets);
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox());

      // Also verify GlobalSearchScreen blocks >100 before opening review/apply.
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path == '/api/v1/profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (request.url.path == '/api/v1/runs/search-105') {
                return http.Response(
                  '{"state":"ok","running":false,"queued":false}',
                  200,
                );
              }
              final tool = request.url.path.split('/').last;
              if (tool == 'apply_to_jobs') calls.add(request);
              final data = switch (tool) {
                'global_search' => {'run_id': 'search-105'},
                'search_results' => {
                  'jobs': [for (var id = 1; id <= 105; id++) _job(id)],
                },
                _ => <String, dynamic>{},
              };
              return http.Response(
                jsonEncode({'tool': tool, 'is_error': false, 'result': data}),
                200,
              );
            },
          ),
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
      expect(find.text('105 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.text('Review your next move'), findsNothing);
      expect(find.textContaining('100'), findsWidgets);
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'N14: filtering out a selected job drops it so Review selected sends only visible ids',
    (tester) async {
      final applyPayloads = <Map<String, dynamic>>[];
      await _pumpJobs(
        tester,
        (_) => [_job(11), _job(22)],
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          if (request.url.path.endsWith('/apply_to_jobs')) {
            applyPayloads.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response(
              jsonEncode({
                'tool': 'apply_to_jobs',
                'is_error': false,
                'result': {
                  'run_id': 'apply-1',
                  'routes': [
                    {'job_id': 22, 'application_method': 'linkedin'},
                  ],
                  'skipped': [],
                },
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.tap(find.byKey(const ValueKey('jobs-search')));
      await tester.pumpAndSettle();
      await tester.longPress(find.text('Role 11'));
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);

      final filterField = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.hintText == 'Search these jobs',
      );
      await tester.enterText(filterField, 'Company 22');
      await tester.pumpAndSettle();

      expect(find.textContaining('selected'), findsNothing);

      await tester.longPress(find.text('Role 22'));
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);

      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await tester.ensureVisible(
        find.byKey(const ValueKey('test-first-button')),
      );
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(find.byKey(const ValueKey('test-first-button')));
      await tester.pumpAndSettle();

      expect(applyPayloads.single['job_ids'], [22]);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
