import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ui_regression_test.dart' show testClient;

void main() {
  test('formatRunProgressLine converts PROGRESS JSON into readable text', () {
    expect(
      formatRunProgressLine(
        'PROGRESS {"at": "2026-12-21T15:00:00Z", "task_id": 1579, "job_id": 493, "application_method": "naukri", "stage": "form_scan"}',
      ),
      'Scanning application form · Naukri · job 493',
    );
    expect(
      formatRunProgressLine(
        'PROGRESS {"at": "2026-12-21T15:00:00Z", "task_id": 1579, "job_id": 493, "stage": "session_check"}',
      ),
      'Checking signed-in session · job 493',
    );
    expect(
      formatRunProgressLine(
        'PROGRESS {"at": "2026-12-21T15:00:00Z", "task_id": 1579, "job_id": 493, "state": "running"}',
      ),
      'Working on application · job 493',
    );
    expect(
      formatRunProgressLine('PROGRESS {not valid json'),
      'Updating application progress',
    );
    expect(
      formatRunProgressLine('Found 33 matching jobs'),
      'Found 33 matching jobs',
    );
  });

  testWidgets('RunsScreen live card never shows raw PROGRESS JSON', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'apply-1',
                'kind': 'autopilot-selected',
                'state': 'running',
                'running': true,
                'log_tail': [
                  'PROGRESS {"at": "2026-12-21T15:00:00Z", "task_id": 1579, "job_id": 493, "stage": "form_scan"}',
                ],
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

    expect(find.textContaining('PROGRESS {'), findsNothing);
    expect(find.textContaining('Scanning application form'), findsOneWidget);
    expect(find.textContaining('job 493'), findsOneWidget);
  });

  testWidgets('RunDetailScreen shows per-platform linked accounts for autopilot run', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          runDetailProvider.overrideWith(
            (ref, runId) async => {
              'run_id': runId,
              'kind': 'autopilot',
              'state': 'ok',
              'dry_run': true,
              'log_tail': const [],
            },
          ),
          statusProvider.overrideWith(
            (ref) async => {
              'login_sessions_saved': {
                'linkedin': true,
                'naukri': false,
                'indeed': true,
              },
            },
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const RunDetailScreen(runId: 'autopilot-20261221-1'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('run-linked-accounts')), findsOneWidget);
    expect(find.text('LinkedIn'), findsOneWidget);
    expect(find.text('Naukri'), findsOneWidget);
    expect(find.text('Indeed'), findsOneWidget);
    expect(find.text('Saved, not checked yet'), findsNWidgets(2));
    expect(find.text('Not signed in'), findsOneWidget);
  });
}
