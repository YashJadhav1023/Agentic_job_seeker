import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

Widget _app(Map<String, dynamic> run, {ThemeData? theme}) {
  final router = GoRouter(
    routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => const RunDetailScreen(runId: 'auto-1'),
      ),
      GoRoute(
        path: '/jobs',
        builder: (_, _) => const Scaffold(body: Text('jobs-page')),
      ),
    ],
  );
  return ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(
        testClient(
          handler: (request) async =>
              http.Response(jsonEncode({'profile': {}, 'yaml': ''}), 200),
        ),
      ),
      runDetailProvider.overrideWith((ref, id) async => run),
      attentionProvider.overrideWith((ref) async => []),
    ],
    child: MaterialApp.router(
      theme: theme ?? AppTheme.darkTheme,
      routerConfig: router,
    ),
  );
}

Future<void> _pump(
  WidgetTester tester,
  Map<String, dynamic> run, {
  Size size = const Size(800, 2400),
  ThemeData? theme,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(_app(run, theme: theme));
  await tester.pumpAndSettle();
}

Map<String, dynamic> _run(Map<String, dynamic> summary) => {
  'run_id': 'auto-1',
  'kind': 'autopilot',
  'state': 'ok',
  'dry_run': false,
  'outcome_summary': summary,
  'log_tail': <String>[],
};

Map<String, dynamic> get _zeroDetails => {
  'phase_notes': [
    'Discovery: 1 new job found (0 scored, 1 skipped).',
    'LinkedIn: No ranked postings are ready for this platform (30 held).',
    'Email: 24 lookups · 27 no verified contact · 156 deferred by lookup cap.',
  ],
  'held_count': 30,
  'held_jobs': [
    for (var i = 0; i < 30; i++)
      {
        'job_id': i,
        'title': 'Held role $i',
        'company': 'Held Co $i',
        'platform': 'linkedin',
        'reason': 'resume upload refused',
      },
  ],
  'sent_emails': [],
  'discovered_jobs': [],
  'applications_items': [],
};

Map<String, dynamic> get _fullDetails => {
  'phase_notes': ['Discovery: 2 new jobs found (1 scored, 1 skipped).'],
  'held_count': 0,
  'held_jobs': [],
  'sent_emails': [
    {
      'job_id': 1,
      'company': 'Mail Co',
      'title': 'SRE',
      'to_email': 'hr@mailco.example',
      'subject': 'Application for SRE',
    },
  ],
  'discovered_jobs': [
    {
      'job_id': 5,
      'title': 'Platform Engineer',
      'company': 'Found Co',
      'location': 'Pune',
      'source': 'linkedin',
      'score': 82.0,
      'status': 'scored',
      'reason': '',
    },
    {
      'job_id': 6,
      'title': 'Intern',
      'company': 'Skip Co',
      'location': 'Remote',
      'source': 'naukri',
      'score': 10.0,
      'status': 'skip',
      'reason': 'score 10 < 60',
    },
  ],
  'applications_items': [
    {
      'job_id': 9,
      'title': 'Backend Dev',
      'company': 'Apply Co',
      'platform': 'naukri',
      'state': 'needs_review',
      'status': 'unresolved',
      'reason': 'Needs an answer',
      'evidence': '',
    },
  ],
};

void main() {
  testWidgets('all-zero run explains why and expands held jobs', (
    tester,
  ) async {
    await _pump(tester, _run({'emails_sent': 0, 'details': _zeroDetails}));
    expect(find.text('What happened'), findsOneWidget);
    expect(
      find.text(
        'LinkedIn: No ranked postings are ready for this platform (30 held).',
      ),
      findsOneWidget,
    );
    expect(find.text('Held jobs (30)'), findsOneWidget);
    expect(find.text('Held role 0'), findsNothing);
    await tester.ensureVisible(find.text('Held jobs (30)'));
    await tester.tap(find.text('Held jobs (30)'));
    await tester.pumpAndSettle();
    expect(find.text('Held role 0'), findsOneWidget);
    expect(find.textContaining('resume upload refused'), findsWidgets);
  });

  testWidgets('run with emails, discovered jobs and applications shows each', (
    tester,
  ) async {
    await _pump(tester, _run({'emails_sent': 1, 'details': _fullDetails}));
    expect(find.text('Emails sent (1)'), findsOneWidget);
    expect(find.text('hr@mailco.example'), findsOneWidget);
    expect(find.text('Application for SRE'), findsOneWidget);
    expect(find.text('Discovered jobs (2)'), findsOneWidget);
    expect(find.text('Platform Engineer'), findsOneWidget);
    expect(find.text('score 10 < 60'), findsOneWidget);
    expect(find.text('Applications (1)'), findsOneWidget);
    expect(find.text('Backend Dev'), findsOneWidget);
    // The whole row opens the job.
    expect(
      tester
          .widget<InkWell>(
            find
                .ancestor(
                  of: find.text('Backend Dev'),
                  matching: find.byType(InkWell),
                )
                .first,
          )
          .onTap,
      isNotNull,
    );
    expect(
      find.text('Recipient details are not available for this run.'),
      findsNothing,
    );
    expect(find.textContaining('Held jobs'), findsNothing);
  });

  testWidgets('legacy run without details keeps the existing screen', (
    tester,
  ) async {
    await _pump(tester, _run({'emails_sent': 1}));
    expect(tester.takeException(), isNull);
    expect(find.text('What happened'), findsNothing);
    expect(find.textContaining('Held jobs'), findsNothing);
    expect(find.text('Technical details'), findsOneWidget);
    expect(
      find.text('Recipient details are not available for this run.'),
      findsOneWidget,
    );
  });

  testWidgets('dry run with legacy emails_sent hides the recipient note', (
    tester,
  ) async {
    final run = _run({'emails_sent': 1});
    run['dry_run'] = true;
    await _pump(tester, run);
    expect(
      find.text('Recipient details are not available for this run.'),
      findsNothing,
    );
  });

  testWidgets('non-list discovered_jobs never crashes', (tester) async {
    await _pump(
      tester,
      _run({
        'emails_sent': 0,
        'discovered_jobs': 'oops',
        'details': {..._zeroDetails, 'discovered_jobs': 5},
      }),
    );
    expect(tester.takeException(), isNull);
    expect(find.textContaining('Discovered jobs'), findsNothing);
  });

  testWidgets('applied item hides Review application', (tester) async {
    final details = {
      ..._zeroDetails,
      'held_count': 0,
      'held_jobs': [],
      'applications_items': [
        {
          'job_id': 11,
          'title': 'Done Role',
          'company': 'Done Co',
          'platform': 'career',
          'state': 'applied',
          'status': 'applied',
          'reason': '',
          'evidence': '',
        },
      ],
    };
    await _pump(tester, _run({'emails_sent': 0, 'details': details}));
    expect(find.text('Done Role'), findsOneWidget);
    expect(find.text('Review application'), findsNothing);
  });

  testWidgets('held jobs tile says when the list is truncated', (tester) async {
    final details = {
      ..._zeroDetails,
      'held_count': 30,
      'held_jobs': (_zeroDetails['held_jobs'] as List).take(2).toList(),
    };
    await _pump(tester, _run({'emails_sent': 0, 'details': details}));
    await tester.ensureVisible(find.text('Held jobs (30)'));
    await tester.tap(find.text('Held jobs (30)'));
    await tester.pumpAndSettle();
    expect(find.text('Showing 2 of 30'), findsOneWidget);
  });
  for (final entry in {
    'light': AppTheme.lightTheme,
    'dark': AppTheme.darkTheme,
  }.entries) {
    testWidgets('320px wide ${entry.key} theme has no overflow', (
      tester,
    ) async {
      final details = {
        ..._fullDetails,
        'phase_notes': _zeroDetails['phase_notes'],
        'held_count': 30,
        'held_jobs': _zeroDetails['held_jobs'],
      };
      await _pump(
        tester,
        _run({'emails_sent': 1, 'details': details}),
        size: const Size(320, 2400),
        theme: entry.value,
      );
      await tester.ensureVisible(find.text('Held jobs (30)'));
      await tester.tap(find.text('Held jobs (30)'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text('What happened'), findsOneWidget);
    });
  }
}
