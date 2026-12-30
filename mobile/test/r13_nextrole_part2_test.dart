import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

const _contacts = [
  {'email': 'talent@example.com', 'company': 'Example', 'confidence': 'high'},
  {
    'email': 'sent@example.com',
    'company': 'Example',
    'confidence': 'high',
    'status': 'emailed',
  },
  {'email': 'guess@example.com', 'company': 'Example', 'confidence': 'low'},
];

const _reviewItems = [
  {
    'id': 5,
    'job_id': 5,
    'task_id': 9,
    'title': 'SRE',
    'company': 'Acme',
    'need': 'answer',
    'reason': 'The form asks for your notice period.',
    'questions': [
      {'id': 1, 'question': 'Notice period?'},
    ],
  },
];

Map<String, dynamic> _stageJobs(JobFilter f) => {
  'jobs': [
    if (f.status == jobsToApplyGroup)
      {
        'id': 8,
        'title': 'Previewed role',
        'company': 'Beta',
        'status': 'previewed',
      },
    if (f.status == null && !f.needsReview)
      {'id': 7, 'title': 'Open role', 'company': 'Alpha', 'status': 'scored'},
  ],
  'total': f.needsReview
      ? 4
      : switch (f.status) {
          jobsAppliedGroup => 6,
          jobsArchivedGroup => 2,
          _ => 12,
        },
  'offset': 0,
  'has_more': false,
};

Widget _app(
  Widget screen, {
  List overrides = const [],
  ThemeData? theme,
  double textScale = 1,
}) => ProviderScope(
  overrides: [
    clientProvider.overrideWithValue(
      testClient(handler: (_) async => http.Response('{}', 200)),
    ),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    ...overrides.cast(),
  ],
  child: MaterialApp(
    theme: theme ?? AppTheme.lightTheme,
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context)
          .copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: screen,
  ),
);

void main() {
  testWidgets('Search HR Emails switches inline and shows verified contacts', (
    tester,
  ) async {
    await tester.pumpWidget(
      _app(
        const GlobalSearchScreen(),
        overrides: [contactsProvider.overrideWith((ref) async => _contacts)],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Search'), findsOneWidget);
    final hr = find.byKey(const ValueKey('search-mode:hr'));
    await tester.ensureVisible(hr);
    await tester.tap(hr);
    await tester.pumpAndSettle();
    // Still the Search tab: no route was pushed.
    expect(find.byType(GlobalSearchScreen), findsOneWidget);
    expect(find.text('Find HR emails'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('search-hr:more')));
    await tester.pumpAndSettle();
    expect(find.text('Send HR emails'), findsOneWidget);
    await tester.tapAt(const Offset(8, 8));
    await tester.pumpAndSettle();
    expect(find.text('Best contacts (2)'), findsOneWidget);
    expect(find.text('talent@example.com'), findsOneWidget);
    expect(find.text('guess@example.com'), findsNothing);
    expect(find.text('Sent'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('search-mode:boards')));
    await tester.pumpAndSettle();
    expect(find.text('All roles in my profile'), findsOneWidget);
  });

  testWidgets('Jobs pills show server totals and Needs Review opens inline', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1200, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      _app(
        const JobsScreen(),
        overrides: [
          jobsProvider.overrideWith((ref, f) async => _stageJobs(f)),
          reviewProvider.overrideWith(
            (ref) async => {
              'counts': {'answer': 1},
              'items': _reviewItems,
            },
          ),
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.widgetWithText(NrHeader, 'Jobs'), findsOneWidget);
    for (final label in [
      'To apply, 12',
      'Need you, 1',
      'Applied, 6',
      'Skipped, 2',
    ]) {
      expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
    }
    expect(find.text('Practice, not sent'), findsOneWidget);
    expect(find.text('Emailed'), findsNothing);
    expect(find.text('Approve & Send'), findsNothing);

    await tester.tap(find.byKey(const ValueKey('jobs-stage:review')));
    await tester.pumpAndSettle();
    expect(find.byType(JobsScreen), findsOneWidget);
    expect(find.bySemanticsLabel('Need you, 1'), findsOneWidget);
    // The group names what is needed; one tap on the row opens why and the
    // answer itself.
    expect(find.text('Answer questions (1)'), findsOneWidget);
    expect(find.text('Notice period?'), findsOneWidget);
    await tester.tap(find.text('Notice period?'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('The form asks for your notice period.'),
      findsOneWidget,
    );
    expect(find.text('Save and apply'), findsOneWidget);
  });

  test('batch distinguishes a missing link from an unchecked route', () {
    expect(
      applicationRouteSummary([
        {'application_method': 'linkedin'},
        {'route_issue': 'Needs an employer link'},
        {'company': 'No route yet'},
      ]),
      '1 with an application link · 1 blocked · 1 awaiting a link check',
    );
  });

  test('review message says what is needed and why for each need', () {
    expect(
      jobNeedMessage({'need': 'sign_in', 'reason': 'Session expired'}),
      'Needed: sign in to the job site again. Why: Session expired',
    );
    expect(
      jobNeedMessage({'need': 'check_sent'}),
      startsWith('Needed: check on the employer site'),
    );
  });

  testWidgets('Jobs opened from a search shows that run\'s jobs (bug 11)', (
    tester,
  ) async {
    final filters = <JobFilter>[];
    await tester.pumpWidget(
      _app(
        const JobsScreen(initialRunId: 'search-42'),
        overrides: [
          jobsProvider.overrideWith((ref, f) async {
            filters.add(f);
            return _stageJobs(f);
          }),
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(filters, isNotEmpty);
    expect(filters.every((f) => f.runId == 'search-42'), isTrue);
    expect(find.text('Found by search run search-42'), findsOneWidget);
  });

  testWidgets('Runs live card Stop confirms then calls cancel_run', (
    tester,
  ) async {
    final calls = <String>[];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(
              handler: (request) async {
                calls.add(request.url.path);
                return http.Response(
                  jsonEncode({
                    'tool': 'cancel_run',
                    'is_error': false,
                    'result': {'cancelled': true},
                  }),
                  200,
                );
              },
            ),
          ),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'live-1',
                'kind': 'apply-linkedin',
                'state': 'running',
                'running': true,
                'log_tail': ['Applying to roles (2 / 5)'],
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
    expect(find.text('Activity'), findsOneWidget);
    expect(find.byKey(const ValueKey('runs-live:live-1')), findsOneWidget);
    expect(find.text('Applying to roles (2 / 5)'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('runs-stop:live-1')));
    await tester.pumpAndSettle();
    expect(find.text('Stop applying now?'), findsOneWidget);
    expect(calls, isEmpty, reason: 'nothing is sent before confirmation');
    await tester.tap(find.widgetWithText(FilledButton, 'Stop'));
    await tester.pumpAndSettle();
    expect(calls.single, endsWith('/cancel_run'));
  });

  testWidgets('Runs chart shows an empty state without history', (
    tester,
  ) async {
    await tester.pumpWidget(
      _app(
        const RunsScreen(),
        overrides: [runsProvider.overrideWith((ref) async => const [])],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Nothing has run yet'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());

    // Only older runs: the chart says so instead of drawing empty bars.
    await tester.pumpWidget(
      _app(
        const RunsScreen(),
        overrides: [
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'old',
                'kind': 'search-global',
                'state': 'failed',
                'started': '2020-01-01T09:00:00+05:30',
              },
            ],
          ),
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('runs-week-chart')),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('No tasks ran in the last 7 days.'), findsOneWidget);
    expect(find.textContaining(' failed'), findsNothing);
  });

  testWidgets('Runs chart counts emails and confirmed applications', (
    tester,
  ) async {
    final now = DateTime(2026, 12, 21, 12);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: RunsWeekChart(
            now: now,
            runs: [
              {
                'run_id': 'a',
                'state': 'ok',
                'started': DateTime(2026, 12, 20, 9).toIso8601String(),
                'outcome_summary': {'emails_sent': 4},
              },
              {
                'run_id': 'b',
                'state': 'failed',
                'exit_code': 1,
                'started': DateTime(2026, 12, 21, 9).toIso8601String(),
              },
              {
                'run_id': 'old',
                'state': 'failed',
                'exit_code': 1,
                'started': DateTime(2026, 12, 1).toIso8601String(),
              },
            ],
          ),
        ),
      ),
    );
    expect(find.text('1 failed'), findsOneWidget);
    expect(
      find.text('From the 2 tasks in your recent history.'),
      findsOneWidget,
    );
  });

  testWidgets('Runs Schedule view switches inline with its alarms', (
    tester,
  ) async {
    await tester.pumpWidget(
      _app(
        const RunsScreen(),
        overrides: [
          runsProvider.overrideWith((ref) async => const []),
          alarmsProvider.overrideWith(
            (ref) async => {
              'alarms': [
                {
                  'id': 'al-1',
                  'label': 'Morning scan',
                  'time': '09:30',
                  'days': ['mon'],
                  'tasks': ['find_emails'],
                  'enabled': true,
                  'dry_run': true,
                },
              ],
              'tasks': {'find_emails': 'Find HR emails'},
            },
          ),
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('runs-mode:schedule')));
    await tester.pumpAndSettle();
    expect(find.byType(RunsScreen), findsOneWidget);
    expect(find.text('Morning scan'), findsOneWidget);
    // Once as the next run, once on the alarm itself.
    expect(find.text('9:30 AM'), findsWidgets);
    expect(find.text('New alarm'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('alarm-menu:al-1')));
    await tester.pumpAndSettle();
    expect(find.text('Edit'), findsOneWidget);
    expect(find.text('Run now'), findsOneWidget);
  });

  test('runPhase gives list and detail the same state (bug 5)', () {
    expect(runPhase({'state': 'running', 'running': true}), 'running');
    expect(runPhase({'state': 'queued', 'queued': true}), 'queued');
    expect(runPhase({'state': 'ok'}), 'finished');
    expect(runPhase({'state': 'failed', 'exit_code': 1}), 'failed');
    expect(runPhase({'state': 'cancelled'}), 'stopped');
  });

  testWidgets(
    'detail that disagrees with the list refreshes the list (bug 5)',
    (tester) async {
      var listLoads = 0;
      final container = ProviderContainer(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          attentionProvider.overrideWith((ref) async => []),
          runsProvider.overrideWith((ref) async {
            listLoads++;
            return [
              {'run_id': 'hr-1', 'kind': 'hr-find', 'state': 'ok'},
            ];
          }),
          runDetailProvider.overrideWith(
            (ref, id) async => {
              'run_id': id,
              'kind': 'hr-find',
              'state': 'running',
              'running': true,
              'log_tail': [],
            },
          ),
        ],
      );
      addTearDown(container.dispose);
      await container.read(runsProvider.future);
      expect(listLoads, 1);
      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: const MaterialApp(home: RunDetailScreen(runId: 'hr-1')),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      await container.read(runsProvider.future);
      expect(listLoads, 2);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('new tabs fit 320x640 at text scale 1.5 in both themes', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final overrides = [
      contactsProvider.overrideWith((ref) async => _contacts),
      jobsProvider.overrideWith((ref, f) async => _stageJobs(f)),
      reviewProvider.overrideWith(
        (ref) async => {
          'counts': {'answer': 1},
          'items': _reviewItems,
        },
      ),
      runsProvider.overrideWith(
        (ref) async => [
          {
            'run_id': 'live-1',
            'kind': 'apply-linkedin',
            'state': 'running',
            'running': true,
            'log_tail': ['Applying to roles'],
          },
          {
            'run_id': 'f',
            'kind': 'login indeed',
            'state': 'failed',
            'exit_code': 1,
          },
        ],
      ),
      alarmsProvider.overrideWith(
        (ref) async => {
          'alarms': [
            {
              'id': 'al-1',
              'label': 'Morning scan with a long label',
              'time': '09:30',
              'days': ['mon', 'tue', 'wed', 'thu', 'fri'],
              'tasks': ['find_emails'],
              'enabled': true,
              'dry_run': true,
            },
          ],
          'tasks': {'find_emails': 'Find HR emails'},
        },
      ),
    ];
    for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
      for (final (screen, tap) in [
        (const GlobalSearchScreen(), null),
        (const GlobalSearchScreen(), 'search-mode:hr'),
        (const JobsScreen(), null),
        (const JobsScreen(), 'jobs-stage:review'),
        (const RunsScreen(), null),
        (const RunsScreen(), 'runs-mode:schedule'),
      ]) {
        await tester.pumpWidget(
          _app(screen, overrides: overrides, theme: theme, textScale: 1.5),
        );
        await tester.pumpAndSettle();
        if (tap != null) {
          await tester.ensureVisible(find.byKey(ValueKey(tap)));
          await tester.pumpAndSettle();
          await tester.tap(find.byKey(ValueKey(tap)));
          await tester.pumpAndSettle();
        }
        expect(tester.takeException(), isNull, reason: '$screen $tap');
        await tester.pumpWidget(const SizedBox());
      }
    }
  });
}
