import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'search_activity_helpers.dart';
import 'ui_regression_test.dart' show testApp, testClient;

http.Response _toolResponse(
  String tool,
  Map<String, dynamic> result, {
  bool error = false,
}) => http.Response(
  jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
  200,
);

const _jobOne = <String, dynamic>{
  'id': 101,
  'title': 'Platform Engineer',
  'company': 'Acme Cloud',
  'location': 'Remote',
  'source': 'linkedin',
  'score': 88,
  'status': 'scored',
  'apply_type': 'external',
  'url': 'https://example.test/jobs/101',
};

const _jobTwo = <String, dynamic>{
  'id': 102,
  'title': 'Site Reliability Engineer',
  'company': 'Northwind Ops',
  'location': 'Pune',
  'source': 'naukri',
  'score': 82,
  'status': 'scored',
  'apply_type': 'external',
  'url': 'https://example.test/jobs/102',
};

void main() {
  testWidgets(
    'S1: auto-apply switch is shown directly on Boards form with preview on by default',
    (tester) async {
      phoneSize(tester);
      var searchCalls = 0;
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool == 'global_search') searchCalls++;
              return _toolResponse(tool, {});
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Switch is visible on the form without opening any collapsed panel.
      expect(find.text('Application preferences'), findsNothing);
      final autoTitle = find.text('Apply automatically');
      await reveal(tester, autoTitle);
      expect(autoTitle, findsOneWidget);
      expect(find.text('Off. You pick the jobs.'), findsOneWidget);
      expect(find.text('Practice mode'), findsNothing);
      expect(find.text('Find jobs'), findsOneWidget);

      // Turning auto-apply on reveals Practice mode, defaulting to on.
      await tester.tap(autoTitle);
      await tester.pumpAndSettle();
      final previewTitle = find.text('Practice mode');
      await reveal(tester, previewTitle);
      expect(previewTitle, findsOneWidget);
      final previewSwitch = tester.widget<NrSwitch>(
        find.byKey(const ValueKey('search-practice')),
      );
      expect(previewSwitch.value, isTrue);
      expect(find.text('Find jobs and practice applying'), findsOneWidget);

      // Turning Practice mode off changes CTA and keeps live confirmation dialog.
      await tester.tap(previewTitle);
      await tester.pumpAndSettle();
      final liveCta = find.text('Find jobs and apply for real');
      await reveal(tester, liveCta);
      expect(liveCta, findsOneWidget);
      await tester.tap(liveCta);
      await tester.pumpAndSettle();
      expect(find.text('Apply to new matches automatically?'), findsOneWidget);
      await tester.tap(find.text('Keep reviewing'));
      await tester.pumpAndSettle();
      expect(searchCalls, 0);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'S2: Google Jobs and Glassdoor are unselected by default with helper text and remain selectable',
    (tester) async {
      phoneSize(tester);
      List<String>? postedSites;
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool == 'global_search') {
                final body = jsonDecode(request.body) as Map<String, dynamic>;
                postedSites = (body['sites'] as List).cast<String>();
                return _toolResponse(tool, {'run_id': 'search-s2'});
              }
              if (tool == 'search-s2') {
                return http.Response(
                  '{"state":"ok","running":false,"queued":false}',
                  200,
                );
              }
              return _toolResponse('search_results', {
                'search_status': 'no_results',
                'jobs': const [],
              });
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      await openBoardSheet(tester);
      for (final id in ['linkedin', 'indeed', 'naukri']) {
        expect(boardPicked(tester, id), isTrue, reason: id);
      }
      for (final id in ['google', 'glassdoor']) {
        expect(boardPicked(tester, id), isFalse, reason: id);
        // Each board that needs a key says so on its own row.
        expect(
          find.descendant(
            of: boardRow(id),
            matching: find.text('Needs a key, add it in Settings'),
          ),
          findsOneWidget,
        );
      }
      expect(
        find.text(
          'The key comes from OpenWeb Ninja or SerpApi. Free Feeds need no key.',
        ),
        findsOneWidget,
      );

      // Both remain selectable and are sent when selected.
      for (final id in ['google', 'glassdoor']) {
        await toggleBoardRow(tester, id);
        expect(boardPicked(tester, id), isTrue, reason: id);
      }
      await closeSheet(tester);
      final start = find.text('Find jobs');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(
        postedSites,
        containsAll(['linkedin', 'indeed', 'naukri', 'google', 'glassdoor']),
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'S3: results show selection hint above list when jobs exist and none is selected',
    (tester) async {
      phoneSize(tester);
      List<Map<String, dynamic>> returnedJobs = [_jobOne, _jobTwo];
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool == 'global_search') {
                return _toolResponse(tool, {'run_id': 'search-s3'});
              }
              if (tool == 'search-s3') {
                return http.Response(
                  '{"state":"ok","running":false,"queued":false}',
                  200,
                );
              }
              return _toolResponse('search_results', {
                'search_status': 'ok',
                'jobs': returnedJobs,
              });
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      final start = find.text('Find jobs');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();

      expect(find.text('Tap a job to read it and apply'), findsOneWidget);
      const hint = 'Tick jobs, then tap Review selected to apply.';
      expect(find.text(hint), findsNothing);
      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      expect(find.text(hint), findsOneWidget);
      final hintTop = tester.getTopLeft(find.text(hint)).dy;
      final firstCardTop = tester.getTopLeft(find.byType(JobCard).first).dy;
      expect(hintTop, lessThan(firstCardTop));

      // Ticking a job hides the hint; unticking restores it.
      await tester.tap(find.byType(JobCard).first);
      await tester.pumpAndSettle();
      expect(find.text(hint), findsNothing);
      await tester.tap(find.byType(JobCard).first);
      await tester.pumpAndSettle();
      expect(find.text(hint), findsOneWidget);

      // When no jobs are listed, the hint is not shown.
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('New search'));
      await tester.pumpAndSettle();
      returnedJobs = const [];
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(find.text(hint), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
