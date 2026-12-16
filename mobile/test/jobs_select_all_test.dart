import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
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

int _checked(WidgetTester tester) => tester
    .widgetList<Checkbox>(find.byType(Checkbox))
    .where((box) => box.value == true)
    .length;

void main() {
  test('canSelectJob is the card checkbox rule', () {
    expect(canSelectJob(_job(1)), isTrue);
    expect(canSelectJob(_job(2, status: 'applied')), isFalse);
    expect(canSelectJob({..._job(3), 'active_run_id': 'run-1'}), isFalse);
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
      (_) => [_job(1), _job(2), _job(3), _job(4, status: 'applied')],
    );
    expect(find.text('Select all'), findsOneWidget);
    expect(find.textContaining('selected'), findsNothing);

    await tester.tap(find.text('Select all'));
    await tester.pumpAndSettle();
    expect(find.text('3 selected'), findsOneWidget);
    expect(_checked(tester), 3);
    final applied = tester
        .widgetList<JobCard>(find.byType(JobCard))
        .singleWhere((card) => jobId(card.job) == 4);
    expect(applied.selected, isFalse, reason: 'unselectable card is skipped');
    expect(find.text('Clear selection'), findsOneWidget);
    expect(find.text('Select all'), findsNothing);

    await tester.tap(find.text('Clear selection'));
    await tester.pumpAndSettle();
    expect(find.textContaining('selected'), findsNothing);
    expect(_checked(tester), 0);
    expect(find.text('Select all'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('one manual pick still offers Select all for the rest', (
    tester,
  ) async {
    await _pumpJobs(tester, (_) => [_job(1), _job(2)]);
    await tester.tap(find.byType(Checkbox).first);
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
    expect(find.text('Select all'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('changing page clears a Select all selection', (tester) async {
    await _pumpJobs(
      tester,
      (offset) => offset == 0 ? [_job(1), _job(2)] : [_job(31), _job(32)],
    );
    await tester.tap(find.text('Select all'));
    await tester.pumpAndSettle();
    expect(find.text('2 selected'), findsOneWidget);
    await tester.ensureVisible(find.text('Next page'));
    await tester.tap(find.text('Next page'));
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
          final ids = (jsonDecode(request.body)['job_ids'] as List)
              .cast<int>();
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
                      'reason':
                          'The application limit for this route has been reached for this run.',
                    },
                ],
              },
            }),
            200,
          );
        },
      );
      await tester.tap(find.text('Select all'));
      await tester.pumpAndSettle();
      expect(find.text('30 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump(const Duration(milliseconds: 400));
      await tester.ensureVisible(
        find.byKey(const ValueKey('confirm-application')),
      );
      await tester.pump(const Duration(milliseconds: 400));
      await tester.tap(find.byKey(const ValueKey('confirm-application')));
      await tester.pumpAndSettle();
      expect(calls, hasLength(1));
      expect(calls.single['job_ids'], hasLength(30));
      expect(calls.single['dry_run'], isTrue);
      expect(find.textContaining('25 skipped.'), findsOneWidget);
      expect(find.text('25 selected'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
