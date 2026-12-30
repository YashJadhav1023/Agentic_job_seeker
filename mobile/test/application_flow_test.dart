import 'dart:convert';

import 'package:agentic_job_seeker/models/application_launch.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/application_outcome_review.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart'
    show sampleJob, sampleStatus, testApp, testClient;

final secondJob = <String, dynamic>{
  ...sampleJob,
  'id': 18,
  'title': 'Mobile Engineer',
  'company': 'Sample Labs',
};

Future<void> confirmPreview(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const ValueKey('test-first-button')));
  await tester.pump(const Duration(milliseconds: 400));
  await tester.tap(find.byKey(const ValueKey('test-first-button')));
  await tester.pumpAndSettle();
}

void main() {
  test('only accepted requested routes become pending; known submissions stay blocked', () {
    final launch = ApplicationLaunch.fromResult(
      {
        'routes': [
          {'job_id': 17},
          {'job_id': 999},
        ],
        'skipped': [
          {'job_id': 18, 'reason': 'Session needs reconnecting'},
        ],
      },
      [17, 18],
    );
    expect(launch.acceptedIds, {17});
    expect(launch.skipped, hasLength(1));
    expect(
      ApplicationLaunch.fromResult(
        {'skipped': launch.skipped},
        [17, 18],
        failed: true,
      ).acceptedIds,
      isEmpty,
    );
    expect(
      canApplyToJob({...sampleJob, 'application_state': 'already_applied'}),
      isFalse,
    );
    expect(
      canApplyToJob({...sampleJob, 'application_state': 'needs_review'}),
      isFalse,
    );
    expect(
      canApplyToJob({
        ...sampleJob,
        'status': 'form_unconfirmed',
        'application_state': 'reviewed_not_submitted',
      }),
      isTrue,
    );
  });

  for (final discover in [false, true]) {
    testWidgets(
      '${discover ? 'Discover' : 'Applications'} keeps partially skipped jobs available',
      (tester) async {
        tester.view.physicalSize = const Size(900, 1500);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final calls = <http.Request>[];
        final client = testClient(
          handler: (request) async {
            if (request.url.path == '/api/v1/profile') {
              return http.Response('{"profile":{}}', 200);
            }
            if (request.url.path == '/api/v1/runs/search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            final tool = request.url.path.split('/').last;
            if (tool == 'apply_to_jobs') calls.add(request);
            final data = switch (tool) {
              'global_search' => {'run_id': 'search-fixture'},
              'search_results' => {
                'jobs': [sampleJob, secondJob],
              },
              'apply_to_jobs' => {
                'run_id': 'apply-partial',
                'jobs': 1,
                'routes': [
                  {'job_id': 17, 'application_method': 'linkedin'},
                ],
                'skipped': [
                  {'job_id': 18, 'reason': 'Session needs reconnecting'},
                ],
              },
              _ => <String, dynamic>{},
            };
            return http.Response(
              jsonEncode({'tool': tool, 'is_error': false, 'result': data}),
              200,
            );
          },
        );
        await tester.pumpWidget(
          testApp(
            discover ? const GlobalSearchScreen() : const JobsScreen(),
            client: client,
            jobs: (_) async => {
              'jobs': [sampleJob, secondJob],
              'total': 2,
              'has_more': false,
            },
          ),
        );
        await tester.pumpAndSettle();
        if (discover) {
          await tester.ensureVisible(find.text('Find jobs'));
          await tester.tap(find.text('Find jobs'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Select several'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Select all'));
          await tester.pumpAndSettle();
          expect(find.text('2 selected'), findsOneWidget);
          await tester.tap(find.text('Review selected'));
        } else {
          // A long press starts selecting; then the whole row is the target.
          await tester.longPress(find.byType(JobCard).first);
          await tester.pumpAndSettle();
          await tester.tap(find.byType(JobCard).last);
          await tester.pumpAndSettle();
          await tester.tap(find.text('Review selected'));
        }
        await tester.pump(const Duration(milliseconds: 400));
        await confirmPreview(tester);
        expect(calls, hasLength(1));
        expect(jsonDecode(calls.single.body), {
          'job_ids': [17, 18],
          'dry_run': true,
        });
        final cards = tester.widgetList<JobCard>(find.byType(JobCard));
        final accepted = cards.singleWhere((card) => jobId(card.job) == 17);
        final skipped = cards.singleWhere((card) => jobId(card.job) == 18);
        expect(canApplyToJob(accepted.job), isFalse);
        expect(jobState(accepted.job), 'queued');
        expect(canApplyToJob(skipped.job), isTrue);
        expect(skipped.selected, isTrue);
        expect(find.textContaining('1 skipped.'), findsOneWidget);
        await tester.tap(find.text('Review skipped'));
        await tester.pumpAndSettle();
        expect(find.text('Session needs reconnecting'), findsOneWidget);
        await tester.tap(find.text('Back to applications'));
        await tester.pumpAndSettle();
        await tester.pumpWidget(const SizedBox());
      },
    );
  }

  testWidgets('all-skipped error keeps the job usable and shows its reason', (
    tester,
  ) async {
    await tester.pumpWidget(
      testApp(
        const JobsScreen(),
        client: testClient(
          handler: (_) async => http.Response(
            jsonEncode({
              'tool': 'apply_to_jobs',
              'is_error': true,
              'result': {
                'error': 'None of the selected jobs are ready.',
                'jobs': 0,
                'skipped': [
                  {'job_id': 17, 'reason': 'Missing signed-in session'},
                ],
              },
            }),
            200,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byType(JobCard));
    await tester.tap(find.byType(JobCard));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Apply'));
    await tester.pumpAndSettle();
    await confirmPreview(tester);
    expect(find.textContaining('No application task started.'), findsOneWidget);
    expect(find.textContaining('Missing signed-in session'), findsOneWidget);
    expect(
      canApplyToJob(tester.widget<JobCard>(find.byType(JobCard)).job),
      isTrue,
    );
    await tester.pumpWidget(const SizedBox());
  });

  for (final outcome in ['applied', 'not_submitted']) {
    testWidgets('verified $outcome requires confirmation and never retries', (
      tester,
    ) async {
      final calls = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          const Scaffold(
            body: Padding(
              padding: EdgeInsets.all(20),
              child: ApplicationOutcomeReview(jobId: 17, taskId: 25),
            ),
          ),
          client: testClient(
            handler: (request) async {
              calls.add(request);
              return http.Response(
                jsonEncode({
                  'tool': 'review_application',
                  'is_error': false,
                  'result': {
                    'reviewed': true,
                    'application_state': outcome == 'applied'
                        ? 'already_applied'
                        : 'reviewed_not_submitted',
                  },
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(
        find.text(
          outcome == 'applied'
              ? 'I found a submitted application'
              : 'I confirmed it was not submitted',
        ),
      );
      await tester.pumpAndSettle();
      final confirm = find.byKey(const ValueKey('confirm-reviewed-outcome'));
      expect(tester.widget<FilledButton>(confirm).onPressed, isNull);
      expect(calls, isEmpty);
      await tester.tap(find.byType(CheckboxListTile));
      await tester.enterText(
        find.byType(TextField),
        'Checked employer history',
      );
      await tester.ensureVisible(confirm);
      await tester.pumpAndSettle();
      await tester.tap(confirm);
      await tester.pumpAndSettle();
      expect(calls, hasLength(1));
      expect(calls.single.url.path, '/api/v1/tools/review_application');
      expect(jsonDecode(calls.single.body), {
        'job_id': 17,
        'task_id': 25,
        'outcome': outcome,
        'note': 'Checked employer history',
      });
      expect(
        tester
            .widgetList<OutlinedButton>(find.byType(OutlinedButton))
            .every((button) => button.onPressed == null),
        isTrue,
      );
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets(
    'Jobs selection bar stays tappable while the practice run snackbar shows',
    (tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final router = buildRouter(initialLocation: '/jobs');
      addTearDown(router.dispose);
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/profile') {
            return http.Response('{"profile":{}}', 200);
          }
          final tool = request.url.path.split('/').last;
          final data = switch (tool) {
            'apply_to_jobs' => {
              'run_id': 'apply-partial',
              'jobs': 1,
              'routes': [
                {'job_id': 17, 'application_method': 'linkedin'},
              ],
              'skipped': [
                {'job_id': 18, 'reason': 'Session needs reconnecting'},
              ],
            },
            _ => <String, dynamic>{},
          };
          return http.Response(
            jsonEncode({'tool': tool, 'is_error': false, 'result': data}),
            200,
          );
        },
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith((ref) async => sampleStatus),
            attentionProvider.overrideWith((ref) async => []),
            queueProvider.overrideWith(
              (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
            ),
            runsProvider.overrideWith((ref) async => []),
            jobsProvider.overrideWith(
              (ref, filter) async => {
                'jobs': [sampleJob, secondJob],
                'total': 2,
                'offset': 0,
                'limit': 30,
                'has_more': false,
              },
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Select all'));
      await tester.pumpAndSettle();
      expect(find.text('2 selected'), findsOneWidget);
      await tester.tap(find.text('Review selected'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      // Both choices are pinned: no scrolling past the job list to reach them.
      for (final key in ['apply-now-button', 'test-first-button']) {
        expect(find.byKey(ValueKey(key)).hitTestable(), findsOneWidget);
      }
      await confirmPreview(tester);

      expect(find.textContaining('Practice run started.'), findsOneWidget);
      expect(find.text('Review skipped'), findsOneWidget);
      expect(find.text('1 selected'), findsOneWidget);
      final cancel = find.byKey(const ValueKey('jobs-cancel-select'));
      expect(cancel.hitTestable(), findsOneWidget);
      expect(find.text('Review selected').hitTestable(), findsOneWidget);

      await tester.tap(cancel);
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('bottom navigation bar gets no top system padding', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    tester.view.padding = const FakeViewPadding(top: 48, bottom: 24);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPadding);

    final router = buildRouter(initialLocation: '/jobs');
    addTearDown(router.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          statusProvider.overrideWith((ref) async => sampleStatus),
          attentionProvider.overrideWith((ref) async => []),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith((ref) async => []),
          jobsProvider.overrideWith(
            (ref, filter) async => {
              'jobs': [sampleJob],
              'total': 1,
              'offset': 0,
              'limit': 30,
              'has_more': false,
            },
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();

    final navFinder = find.byType(NextRoleNavBar);
    final navContext = tester.element(navFinder);
    expect(MediaQuery.paddingOf(navContext).top, 0);
    expect(tester.getSize(navFinder).height, NextRoleNavBar.height + 24);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('keyboard leaves no shell gap below active Jobs screen', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetViewInsets);

    final router = buildRouter(initialLocation: '/jobs');
    addTearDown(router.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          statusProvider.overrideWith((ref) async => sampleStatus),
          attentionProvider.overrideWith((ref) async => []),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith((ref) async => []),
          jobsProvider.overrideWith(
            (ref, filter) async => {
              'jobs': [sampleJob],
              'total': 1,
              'offset': 0,
              'limit': 30,
              'has_more': false,
            },
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();

    await tester.longPress(find.byType(JobCard).first);
    await tester.pumpAndSettle();
    expect(find.text('1 selected'), findsOneWidget);

    tester.view.viewInsets = const FakeViewPadding(bottom: 300);
    await tester.pumpAndSettle();

    final innerScaffold = find.descendant(
      of: find.byType(JobsScreen),
      matching: find.byType(Scaffold),
    );
    final selectionBar = find
        .ancestor(
          of: find.text('Review selected'),
          matching: find.byType(NrActionBar),
        )
        .first;
    // With 300px keyboard inset on a 915px screen, the inner Scaffold and its
    // selection bar end flush at 615 (not 615 - NavigationBar height).
    expect(tester.getRect(innerScaffold).bottom, 615);
    expect(tester.getRect(selectionBar).bottom, 615);
    expect(MediaQuery.viewInsetsOf(tester.element(selectionBar)).bottom, 0);

    await tester.pumpWidget(const SizedBox());
  });
}
