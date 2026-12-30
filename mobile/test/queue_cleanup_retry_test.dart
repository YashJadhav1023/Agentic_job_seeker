import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart' show statusLabel;
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  test('canRetryReviewSelection rejects jobs blocked by retry cooldown', () {
    expect(
      canRetryReviewSelection([
        {
          'job_id': 301,
          'need': 'error',
          'retry_blocked_reason': 'Paused on 24-hour cooldown because no verified application form was found on the last attempt. Retry after 2026-12-24 04:39 UTC.',
        },
      ]),
      isFalse,
    );
    expect(
      canRetryReviewSelection([
        {'job_id': 827, 'need': 'error'},
      ]),
      isTrue,
    );
  });

  testWidgets(
    'Review sheet hides Retry during cooldown and highlights Apply myself',
    (tester) async {
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({
                'counts': {'error': 1},
                'items': [
                  {
                    'job_id': 301,
                    'task_id': 1725,
                    'title': 'Azure Cloud Engineer',
                    'company': 'Example',
                    'platform': 'linkedin',
                    'url': 'https://www.linkedin.com/jobs/view/4505611181',
                    'apply_url': null,
                    'need': 'error',
                    'reason': 'LinkedIn did not return an application form.',
                    'detail': 'Missing native form',
                    'retry_blocked_reason': 'Paused on 24-hour cooldown because no verified application form was found on the last attempt. Retry after 2026-12-24 04:39 UTC.',
                    'retry_after': DateTime.now()
                        .toUtc()
                        .add(const Duration(hours: 1))
                        .toIso8601String(),
                    'questions': <Map<String, dynamic>>[],
                    'updated_at': '2026-12-23T10:09:12+05:30',
                  },
                ],
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/tools/list_jobs') {
            return http.Response(
              jsonEncode({
                'ok': true,
                'tool': 'list_jobs',
                'result': {
                  'counts': {},
                  'jobs': [],
                  'total': 0,
                  'has_more': false,
                },
              }),
              200,
            );
          }
          return http.Response(jsonEncode({'ok': true, 'result': {}}), 200);
        },
      );

      await tester.pumpWidget(
        testApp(const JobsScreen(reviewOnly: true), client: client),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Azure Cloud Engineer'));
      await tester.pumpAndSettle();

      expect(find.textContaining('24-hour cooldown'), findsOneWidget);
      expect(find.widgetWithText(FilledButton, 'Retry'), findsNothing);
      expect(find.widgetWithText(TextButton, 'Retry'), findsNothing);
      expect(find.widgetWithText(OutlinedButton, 'Retry'), findsNothing);
      expect(find.text('Open company site'), findsOneWidget);
    },
  );

  testWidgets('Coditude has an immediate employer link with no cooldown', (
    tester,
  ) async {
    final job = <String, dynamic>{
      'job_id': 826,
      'title': 'Azure Cloud Engineer',
      'company': 'Coditude',
      'platform': 'linkedin',
      'url': 'https://www.linkedin.com/jobs/view/4505611181',
      'apply_url': 'https://coditude.keka.com/careers/jobdetails/172989',
      'manual_employer_link': true,
      'need': 'company_site',
      'reason': 'Check this job on the employer website.',
    };
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: ReviewWhatsNeededSection(job: job, onActionDone: () {}),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('coditude.keka.com'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);
    expect(find.textContaining('cooldown'), findsNothing);
    expect(
      find.widgetWithText(FilledButton, 'Open and autofill'),
      findsOneWidget,
    );
    expect(
      find.widgetWithText(OutlinedButton, 'Open company site'),
      findsOneWidget,
    );
    expect(canRetryReviewSelection([job]), isFalse);
  });

  test('only an active Easy Apply pause blocks retry selection', () {
    final job = <String, dynamic>{
      'job_id': 456,
      'need': 'error',
      'retry_blocked_reason': 'Easy Apply pauses for 30 minutes.',
      'retry_after': DateTime.now()
          .toUtc()
          .add(const Duration(minutes: 30))
          .toIso8601String(),
    };
    expect(canRetryReviewSelection([job]), isFalse);
    job['retry_after'] = DateTime.now()
        .toUtc()
        .subtract(const Duration(seconds: 1))
        .toIso8601String();
    expect(canRetryReviewSelection([job]), isTrue);
  });

  testWidgets('JobsScreen separates Skipped / Closed from active All count', (
    tester,
  ) async {
    final calls = <Map<String, dynamic>>[];
    final client = testClient(
      handler: (request) async {
        if (request.url.path == '/api/v1/tools/list_jobs') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          calls.add(body);
          final statuses = body['statuses'];
          final activeOnly = body['active_only'] == true;
          final total = statuses is List && statuses.contains('skip')
              ? 519
              : activeOnly
              ? 314
              : 833;
          return http.Response(
            jsonEncode({
              'ok': true,
              'tool': 'list_jobs',
              'result': {
                'counts': {},
                'jobs': [
                  {
                    'id': 1,
                    'title': 'Platform SRE',
                    'company': 'Acme',
                    'location': 'Pune',
                    'source': 'linkedin',
                    'status': 'scored',
                    'score': 90,
                  },
                ],
                'total': total,
                'has_more': false,
              },
            }),
            200,
          );
        }
        if (request.url.path == '/api/v1/review') {
          return http.Response(jsonEncode({'counts': {}, 'items': []}), 200);
        }
        return http.Response(jsonEncode({'ok': true, 'result': {}}), 200);
      },
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
          attentionProvider.overrideWith((ref) async => const []),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const JobsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      calls.any(
        (b) =>
            b['statuses'] is List &&
            (b['statuses'] as List).contains('previewed'),
      ),
      isTrue,
    );
    expect(find.byKey(const ValueKey('jobs-stage:skipped')), findsOneWidget);
    expect(find.bySemanticsLabel('Skipped, 519'), findsOneWidget);

    await tester.ensureVisible(
      find.byKey(const ValueKey('jobs-stage:skipped')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('jobs-stage:skipped')));
    await tester.pumpAndSettle();
    expect(
      calls.any(
        (b) =>
            b['statuses'] is List &&
            (b['statuses'] as List).contains('skip') &&
            (b['statuses'] as List).contains('closed'),
      ),
      isTrue,
    );

    // Run-filtered Jobs views keep skipped discoveries visible (active_only omitted).
    calls.clear();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
          attentionProvider.overrideWith((ref) async => const []),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const JobsScreen(initialRunId: 'search-global-1'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(calls.any((b) => b['run_id'] == 'search-global-1'), isTrue);
    expect(calls.any((b) => b['active_only'] == true), isFalse);
  });

  test('statusLabel formats archived_group as Skipped', () {
    expect(statusLabel('archived_group'), 'Skipped');
  });

  testWidgets(
    'Review sheet offers Save answers without retry during cooldown',
    (tester) async {
      final paths = <String>[];
      final client = testClient(
        handler: (request) async {
          paths.add(request.url.path);
          if (request.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({
                'counts': {'answer': 1},
                'items': [
                  {
                    'job_id': 900,
                    'task_id': 2001,
                    'title': 'Cloud SRE',
                    'company': 'Acme',
                    'platform': 'linkedin',
                    'url': 'https://www.linkedin.com/jobs/view/4509999999',
                    'apply_url':
                        'https://www.linkedin.com/jobs/view/4509999999',
                    'need': 'answer',
                    'reason': 'The bot needs 1 answer to finish this form.',
                    'retry_blocked_reason': 'Paused on cooldown.',
                    'questions': [
                      {
                        'id': 77,
                        'question': 'Notice period?',
                        'options': <String>[],
                      },
                    ],
                    'updated_at': '2026-12-23T10:00:00+05:30',
                  },
                ],
              }),
              200,
            );
          }
          return http.Response(jsonEncode({'ok': true, 'result': {}}), 200);
        },
      );

      await tester.pumpWidget(
        testApp(const JobsScreen(reviewOnly: true), client: client),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Cloud SRE'));
      await tester.pumpAndSettle();

      expect(find.text('Save and retry'), findsNothing);
      expect(find.text('Save answers'), findsOneWidget);

      await tester.enterText(
        find.byKey(const ValueKey('review-question-answer-77')),
        '15 days',
      );
      await tester.ensureVisible(find.text('Save answers'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save answers'));
      await tester.pumpAndSettle();

      expect(
        paths.any((p) => p.contains('form_questions') || p.contains('answer')),
        isTrue,
      );
      expect(paths.any((p) => p.contains('review/action')), isFalse);
    },
  );
}
