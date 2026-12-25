import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'ui_regression_test.dart' show testApp, testClient;

http.Response _toolResponse(
  String tool,
  Map<String, dynamic> result, {
  bool error = false,
}) => http.Response(
  jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
  200,
);

void main() {
  test('menu tabHomes renames Career Sites to Career', () {
    final matches = tabHomesMatching('career');
    expect(matches.any((h) => h.label == 'Search > Career'), isTrue);
    expect(matches.any((h) => h.label == 'Search > Career Sites'), isFalse);
  });

  testWidgets('Search tab is renamed Career with segmented control', (tester) async {
    phoneSize(tester);
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (req) async {
            if (req.url.path.endsWith('/profile')) {
              return http.Response(
                jsonEncode({
                  'profile': {
                    'search': {
                      'keywords': ['DevOps Engineer'],
                      'locations': ['Pune'],
                    },
                  },
                }),
                200,
              );
            }
            return _toolResponse(req.url.path.split('/').last, {});
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Career'), findsOneWidget);
    expect(find.text('Career Sites'), findsNothing);

    await tester.tap(find.byKey(const ValueKey('search-mode:career')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('career-submode:sites')), findsOneWidget);
    expect(find.byKey(const ValueKey('career-submode:find')), findsOneWidget);
    // Default option is existing "Career sites" unchanged
    expect(find.byKey(const ValueKey('search-career-card')), findsOneWidget);

    // Switch to "Find jobs on career page"
    await tester.tap(find.byKey(const ValueKey('career-submode:find')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('career-finder-card')), findsOneWidget);
    expect(find.text('DevOps Engineer'), findsOneWidget);
    expect(find.text('Pune'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'Find jobs shows every job, page errors, persists across tabs, defaults to matching + dry run, and shows apply results',
    (tester) async {
      phoneSize(tester);
      Map<String, dynamic>? scanBody;
      Map<String, dynamic>? applyBody;

      final client = testClient(
        handler: (req) async {
          final path = req.url.path;
          final last = path.split('/').last;
          if (last == 'profile') {
            return http.Response(
              jsonEncode({
                'profile': {
                  'search': {
                    'keywords': ['Platform Engineer'],
                    'locations': ['Remote'],
                  },
                },
              }),
              200,
            );
          }
          if (last == 'career_page_scan') {
            scanBody = jsonDecode(req.body) as Map<String, dynamic>;
            return _toolResponse(last, {'run_id': 'cp-1'});
          }
          if (last == 'cp-1') {
            return http.Response(
              '{"state":"ok","running":false,"queued":false}',
              200,
            );
          }
          if (last == 'career_page_results') {
            return _toolResponse(last, {
              'status': 'partial',
              'pages_done': 2,
              'pages_total': 2,
              'found': 2,
              'matching': 1,
              'saved_new': 2,
              'pages': [
                {
                  'target': 'https://boards.greenhouse.io/acme',
                  'status': 'ok',
                  'found': 2,
                  'error': '',
                },
                {
                  'target': 'http://169.254.169.254/latest',
                  'status': 'error',
                  'found': 0,
                  'error': 'Refused: link-local or metadata address is not allowed.',
                },
              ],
              'jobs': [
                {
                  'id': 501,
                  'title': 'Platform Engineer',
                  'company': 'Acme',
                  'location': 'Remote',
                  'url': 'https://boards.greenhouse.io/acme/jobs/501',
                  'score': 86,
                  'matches_profile': true,
                  'match_reason': '',
                  'status': 'scored',
                  'application_method': 'career',
                },
                {
                  'id': 502,
                  'title': 'Sales Director',
                  'company': 'Acme',
                  'location': 'Mumbai',
                  'url': 'https://boards.greenhouse.io/acme/jobs/502',
                  'score': 0,
                  'matches_profile': false,
                  'match_reason': 'title filter',
                  'status': 'skip',
                  'application_method': 'career',
                },
              ],
            });
          }
          if (last == 'apply_to_jobs') {
            applyBody = jsonDecode(req.body) as Map<String, dynamic>;
            return _toolResponse(last, {
              'run_id': 'apply-1',
              'run_ids': ['apply-1'],
              'accepted_job_ids': [501],
              'skipped': [
                {'job_id': 502, 'reason': 'Title outside profile'},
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
        'https://boards.greenhouse.io/acme\nhttp://169.254.169.254/latest',
      );
      final goBtn = find.byKey(const ValueKey('career-finder-submit'));
      await reveal(tester, goBtn);
      await tester.tap(goBtn);
      await tester.pumpAndSettle();

      expect(scanBody, isNotNull);
      expect(scanBody!['urls'], [
        'https://boards.greenhouse.io/acme',
        'http://169.254.169.254/latest',
      ]);

      // Plain page error shown
      expect(find.textContaining('169.254.169.254'), findsWidgets);
      expect(find.textContaining('Refused'), findsWidgets);

      // EVERY job shown (matching AND non-matching) — 'Platform Engineer' appears in both the prefilled role field and job card.
      expect(find.text('Platform Engineer'), findsWidgets);
      expect(find.text('Sales Director'), findsOneWidget);
      expect(find.text('Matches profile'), findsOneWidget);
      expect(find.textContaining('title filter'), findsOneWidget);

      // Persist across switching Search tabs and back
      final boardsTab = find.byKey(const ValueKey('search-mode:boards'));
      await reveal(tester, boardsTab);
      await tester.tap(boardsTab);
      await tester.pumpAndSettle();
      final careerTab = find.byKey(const ValueKey('search-mode:career'));
      await reveal(tester, careerTab);
      await tester.tap(careerTab);
      await tester.pumpAndSettle();
      expect(find.text('Platform Engineer'), findsWidgets);
      expect(find.text('Sales Director'), findsOneWidget);

      // Default selection = all matching (1 job: #501), default mode = Dry run
      final reviewBtn = find.byKey(const ValueKey('career-finder-review'));
      await reveal(tester, reviewBtn);
      expect(find.text('Review selected (1)'), findsOneWidget);
      await tester.tap(reviewBtn);
      await tester.pumpAndSettle();

      // Reuses Boards confirm bottom sheet with explicit Test first / Apply now buttons
      expect(find.text('Apply to this job'), findsOneWidget);
      final confirmBtn = find.byKey(const ValueKey('test-first-button'));
      await tester.dragUntilVisible(
        confirmBtn,
        find.byType(ListView).last,
        const Offset(0, -200),
      );
      await tester.pumpAndSettle();
      expect(find.text('Test first (sends nothing)'), findsOneWidget);
      await tester.tap(confirmBtn);
      await tester.pumpAndSettle();

      expect(applyBody, isNotNull);
      expect(applyBody!['job_ids'], [501]);
      expect(applyBody!['dry_run'], isTrue);
      // Skip reason returned by apply_to_jobs is shown on the same screen
      expect(find.text('Title outside profile'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
