import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ui_regression_test.dart' show sampleStatus, testClient;

const _capNotice =
    'Daily cap reached: 100 applications today. Sending resumes tomorrow. Change the cap in Profile > Limits.';

void main() {
  testWidgets('Runs screen shows outcome_summary notice only on the run card that has it', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1200);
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
                'run_id': 'run-with-notice',
                'kind': 'autopilot',
                'state': 'ok',
                'dry_run': false,
                'outcome_summary': {
                  'applications_submitted': 1,
                  'notice': _capNotice,
                },
              },
              {
                'run_id': 'run-without-notice',
                'kind': 'autopilot',
                'state': 'ok',
                'dry_run': false,
                'outcome_summary': {'applications_submitted': 0},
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

    expect(find.text(_capNotice), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Home recent progress shows outcome_summary notice on the run that has it', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          statusProvider.overrideWith((ref) async => sampleStatus),
          attentionProvider.overrideWith((ref) async => []),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'run-home-notice',
                'kind': 'applications-selected',
                'state': 'ok',
                'dry_run': false,
                'outcome_summary': {
                  'applications_submitted': 2,
                  'notice': _capNotice,
                },
              },
              {
                'run_id': 'run-home-plain',
                'kind': 'autopilot',
                'state': 'ok',
                'dry_run': false,
                'outcome_summary': {'applications_submitted': 0},
              },
            ],
          ),
        ],
        child: MaterialApp(theme: AppTheme.darkTheme, home: const HomeScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text(_capNotice), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}
