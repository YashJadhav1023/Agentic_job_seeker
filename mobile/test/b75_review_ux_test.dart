import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets(
    'every Needs review section has Select all / Clear without collapsing',
    (tester) async {
      final items = [
        {
          'job_id': 1,
          'task_id': 11,
          'title': 'SRE',
          'company': 'Acme',
          'platform': 'career',
          'need': 'answer',
          'url': 'https://acme.example.com/jobs/1',
          'questions': [
            {'id': 1, 'question': 'Years of AWS?'},
          ],
        },
        {
          'job_id': 2,
          'task_id': 12,
          'title': 'DevOps',
          'company': 'Beta',
          'platform': 'career',
          'need': 'company_site',
          'url': 'https://beta.example.com/jobs/2',
          'display': {
            'state': 'company_site',
            'label': 'Apply on company site',
            'action': 'open_site',
            'url': 'https://beta.example.com/jobs/2',
          },
        },
      ];
      final client = testClient(
        handler: (req) async {
          if (req.url.path.endsWith('/api/v1/review')) {
            return http.Response(
              jsonEncode({
                'counts': {'answer': 1, 'company_site': 1},
                'items': items,
              }),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        testApp(const JobsScreen(initialStage: 'review'), client: client),
      );
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('review-select-all:answer')),
        findsOneWidget,
      );
      expect(
        find.byKey(const ValueKey('review-select-all:company_site')),
        findsOneWidget,
      );

      await tester.tap(
        find.byKey(const ValueKey('review-select-all:company_site')),
      );
      await tester.pumpAndSettle();

      expect(find.text('1 selected'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('review-select-all:company_site')),
          matching: find.text('Clear'),
        ),
        findsOneWidget,
      );

      await tester.tap(
        find.byKey(const ValueKey('review-select-all:company_site')),
      );
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsNothing);
    },
  );

  testWidgets(
    'Check email not found reveals Retry applying and stops if not_applied skips',
    (tester) async {
      final calls = <String>[];
      final client = testClient(
        handler: (req) async {
          if (req.url.path.endsWith('/confirm-email')) {
            calls.add('confirm');
            return http.Response(
              jsonEncode({'confirmed': [], 'checked': 1, 'skipped': 1}),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          if (req.url.path.endsWith('/api/v1/review/actions')) {
            final body = jsonDecode(req.body) as Map;
            calls.add('action:${body['action']}');
            return http.Response(
              jsonEncode({
                'done': [],
                'skipped': [
                  {'job_id': 9, 'reason': 'stale task'},
                ],
              }),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          return http.Response('{}', 200);
        },
      );
      final job = <String, dynamic>{
        'job_id': 9,
        'task_id': 99,
        'title': 'Cloud Engineer',
        'company': 'Acme',
        'need': 'check_sent',
        'url': 'https://acme.example.com/jobs/9',
      };

      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: SingleChildScrollView(
              child: ReviewWhatsNeededSection(job: job, onActionDone: () {}),
            ),
          ),
          client: client,
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Retry applying'), findsNothing);
      await tester.tap(find.text('Check email'));
      await tester.pumpAndSettle();

      expect(find.text('Retry applying'), findsOneWidget);
      await tester.tap(find.text('Retry applying'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Confirm not sent'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Apply now'));
      await tester.pumpAndSettle();

      expect(calls, ['confirm', 'action:not_applied']);
    },
  );
}
