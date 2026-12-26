import 'dart:convert';

import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize;
import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  test(
    'formatReviewActionResult says Applying N job(s) when a run starts, keeps done otherwise',
    () {
      expect(
        formatReviewActionResult({
          'done': [541],
          'skipped': [],
          'run_id': 'applications-selected-1',
        }),
        'Applying 1 job',
      );
      expect(
        formatReviewActionResult({
          'done': [541, 542],
          'skipped': [],
          'run_ids': ['run-1', 'run-2'],
        }),
        'Applying 2 jobs',
      );
      expect(
        formatReviewActionResult({
          'done': [541],
          'skipped': [
            {'job_id': 9, 'reason': 'blocked'},
          ],
          'run_id': 'run-1',
        }),
        'Applying 1 job, 1 skipped: blocked',
      );
      expect(
        formatReviewActionResult({
          'done': [461],
          'skipped': [
            {'job_id': 999, 'reason': 'already applied'},
          ],
          'run_id': null,
        }),
        '1 done, 1 skipped: already applied',
      );
    },
  );

  testWidgets('Apply now snackbar shows Applying 1 job instead of 1 done', (
    tester,
  ) async {
    phoneSize(tester);
    final client = testClient(
      handler: (req) async {
        if (req.url.path == '/api/v1/review/actions') {
          return http.Response(
            jsonEncode({
              'done': [541],
              'skipped': [],
              'run_id': 'applications-selected-541',
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );

    final job = <String, dynamic>{
      'id': 541,
      'title': 'Devops Engineer (AWS)',
      'company': 'Particle41',
      'location': 'Pune',
      'need': 'retry',
      'why': 'Stopped earlier.',
      'application_method': 'career',
    };

    await tester.pumpWidget(
      testApp(
        Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: ReviewWhatsNeededSection(
              job: job,
              onActionDone: () {},
            ),
          ),
        ),
        client: client,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();

    final applyNow = find.byKey(const ValueKey('apply-now-button'));
    await tester.ensureVisible(applyNow);
    await tester.tap(applyNow);
    await tester.pumpAndSettle();

    expect(find.text('Applying 1 job'), findsOneWidget);
    expect(find.text('1 done'), findsNothing);
    expect(find.text('View progress'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Retry with zero started and no run_id says 0 started, not 0 done', (
    tester,
  ) async {
    phoneSize(tester);
    final client = testClient(
      handler: (req) async {
        if (req.url.path == '/api/v1/review/actions') {
          return http.Response(
            jsonEncode({
              'done': [],
              'skipped': [
                {'job_id': 541, 'reason': 'blocked'},
              ],
              'run_id': null,
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );

    final job = <String, dynamic>{
      'id': 541,
      'title': 'Devops Engineer (AWS)',
      'company': 'Particle41',
      'location': 'Pune',
      'need': 'retry',
      'why': 'Stopped earlier.',
      'application_method': 'career',
    };

    await tester.pumpWidget(
      testApp(
        Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: ReviewWhatsNeededSection(
              job: job,
              onActionDone: () {},
            ),
          ),
        ),
        client: client,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();

    final applyNow = find.byKey(const ValueKey('apply-now-button'));
    await tester.ensureVisible(applyNow);
    await tester.tap(applyNow);
    await tester.pumpAndSettle();

    expect(find.text('0 started, 1 skipped: blocked'), findsOneWidget);
    expect(find.textContaining('0 done'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}
