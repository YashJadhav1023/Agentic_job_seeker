import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'ui_regression_test.dart' show testApp, testClient;

http.Response _toolResponse(String tool, Map<String, dynamic> result) =>
    http.Response(
      jsonEncode({'tool': tool, 'is_error': false, 'result': result}),
      200,
    );

void main() {
  test('runNeedsReview treats {state: human_check, status: captcha} as review', () {
    expect(
      runNeedsReview({
        'application_outcomes': [
          {'state': 'human_check', 'status': 'captcha'},
        ],
      }),
      isTrue,
    );
  });

  testWidgets('RunDetailScreen marks human_check captcha outcome as needing review', (
    tester,
  ) async {
    phoneSize(tester);
    final run = <String, dynamic>{
      'run_id': 'run-captcha-1',
      'kind': 'career-apply',
      'state': 'ok',
      'running': false,
      'queued': false,
      'application_outcomes': [
        {
          'job_id': 950,
          'title': 'DevOps Engineer',
          'company': 'Acme',
          'state': 'human_check',
          'status': 'captcha',
          'reason': 'CAPTCHA detected',
          'display': {
            'state': 'human_check',
            'label': 'Human check on site',
            'action': 'solve_on_site',
            'url': '',
          },
        },
      ],
    };

    await tester.pumpWidget(
      testApp(
        const RunDetailScreen(runId: 'run-captcha-1'),
        runDetail: (id) async => run,
        client: testClient(
          handler: (req) async => _toolResponse(req.url.path.split('/').last, {}),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Some applications need your review before continuing.'),
      findsOneWidget,
    );
    expect(find.text('Human check on site'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('CareerPageFinderSection shows Needs review for human_check captcha job', (
    tester,
  ) async {
    phoneSize(tester);
    final client = testClient(
      handler: (req) async {
        final last = req.url.path.split('/').last;
        if (last == 'profile') {
          return http.Response(
            jsonEncode({
              'profile': {
                'search': {
                  'keywords': ['DevOps Engineer'],
                  'locations': ['Remote'],
                },
              },
            }),
            200,
          );
        }
        if (last == 'career_page_scan') {
          return _toolResponse(last, {'run_id': 'cp-hc-1'});
        }
        if (last == 'cp-hc-1') {
          return http.Response(
            '{"state":"ok","running":false,"queued":false}',
            200,
          );
        }
        if (last == 'career_page_results') {
          return _toolResponse(last, {
            'status': 'ok',
            'pages_done': 1,
            'pages_total': 1,
            'found': 1,
            'matching': 1,
            'saved_new': 1,
            'pages': [
              {
                'target': 'https://boards.greenhouse.io/acme',
                'status': 'ok',
                'found': 1,
                'error': '',
              },
            ],
            'jobs': [
              {
                'id': 701,
                'title': 'DevOps Engineer',
                'company': 'Acme',
                'location': 'Remote',
                'url': 'https://boards.greenhouse.io/acme/jobs/701',
                'score': 90,
                'matches_profile': true,
                'match_reason': '',
                'status': 'scored',
                'application_state': 'human_check',
                'application_outcome': {
                  'state': 'human_check',
                  'status': 'captcha',
                  'reason': 'CAPTCHA detected',
                },
                'display': {
                  'state': 'human_check',
                  'label': 'Human check on site',
                  'action': 'solve_on_site',
                  'url': '',
                },
              },
            ],
          });
        }
        return _toolResponse(last, {});
      },
    );

    await tester.pumpWidget(
      testApp(const GlobalSearchScreen(initialMode: 'career'), client: client),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('career-submode:find')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const ValueKey('career-finder-urls')),
      'https://boards.greenhouse.io/acme',
    );
    final goBtn = find.byKey(const ValueKey('career-finder-submit'));
    await reveal(tester, goBtn);
    await tester.tap(goBtn);
    await tester.pumpAndSettle();

    expect(find.text('Needs review'), findsOneWidget);
    expect(find.text('CAPTCHA detected'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}
