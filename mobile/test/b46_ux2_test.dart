import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/queue_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const _workday = 'https://rackspace.wd1.myworkdayjobs.com/job/R-1';
const _indeed = 'https://in.indeed.com/viewjob?jk=abcdef1234567890';

Map<String, dynamic> _companySiteJob({int id = 950, String url = _workday}) => {
  'id': id,
  'job_id': id,
  'task_id': 700 + id,
  'title': 'GCP Cloud Administrator',
  'company': 'Rackspace Technology',
  'location': 'Bengaluru',
  'platform': 'career',
  'status': 'scored',
  'application_state': 'needs_review',
  'need': 'company_site',
  'url': _indeed,
  'apply_url': url,
  'reason': 'Workday did not open an application form for the bot.',
  'application_outcome': {
    'status': 'no_form',
    'submission_attempted': false,
    'reason': 'Workday did not open an application form for the bot.',
  },
  'display': {
    'state': 'company_site',
    'label': 'Apply on company site',
    'action': 'open_site',
    'url': url,
  },
};

void _setPhoneViewport(WidgetTester tester, {double height = 1600}) {
  tester.view.physicalSize = Size(480, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets(
    'Jobs screen shows four tabs only, no status dropdown, no need chips, keeps search and Needs review bulk actions',
    (tester) async {
      _setPhoneViewport(tester, height: 1800);
      final seenFilters = <JobFilter>[];
      final reviewItems = <Map<String, dynamic>>[
        {
          'job_id': 1,
          'task_id': 11,
          'title': 'Retryable Job',
          'company': 'RetryCo',
          'platform': 'career',
          'need': 'error',
          'status': 'scored',
          'application_state': 'retryable',
          'display': {
            'state': 'retryable',
            'label': 'Will retry later',
            'action': 'retry',
            'url': '',
          },
        },
        {
          'job_id': 2,
          'task_id': 12,
          'title': 'Check Sent Job',
          'company': 'CheckCo',
          'platform': 'career',
          'need': 'check_sent',
          'status': 'form_unconfirmed',
          'application_state': 'form_unconfirmed',
          'display': {
            'state': 'check_sent',
            'label': 'Check if sent',
            'action': 'confirm_sent',
            'url': '',
          },
        },
      ];
      final client = testClient(handler: (_) async => http.Response('{}', 200));
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            attentionProvider.overrideWith((ref) async => const []),
            reviewProvider.overrideWith(
              (ref) async => {
                'items': reviewItems,
                'counts': {'error': 1, 'check_sent': 1},
              },
            ),
            jobsProvider.overrideWith((ref, filter) async {
              seenFilters.add(filter);
              if (filter.status == 'to_apply_group') {
                return {
                  'jobs': [
                    {
                      'id': 10,
                      'title': 'Previewed Role',
                      'company': 'PreviewCo',
                      'status': 'previewed',
                      'application_state': 'previewed',
                      'display': {
                        'state': 'previewed',
                        'label': 'Preview only',
                        'action': 'apply',
                        'url': '',
                      },
                    },
                  ],
                  'total': 1,
                };
              }
              if (filter.status == 'applied_group') {
                return {
                  'jobs': [
                    {
                      'id': 11,
                      'title': 'Emailed Role',
                      'company': 'EmailCo',
                      'status': 'emailed',
                      'application_state': 'emailed',
                      'display': {
                        'state': 'emailed',
                        'label': 'Emailed HR',
                        'action': 'view',
                        'url': '',
                      },
                    },
                  ],
                  'total': 1,
                };
              }
              if (filter.status == jobsArchivedGroup) {
                return {
                  'jobs': [
                    {
                      'id': 12,
                      'title': 'Skipped Role',
                      'company': 'SkipCo',
                      'status': 'skip',
                      'application_state': 'skip',
                    },
                  ],
                  'total': 1,
                };
              }
              return {'jobs': const [], 'total': 0};
            }),
          ],
          child: const MaterialApp(home: JobsScreen()),
        ),
      );
      await tester.pumpAndSettle();

      // Exactly 4 tabs.
      expect(find.bySemanticsLabel('To apply, 1'), findsOneWidget);
      expect(find.bySemanticsLabel('Need you, 2'), findsOneWidget);
      expect(find.bySemanticsLabel('Applied, 1'), findsOneWidget);
      expect(find.bySemanticsLabel('Skipped, 1'), findsOneWidget);
      expect(find.byKey(const ValueKey('jobs-stage:all')), findsNothing);
      expect(find.byKey(const ValueKey('jobs-stage:previewed')), findsNothing);
      expect(find.byKey(const ValueKey('jobs-stage:emailed')), findsNothing);
      expect(find.byKey(const ValueKey('jobs-stage:failed')), findsNothing);

      // No status dropdown.
      expect(find.byType(DropdownButtonFormField<String>), findsNothing);

      // Previewed job is in To apply with "Practice, not sent".
      expect(find.text('Previewed Role'), findsOneWidget);
      expect(find.text('Practice, not sent'), findsOneWidget);

      // Search opens from the header.
      await tester.tap(find.byKey(const ValueKey('jobs-search')));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsOneWidget);

      // Applied includes emailed jobs.
      await tester.ensureVisible(
        find.byKey(const ValueKey('jobs-stage:applied')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('jobs-stage:applied')));
      await tester.pumpAndSettle();
      expect(find.text('Emailed Role'), findsOneWidget);

      // Skipped tab shows skipped jobs.
      await tester.ensureVisible(
        find.byKey(const ValueKey('jobs-stage:skipped')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('jobs-stage:skipped')));
      await tester.pumpAndSettle();
      expect(find.text('Skipped Role'), findsOneWidget);

      // Needs review has NO need chips and KEEPS bulk actions.
      await tester.tap(find.byKey(const ValueKey('jobs-stage:review')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('review-category-chips')), findsNothing);
      expect(find.text('Retryable Job'), findsOneWidget);
      expect(find.text('Check Sent Job'), findsOneWidget);

      // Select retryable job -> Retry, Mark applied, Skip (bulk bar).
      await tester.longPress(find.text('Retryable Job'));
      await tester.pumpAndSettle();
      expect(find.text('Retry'), findsWidgets);
      expect(find.text('Mark applied'), findsOneWidget);
      expect(find.text('Skip'), findsOneWidget);

      // Deselect retryable, select check_sent -> Not sent, Mark applied, Skip.
      await tester.tap(find.text('Retryable Job'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Check Sent Job'));
      await tester.pumpAndSettle();
      expect(find.text('Not sent'), findsOneWidget);
      expect(find.text('Mark applied'), findsOneWidget);
      expect(find.text('Skip'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'company site job gets Open company site (never Retry), no second button set, one link button',
    (tester) async {
      _setPhoneViewport(tester, height: 1400);
      final job = _companySiteJob();
      expect(jobPrimaryAction(job).label, 'Open company site');
      expect(jobPrimaryAction(job).action, 'open_site');
      expect(jobPrimaryAction(job).url, _workday);

      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  JobCard(job: job),
                  Builder(
                    builder: (context) => ElevatedButton(
                      onPressed: () => showJobDetails(context, job),
                      child: const Text('Open sheet'),
                    ),
                  ),
                ],
              ),
            ),
          ),
          client: testClient(handler: (_) async => http.Response('{}', 200)),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Apply on company site'), findsOneWidget);
      expect(find.text('Retry'), findsNothing);
      expect(find.text('Apply myself'), findsNothing);

      // Open details sheet -> no second button set, no second link button.
      await tester.tap(find.text('Open sheet'));
      await tester.pumpAndSettle();
      expect(find.text('Open company site'), findsWidgets);
      // Build 75: owner requested a secondary Retry option inside company_site review sheets.
      expect(find.widgetWithText(NrListRow, 'Retry'), findsOneWidget);
      expect(find.text('Apply myself'), findsNothing);
      expect(find.text('Open original posting'), findsNothing);
      expect(find.text('Open posting'), findsNothing);
      expect(find.text('Review application'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Apply box has Apply now and Practice first (sends nothing) instead of Preview switch',
    (tester) async {
      bool? pickedLive;
      bool? pickedTest;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Builder(
              builder: (context) => Column(
                children: [
                  ElevatedButton(
                    onPressed: () async {
                      pickedLive = await reviewApplications(context, [
                        {
                          'id': 1,
                          'title': 'DevOps',
                          'company': 'Acme',
                          'application_method': 'career',
                        },
                      ]);
                    },
                    child: const Text('Open live'),
                  ),
                  ElevatedButton(
                    onPressed: () async {
                      pickedTest = await reviewApplications(context, [
                        {
                          'id': 1,
                          'title': 'DevOps',
                          'company': 'Acme',
                          'application_method': 'career',
                        },
                      ]);
                    },
                    child: const Text('Open test'),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open live'));
      await tester.pumpAndSettle();
      expect(find.byType(SwitchListTile), findsNothing);
      expect(find.text('Preview before submitting'), findsNothing);
      expect(find.text('Apply now'), findsOneWidget);
      expect(find.text('Practice first (sends nothing)'), findsOneWidget);
      await tester.tap(find.text('Apply now'));
      await tester.pumpAndSettle();
      expect(pickedLive, isFalse);

      await tester.tap(find.text('Open test'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Practice first (sends nothing)'));
      await tester.pumpAndSettle();
      expect(pickedTest, isTrue);
    },
  );

  testWidgets(
    'Runs uses Waiting/Running/Done/Stopped/Failed (never Needs review), one summary line, and Open job opens job sheet',
    (tester) async {
      _setPhoneViewport(tester, height: 2200);
      final runs = <Map<String, dynamic>>[
        {
          'run_id': 'run-1',
          'kind': 'selected-apply',
          'state': 'ok',
          'outcome_summary': {
            'applications_submitted': 1,
            'applications_needing_review': 2,
          },
          'application_outcomes': [
            {
              'job_id': 950,
              'task_id': 1,
              'title': 'Rackspace Role',
              'company': 'Rackspace',
              'state': 'needs_review',
              'status': 'no_form',
              'display': {
                'state': 'company_site',
                'label': 'Apply on company site',
                'action': 'open_site',
                'url': _workday,
              },
            },
          ],
        },
        {
          'run_id': 'run-q',
          'kind': 'career',
          'state': 'queued',
          'queued': true,
        },
      ];
      expect(runPhase(runs.first), 'finished');
      expect(runOutcomeText(runs.first), '1 applied, 2 need you');

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(handler: (_) async => http.Response('{}', 200)),
            ),
            runsProvider.overrideWith((ref) async => runs),
          ],
          child: const MaterialApp(home: RunsScreen()),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(RegExp('Done')), findsOneWidget);
      expect(find.text('Needs review'), findsNothing);
      expect(find.text('1 applied, 2 need you'), findsOneWidget);
      expect(find.text('1 task is waiting to start'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());

      // Run detail: Open job replaces Answer now / Review application / Review pending actions.
      final detailRun = {
        ...runs.first,
        'outcome_summary': {
          'applications_submitted': 1,
          'applications_needing_review': 2,
          'details': {
            'discovered_jobs': [
              {'id': 42, 'title': 'Discovered Role', 'company': 'FoundCo'},
            ],
            'held_count': 1,
            'held_jobs': [
              {
                'job_id': 43,
                'title': 'Held Role',
                'company': 'HoldCo',
                'reason': 'Daily cap reached',
              },
            ],
          },
        },
      };
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(handler: (_) async => http.Response('{}', 200)),
            ),
            runDetailProvider('run-1').overrideWith((ref) async => detailRun),
            attentionProvider.overrideWith((ref) async => const []),
            reviewProvider.overrideWith(
              (ref) async => {'items': const [], 'counts': const {}},
            ),
            statusProvider.overrideWith((ref) async => const {}),
            profileProvider.overrideWith((ref) async => const {}),
          ],
          child: const MaterialApp(home: RunDetailScreen(runId: 'run-1')),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Done'), findsOneWidget);
      expect(find.text('Needs review'), findsNothing);
      expect(find.text('Answer now'), findsNothing);
      expect(find.text('Review application'), findsNothing);
      expect(find.text('Review pending actions'), findsNothing);

      // The application row itself opens the job.
      await tester.ensureVisible(find.text('Rackspace Role'));
      await tester.tap(find.text('Rackspace Role'));
      await tester.pumpAndSettle();
      expect(
        find.descendant(
          of: find.byType(BottomSheet),
          matching: find.text('Rackspace Role'),
        ),
        findsOneWidget,
      );
      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();

      // Tap discovered row -> opens job details bottom sheet.
      await tester.ensureVisible(find.text('Discovered Role'));
      await tester.tap(find.text('Discovered Role'));
      await tester.pumpAndSettle();
      expect(find.text('How it applies'), findsOneWidget);
      Navigator.of(tester.element(find.text('How it applies'))).pop();
      await tester.pumpAndSettle();

      // Tap held job row -> opens job details bottom sheet.
      await tester.ensureVisible(find.text('Held jobs (1)'));
      await tester.tap(find.text('Held jobs (1)'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Held Role'));
      await tester.tap(find.text('Held Role'));
      await tester.pumpAndSettle();
      expect(find.text('How it applies'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Schedule renames Edit Features to Edit and keeps Run all daily tasks now',
    (tester) async {
      _setPhoneViewport(tester, height: 1400);
      final client = testClient(
        handler: (req) async {
          if (req.url.path.endsWith('/alarm_list')) {
            return http.Response(
              jsonEncode({
                'tool': 'alarm_list',
                'is_error': false,
                'result': {
                  'alarms': [
                    {
                      'id': 'al-1',
                      'label': 'Morning search',
                      'time': '09:00',
                      'days': ['mon'],
                      'tasks': ['global_search'],
                      'enabled': true,
                      'dry_run': true,
                    },
                  ],
                  'tasks': {'global_search': 'Search jobs'},
                },
              }),
              200,
            );
          }
          return http.Response(
            jsonEncode({'tool': 'hub_status', 'is_error': false, 'result': {}}),
            200,
          );
        },
      );
      await tester.pumpWidget(testApp(const ScheduleScreen(), client: client));
      await tester.pumpAndSettle();
      expect(find.text('Run all daily tasks now'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('alarm-menu:al-1')));
      await tester.pumpAndSettle();
      expect(find.text('Edit'), findsOneWidget);
      expect(find.text('Edit Features'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('QueueBanner says Open Activity, not Open Progress', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          queueProvider.overrideWith(
            (ref) async => {
              'running': [
                {'run_id': 'r1'},
              ],
              'queued': const [],
              'max_parallel': 2,
            },
          ),
        ],
        child: const MaterialApp(home: Scaffold(body: QueueBanner())),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Open Activity'), findsOneWidget);
    expect(find.textContaining('Open Progress'), findsNothing);
  });

  testWidgets(
    'Home shows one N jobs need review card matching Jobs tab and nav dot, with timed bot questions on top',
    (tester) async {
      _setPhoneViewport(tester, height: 1800);
      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);
      final reviewData = {
        'items': [
          for (var i = 1; i <= 3; i++)
            {
              'job_id': i,
              'task_id': 100 + i,
              'title': 'Review Role $i',
              'company': 'Acme $i',
              'need': 'error',
            },
        ],
        'counts': {'error': 3},
      };
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(handler: (_) async => http.Response('{}', 200)),
            ),
            statusProvider.overrideWith(
              (ref) async => {
                'candidate': 'Yash',
                'resume': {'exists': true},
                'login_sessions_saved': {
                  'linkedin': true,
                  'naukri': true,
                  'indeed': true,
                },
                'today': {
                  'applications': 1,
                  'emails_sent': 0,
                  'caps': {'applications': 10, 'emails': 5},
                },
              },
            ),
            runsProvider.overrideWith((ref) async => const []),
            queueProvider.overrideWith(
              (ref) async => {'running': const [], 'queued': const []},
            ),
            attentionProvider.overrideWith(
              (ref) async => [
                {
                  'id': 77,
                  'site': 'LinkedIn',
                  'job': 'DevOps Engineer',
                  'kind': 'captcha',
                  'prompt': 'Solve captcha',
                  'expires_in': 120,
                },
              ],
            ),
            pendingQuestionsProvider.overrideWith(
              (ref) async => [
                {'id': 1, 'question': 'Notice period?'},
              ],
            ),
            memoryVaultProvider.overrideWith((ref) async => const []),
            reviewProvider.overrideWith((ref) async => reviewData),
            jobsProvider.overrideWith(
              (ref, filter) async => {'jobs': const [], 'total': 0},
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();

      // Same N = 3 on Home card (NOT qCount=1!).
      expect(find.text('3 jobs need you'), findsOneWidget);
      // Nav dot is on Jobs (index 2).
      final nav = tester.widget<NextRoleNavBar>(find.byType(NextRoleNavBar));
      expect(nav.badgeIndexes, contains(2));
      // Timed bot question banner stays above the review card.
      final attnY = tester
          .getTopLeft(find.text('Security check on LinkedIn'))
          .dy;
      final cardY = tester.getTopLeft(find.text('3 jobs need you')).dy;
      expect(attnY, lessThan(cardY));
      // Tapping the card opens Jobs -> Needs review.
      await tester.tap(find.text('3 jobs need you'));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel('Need you, 3'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
