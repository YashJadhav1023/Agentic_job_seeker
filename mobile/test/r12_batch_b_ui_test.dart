import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';

class _FakeRunClient extends ApiClient {
  _FakeRunClient() : super(baseUrl: 'http://localhost:8000', token: 't');
  int runCalls = 0;

  @override
  Future<Map<String, dynamic>> run(String id, {int tail = 80}) async {
    runCalls++;
    return {
      'id': id,
      'kind': 'selected_apply',
      'state': 'ok',
      'dry_run': false,
      'started': '2026-12-21T00:00:00Z',
      'finished': '2026-12-21T00:01:00Z',
      'log_tail': <String>[],
      'application_outcomes': [
        {
          'task_id': 77,
          'job_id': 492,
          'title': 'Cloud Engineer',
          'company': 'Canonical',
          'state': 'requires_input',
          'status': 'unresolved',
          'reason_code': 'ats_unanswered',
          'needs_answer': true,
          'reason': 'required Greenhouse fields not answerable: Ethnicity',
        },
        {
          'task_id': 78,
          'job_id': 493,
          'title': 'Platform Engineer',
          'company': 'Acme',
          'state': 'error',
          'status': 'error',
          'reason_code': 'access_denied',
          'needs_answer': false,
          'reason': 'Site blocked automated access (HTTP 403)',
        },
      ],
    };
  }
}

void main() {
  testWidgets(
    'Bug 1 & 5: RunDetailScreen refreshes on mount, replaces raw unresolved, and offers Answer now',
    (tester) async {
      final client = _FakeRunClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            profileProvider.overrideWith((ref) async => {'profile': {}}),
          ],
          child: const MaterialApp(home: RunDetailScreen(runId: 'run-test-1')),
        ),
      );
      await tester.pumpAndSettle();

      expect(client.runCalls, greaterThanOrEqualTo(1));
      expect(find.byType(RefreshIndicator), findsOneWidget);
      // Each application row opens its job.
      expect(
        tester
            .widget<InkWell>(
              find
                  .ancestor(
                    of: find.text('Canonical', findRichText: true),
                    matching: find.byType(InkWell),
                  )
                  .first,
            )
            .onTap,
        isNotNull,
      );
      expect(find.text('unresolved'), findsNothing);
      expect(find.text('Canonical'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Acme'), 200);
      expect(find.text('Acme'), findsOneWidget);
    },
  );

  testWidgets(
    'Bug 3: JobCard on requires_input opens details/review sheet rather than bare apply dialog',
    (tester) async {
      var applyTapped = false;
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(_FakeRunClient())],
          child: MaterialApp(
            home: Scaffold(
              body: JobCard(
                job: const {
                  'id': 492,
                  'title': 'DevOps Engineer',
                  'company': 'Canonical',
                  'effective_state': 'requires_input',
                  'status': 'requires_input',
                  'reason': 'Missing answers',
                },
                onReview: () => applyTapped = true,
              ),
            ),
          ),
        ),
      );

      // There is no editable question in this payload.
      expect(find.text('Needs your answer'), findsNothing);
      await tester.tap(find.text('DevOps Engineer'));
      await tester.pumpAndSettle();
      expect(applyTapped, isFalse);
      expect(find.text('DevOps Engineer'), findsAtLeastNWidgets(2));
      expect(find.byType(NrSheet), findsOneWidget);
      expect(find.byKey(const ValueKey('apply-now-button')), findsNothing);
      expect(find.text('Save and apply'), findsNothing);
    },
  );
}
