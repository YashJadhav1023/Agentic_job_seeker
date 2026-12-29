import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart'
    show fixtureClient, phoneSize, reveal, runnerApp, toolResponse, verifySpec;
import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  for (final entry in const {
    'no_mx': 'Not deliverable: no mail server',
    'invalid': 'Not deliverable: mailbox rejected',
    'valid': 'Deliverable',
    'catch_all': 'Risky: catch-all domain',
    'unknown': 'Unknown: mailbox could not be verified',
  }.entries) {
    testWidgets('Email result ${entry.key} has a visible verdict', (
      tester,
    ) async {
      phoneSize(tester);
      await tester.pumpWidget(
        runnerApp(
          verifySpec,
          fixtureClient(
            (request) async => toolResponse('verify_email', {
              'email': 'fixture@example.invalid',
              'result': entry.key,
              'suppressed': false,
            }),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byType(TextFormField),
        'fixture@example.invalid',
      );
      await reveal(tester, find.text('Run'));
      await tester.tap(find.text('Run'));
      await tester.pumpAndSettle();
      expect(find.text(entry.value).hitTestable(), findsOneWidget);
      expect(find.text('Finished'), findsNothing);
      expect(find.textContaining('"result"'), findsNothing);
      await reveal(tester, find.text('Technical response'));
      await tester.tap(find.text('Technical response'));
      await tester.pumpAndSettle();
      expect(find.textContaining('"result": "${entry.key}"'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets('Run history distinguishes lookup and preview', (tester) async {
    tester.view.physicalSize = const Size(800, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'lookup',
                'kind': 'hr-fixture',
                'state': 'ok',
                'dry_run': true,
              },
              {
                'run_id': 'preview',
                'kind': 'autopilot',
                'state': 'ok',
                'dry_run': true,
              },
            ],
          ),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
        ],
        child: MaterialApp(theme: AppTheme.darkTheme, home: const RunsScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Lookup only'), findsOneWidget);
    expect(find.text('Preview'), findsOneWidget);
    expect(
      find.text('Contact discovery finished. This does not send emails.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Runs card shows local time instead of raw ISO timestamp', (
    tester,
  ) async {
    const rawIso = '2026-12-17T10:20:15-05:00';
    final local = DateTime.parse(rawIso).toLocal();
    final expected =
        '${local.year.toString().padLeft(4, '0')}-'
        '${local.month.toString().padLeft(2, '0')}-'
        '${local.day.toString().padLeft(2, '0')} '
        '${local.hour.toString().padLeft(2, '0')}:'
        '${local.minute.toString().padLeft(2, '0')}';

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'run-iso',
                'kind': 'global-search',
                'state': 'ok',
                'dry_run': true,
                'started': rawIso,
              },
            ],
          ),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
        ],
        child: MaterialApp(theme: AppTheme.darkTheme, home: const RunsScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text(expected), findsOneWidget);
    expect(find.textContaining('2026-12-17T10:20:15'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Runs card uses singular label for 1 closed posting', (
    tester,
  ) async {
    expect(
      runOutcomeText({
        'outcome_summary': {
          'applications_closed': 2,
          'applications_submitted': 1,
        },
      }),
      '1 applied - 2 closed',
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'run-singular',
                'kind': 'apply-linkedin',
                'state': 'ok',
                'outcome_summary': {'applications_closed': 1},
              },
            ],
          ),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
        ],
        child: MaterialApp(theme: AppTheme.darkTheme, home: const RunsScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('1 closed'), findsOneWidget);
    expect(find.text('1 closed postings'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Contact lookup detail does not claim preview', (tester) async {
    await tester.pumpWidget(
      testApp(
        const RunDetailScreen(runId: 'lookup'),
        runDetail: (_) async => {
          'run_id': 'lookup',
          'kind': 'task-find_contact',
          'state': 'ok',
          'dry_run': true,
          'log_tail': [],
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Lookup only'), findsOneWidget);
    expect(find.text('Preview'), findsNothing);
    expect(
      find.text('Contact discovery finished. This does not send emails.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Screening explains employment fallback and Any work mode', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path.contains('form-questions')) {
              return http.Response('{"questions":[]}', 200);
            }
            return http.Response(
              jsonEncode({
                'profile': {
                  'screening': {
                    'work_mode': 'any',
                    'previously_employed_here': true,
                  },
                },
                'yaml': '',
              }),
              200,
            );
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await openProfileDetails(tester);
    final section = find.byKey(const ValueKey('screening-answers'));
    final scroll = find
        .descendant(
          of: find.byType(SingleChildScrollView).first,
          matching: find.byType(Scrollable),
        )
        .first;
    await tester.scrollUntilVisible(section, 300, scrollable: scroll);
    await tester.ensureVisible(find.text('Screening answers'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Screening answers'));
    await tester.pumpAndSettle();
    await reveal(tester, find.text('Preferred work mode'));
    expect(
      find.text("Any lets the bot pick the job's own work mode."),
      findsOneWidget,
    );
    final fallback = find.text(
      'Previously employed by hiring company (fallback)',
    );
    await reveal(tester, fallback);
    expect(
      find.text(
        'The bot checks past employers for each company using your work history. This answer is used only when your work history is empty.',
      ),
      findsOneWidget,
    );
    expect(
      find.text('Previously employed by hiring company (default)'),
      findsNothing,
    );
    final field = find.ancestor(
      of: fallback,
      matching: find.byType(DropdownButtonFormField<String>),
    );
    expect(tester.state<FormFieldState<String>>(field).value, 'Yes');
    await tester.pumpWidget(const SizedBox());
  });
}
