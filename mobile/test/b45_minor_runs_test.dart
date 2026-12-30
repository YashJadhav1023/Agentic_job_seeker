import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ui_regression_test.dart' show testClient;

void main() {
  testWidgets(
    'Running filter shows running and queued runs only once',
    (tester) async {
      tester.view.physicalSize = const Size(800, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final runs = <Map<String, dynamic>>[
        {
          'run_id': 'r-1',
          'kind': 'apply-linkedin',
          'state': 'running',
          'running': true,
        },
        {
          'run_id': 'q-1',
          'kind': 'career',
          'state': 'queued',
          'queued': true,
        },
        {'run_id': 'f-1', 'kind': 'post-scan', 'state': 'ok'},
      ];

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(testClient()),
            queueProvider.overrideWith(
              (ref) async => {
                'running': const [],
                'queued': const [],
                'max_parallel': 6,
              },
            ),
            runsProvider.overrideWith((ref) async => runs),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const RunsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('runs-filter:active')));
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('runs-live:r-1')), findsNothing);
      expect(find.byKey(const ValueKey('runs-queued-card')), findsNothing);
      expect(find.text('LinkedIn applications'), findsOneWidget);
      expect(find.text('Company job discovery'), findsOneWidget);
      for (final (id, phase) in [('r-1', 'Running'), ('q-1', 'Waiting')]) {
        expect(
          find.descendant(
            of: find.byKey(ValueKey('run-row:$id')),
            matching: find.text(phase),
          ),
          findsOneWidget,
        );
      }

      await tester.pumpWidget(const SizedBox());
    },
  );
}
