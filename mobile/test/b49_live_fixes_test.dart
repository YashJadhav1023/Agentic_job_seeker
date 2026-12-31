import 'dart:convert';

import 'package:agentic_job_seeker/models/application_launch.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  // -------------------------------------------------------------- Item 1
  testWidgets(
    'showApplicationLaunchFeedback snackbar auto-dismisses and stops blocking bottom taps',
    (tester) async {
      phoneSize(tester);
      var tapped = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Align(
              alignment: Alignment.bottomCenter,
              child: FilledButton(
                onPressed: () => tapped++,
                child: const Text('Technical details'),
              ),
            ),
            floatingActionButton: Builder(
              builder: (context) => FloatingActionButton(
                onPressed: () {
                  showApplicationLaunchFeedback(
                    context,
                    const ApplicationLaunch(
                      acceptedIds: {542},
                      skipped: [],
                      jobRunIds: {542: 'run-542'},
                      runIds: ['run-542'],
                    ),
                    const [],
                    preview: true,
                    runId: 'run-542',
                  );
                },
                child: const Icon(Icons.play_arrow),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.byType(FloatingActionButton));
      await tester.pumpAndSettle();
      expect(
        find.text('Practice run started. 1 selected job queued.'),
        findsOneWidget,
      );
      final snack = tester.widget<SnackBar>(find.byType(SnackBar));
      expect(snack.persist, isFalse);

      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.byType(SnackBar), findsNothing);

      await tester.tap(find.text('Technical details'));
      await tester.pump();
      expect(tapped, 1);
    },
  );

  testWidgets(
    'showReviewActionFeedback snackbar with View progress auto-dismisses',
    (tester) async {
      phoneSize(tester);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Builder(
              builder: (context) => Center(
                child: FilledButton(
                  onPressed: () {
                    showReviewActionFeedback(context, {
                      'done': [1],
                      'skipped': [],
                      'run_id': 'run-r1',
                    });
                  },
                  child: const Text('Trigger'),
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Trigger'));
      await tester.pumpAndSettle();
      expect(find.text('View progress'), findsOneWidget);
      final snack = tester.widget<SnackBar>(find.byType(SnackBar));
      expect(snack.persist, isFalse);

      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.byType(SnackBar), findsNothing);
    },
  );

  // -------------------------------------------------------------- Item 2
  testWidgets(
    'owner-skipped job shows Skipped on card badge, job sheet chip, and latest attempt',
    (tester) async {
      phoneSize(tester);
      final skippedWithDisplay = <String, dynamic>{
        'id': 540,
        'title': 'Devops Engineer (AWS)',
        'company': 'Particle41',
        'location': 'Argentina - Remote',
        'source': 'career-freehire',
        'status': 'skip',
        'reason': 'Skipped by owner in review inbox',
        'application_state': 'cancelled',
        'application_dry_run': false,
        'application_outcome': {
          'status': 'unresolved',
          'reason_code': 'ats_unanswered',
          'reason': 'required Greenhouse fields not answerable: Start date',
        },
        'display': {
          'state': 'skipped',
          'label': 'Skipped',
          'action': 'view',
          'url': '',
        },
        'score': 100,
      };
      // Without display (older cached payload) it must still say Skipped.
      final skippedNoDisplay = Map<String, dynamic>.from(skippedWithDisplay)
        ..remove('display');

      expect(jobState(skippedNoDisplay), 'skip');
      expect(latestAttemptLines(skippedWithDisplay).first, 'Result: Skipped');

      await tester.pumpWidget(
        testApp(Scaffold(body: JobCard(job: skippedWithDisplay))),
      );
      await tester.pumpAndSettle();
      expect(find.text('Skipped'), findsOneWidget);
      expect(find.text('Needs your answers'), findsNothing);
      expect(find.text('Cancelled'), findsNothing);

      await tester.tap(find.text('Skipped'));
      await tester.pumpAndSettle();
      Finder inSheet(String text) =>
          find.descendant(of: find.byType(NrSheet), matching: find.text(text));
      expect(inSheet('Skipped'), findsOneWidget);
      expect(inSheet('Cancelled'), findsNothing);
      await tester.scrollUntilVisible(
        find.text('Result: Skipped'),
        200,
        scrollable: find.byType(Scrollable).last,
      );
      expect(find.text('Result: Skipped'), findsOneWidget);
    },
  );

  // -------------------------------------------------------------- Item 3
  testWidgets(
    'search header count matches rendered job cards including duplicate text cards',
    (tester) async {
      phoneSize(tester);
      final jobs = List.generate(
        15,
        (i) => <String, dynamic>{
          'id': 1000 + i,
          'title': i < 2 ? 'DevOps Engineer' : 'DevOps Engineer $i',
          'company': i < 2 ? 'CAI' : 'Company $i',
          'location': i < 2 ? 'Pune' : 'Remote',
          'url': 'https://co$i.example.com/jobs/$i',
          'source': 'career',
          'application_method': 'career',
          'status': i >= 12 ? 'skip' : 'scored',
          'reason': i >= 12 ? 'Apply on the company site yourself' : '',
          'score': i >= 12 ? 0 : 90 - i,
        },
      );
      final client = testClient(
        handler: (req) async {
          final last = req.url.path.split('/').last;
          if (last == 'global_search') {
            return http.Response(
              jsonEncode({
                'tool': last,
                'is_error': false,
                'result': {'run_id': 'gs-15'},
              }),
              200,
            );
          }
          if (last == 'gs-15') {
            return http.Response(
              '{"state":"ok","running":false,"queued":false}',
              200,
            );
          }
          if (last == 'search_results') {
            return http.Response(
              jsonEncode({
                'tool': last,
                'is_error': false,
                'result': {'search_status': 'ok', 'found': 15, 'jobs': jobs},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        testApp(const GlobalSearchScreen(), client: client),
      );
      await tester.pumpAndSettle();
      await reveal(tester, find.text('Find jobs'));
      await tester.tap(find.text('Find jobs'));
      await tester.pumpAndSettle();

      expect(find.text('15 jobs found'), findsOneWidget);
      final foundIds = <int>{};
      final scrollable = find.byType(Scrollable).first;
      for (var step = 0; step < 30; step++) {
        for (final widget in tester.widgetList<JobCard>(find.byType(JobCard))) {
          foundIds.add(jobId(widget.job)!);
        }
        await tester.drag(scrollable, const Offset(0, -450));
        await tester.pumpAndSettle();
      }
      for (final widget in tester.widgetList<JobCard>(find.byType(JobCard))) {
        foundIds.add(jobId(widget.job)!);
      }
      expect(foundIds.length, 15);
    },
  );

  // -------------------------------------------------------------- Item 4
  testWidgets(
    'career form job hides stale HR-email No verified contact yet reason',
    (tester) async {
      phoneSize(tester);
      final careerJob = <String, dynamic>{
        'id': 542,
        'title': 'Devops Engineer (Azure)',
        'company': 'Particle41',
        'location': 'Mexico - Remote',
        'source': 'career-freehire',
        'application_method': 'career',
        'status': 'scored',
        'reason': 'No verified contact yet (match confidence is too low; mailbox could not be verified). The application route is unchanged.',
        'application_state': 'requires_input',
        'display': {
          'state': 'requires_input',
          'label': 'Needs your answers',
          'action': 'open_site',
          'url': 'https://job-boards.greenhouse.io/particle41/jobs/542',
        },
        'score': 100,
      };
      expect(jobUsefulReason(careerJob), isEmpty);

      final outreachJob = Map<String, dynamic>.from(careerJob)
        ..['source'] = 'linkedin'
        ..['application_method'] = 'email'
        ..['status'] = 'no_contact';
      expect(jobUsefulReason(outreachJob), contains('No verified contact yet'));

      await tester.pumpWidget(testApp(Scaffold(body: JobCard(job: careerJob))));
      await tester.pumpAndSettle();
      expect(find.textContaining('No verified contact yet'), findsNothing);
      expect(
        find.textContaining('mailbox could not be verified'),
        findsNothing,
      );
    },
  );

  // -------------------------------------------------------------- Item 6
  test('readableReason uses plain words for declined salary-range checkboxes', () {
    const raw =
        'required fields not answerable: '
        r'$36,000 to $45,000 per year (saved answer declined this required consent); '
        r'$46,000 or more per year (saved answer declined this required consent) '
        '(answer in the app under form_questions; employer-specific answers stay with this company)';
    final plain = readableReason(raw);
    expect(
      plain,
      contains('You answered No to every salary range this form offers'),
    );
    expect(plain, isNot(contains('declined this required consent')));

    const privacy =
        'required fields not answerable: I agree to the privacy policy (saved answer declined this required consent)';
    expect(readableReason(privacy), contains('declined this required consent'));
  });
}
