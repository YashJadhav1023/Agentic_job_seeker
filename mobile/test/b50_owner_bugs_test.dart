import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show phoneSize;
import 'ui_regression_test.dart' show testApp, testClient;

Map<String, dynamic> _homeStatus(Map<String, dynamic> cooldowns) => {
  'candidate': 'Yash',
  'dry_run_default': false,
  'real_actions_allowed': true,
  'login_sessions_saved': {'linkedin': true, 'naukri': true, 'indeed': true},
  'resume': {'exists': true, 'original_filename': 'Resume.pdf'},
  'today': {
    'applications': 3,
    'emails_sent': 3,
    'caps': {'applications': 100, 'emails': 100},
  },
  'autopilot': {'stopped': false, 'cooldowns': cooldowns},
  'runs': {'running': [], 'queued': [], 'max_parallel': 1},
  'missing_profile_fields': [],
  'credentials': {'gmail_app_password': true},
};

Map<String, dynamic> _noQuestionRequiresInputJob() => {
  'id': 936,
  'job_id': 936,
  'task_id': 1201,
  'title': 'DevOps Engineer 01',
  'company': '10decoders',
  'location': 'KA, India',
  'source': 'career-freehire',
  'platform': 'career',
  'application_method': 'career',
  'status': 'scored',
  'application_state': 'requires_input',
  'need': 'answer',
  'reason': 'The bot needs your answers to finish this form.',
  'url': 'https://jobs.10decoders.example/devops-01',
  'apply_url': 'https://jobs.10decoders.example/devops-01/apply',
  'questions': <Map<String, dynamic>>[],
  'display': {
    'state': 'requires_input',
    'label': 'Needs your answers',
    'action': 'answer',
    'url': 'https://jobs.10decoders.example/devops-01/apply',
  },
};

void main() {
  testWidgets(
    'initialJobId opens the job box via list_jobs fallback when missing from review inbox',
    (tester) async {
      phoneSize(tester);
      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({'counts': <String, int>{}, 'items': <dynamic>[]}),
              200,
            );
          }
          if (req.url.path == '/api/v1/tools/list_jobs') {
            final body = jsonDecode(req.body) as Map<String, dynamic>;
            final ids = (body['job_ids'] as List?) ?? const [];
            if (ids.contains(937)) {
              return http.Response(
                jsonEncode({
                  'tool': 'list_jobs',
                  'is_error': false,
                  'result': {
                    'jobs': [
                      {
                        'id': 937,
                        'title': 'DevOps Engineer 02',
                        'company': '10decoders',
                        'location': 'KA, India',
                        'source': 'career-freehire',
                        'application_method': 'career',
                        'status': 'scored',
                        'url': 'https://jobs.10decoders.example/devops-02',
                      },
                    ],
                    'total': 1,
                  },
                }),
                200,
              );
            }
            return http.Response(
              jsonEncode({
                'tool': 'list_jobs',
                'is_error': false,
                'result': {'jobs': <dynamic>[], 'total': 0},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );
      final router = buildRouter(
        initialLocation: '/jobs?stage=review&job_id=937',
      );
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();

      expect(
        find.textContaining('has no pending review questions right now'),
        findsNothing,
      );
      expect(find.text('DevOps Engineer 02'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'initialJobId opens a fallback job box even when neither review nor list_jobs has it',
    (tester) async {
      phoneSize(tester);
      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({'counts': <String, int>{}, 'items': <dynamic>[]}),
              200,
            );
          }
          if (req.url.path == '/api/v1/tools/list_jobs') {
            return http.Response(
              jsonEncode({
                'tool': 'list_jobs',
                'is_error': false,
                'result': {'jobs': <dynamic>[], 'total': 0},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );
      final router = buildRouter(
        initialLocation: '/jobs?stage=review&job_id=999',
      );
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();

      expect(
        find.textContaining('has no pending review questions right now'),
        findsNothing,
      );
      expect(find.text('Job #999'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'opening a review job from Task progress never pushes /review or breaks Jobs tab',
    (tester) async {
      phoneSize(tester);
      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/runs/run-1') {
            return http.Response(
              jsonEncode({
                'run_id': 'run-1',
                'kind': 'autopilot-selected',
                'state': 'ok',
                'running': false,
                'queued': false,
                'application_outcomes': [
                  {
                    'job_id': 937,
                    'task_id': 1202,
                    'title': 'Platform SRE',
                    'company': 'Guidewire',
                    'state': 'needs_review',
                    'status': 'no_form',
                    'reason': 'Workday did not open an application form.',
                    'url': 'https://guidewire.wd5.myworkdayjobs.com/job/937',
                  },
                ],
              }),
              200,
            );
          }
          if (req.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({'counts': <String, int>{}, 'items': <dynamic>[]}),
              200,
            );
          }
          if (req.url.path == '/api/v1/tools/list_jobs') {
            return http.Response(
              jsonEncode({
                'tool': 'list_jobs',
                'is_error': false,
                'result': {
                  'jobs': [
                    {
                      'id': 501,
                      'title': 'Cloud DevOps Engineer',
                      'company': 'Acme',
                      'location': 'Bengaluru',
                      'source': 'linkedin',
                      'status': 'scored',
                    },
                  ],
                  'total': 1,
                },
              }),
              200,
            );
          }
          if (req.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode({'is_error': false, 'result': _homeStatus(const {})}),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );
      final router = buildRouter(initialLocation: '/runs/run-1');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Platform SRE'));
      await tester.pumpAndSettle();
      // Sheet stays open showing the job; must not offer broken Open in Review push.
      expect(find.text('Platform SRE'), findsWidgets);
      expect(find.text('Open in Review'), findsNothing);
      expect(
        find.textContaining('has no pending review questions right now'),
        findsNothing,
      );

      // Dismiss sheet, switch to Jobs tab, and confirm job buttons work.
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();
      router.go('/jobs');
      await tester.pumpAndSettle();
      expect(find.byType(NextRoleNavBar), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('nav:Jobs')));
      await tester.pumpAndSettle();
      expect(find.text('Cloud DevOps Engineer'), findsOneWidget);
      await tester.tap(find.text('Cloud DevOps Engineer'));
      await tester.pumpAndSettle();
      expect(find.text('How it applies'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'requires_input job with no editable questions says Apply on company site and Open company site everywhere',
    (tester) async {
      phoneSize(tester);
      final job = _noQuestionRequiresInputJob();

      expect(applicationLabel(job), 'Apply on company site');
      expect(jobPrimaryAction(job).action, 'open_site');
      expect(jobPrimaryAction(job).label, 'Open company site');
      expect(reviewCanRetry(job), isFalse);
      expect(canApplyToJob(job), isFalse);

      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  JobCard(job: job),
                  Builder(
                    builder: (context) => ElevatedButton(
                      onPressed: () => showJobDetails(context, job),
                      child: const Text('Open box'),
                    ),
                  ),
                ],
              ),
            ),
          ),
          client: testClient(handler: (_) async => http.Response('{}', 200)),
        ),
      );
      await tester.pumpAndSettle();

      // Card assertions
      expect(find.text('Apply on company site'), findsOneWidget);
      expect(find.text('Needs your answers'), findsNothing);
      expect(find.text('Retry'), findsNothing);

      // Job box assertions
      await tester.tap(find.text('Open box'));
      await tester.pumpAndSettle();
      expect(find.text('Needs your answers'), findsNothing);
      // Build 75: owner requested a secondary Retry option inside company_site review sheets.
      expect(find.widgetWithText(NrListRow, 'Retry'), findsOneWidget);
      expect(
        find.text(
          'No editable question was captured. Open the posting to review the form before retrying.',
        ),
        findsNothing,
      );
      expect(find.text('Open company site'), findsWidgets);
      expect(find.text('Skip this job'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  test('requires_input job with editable questions still asks for answers', () {
    final job = {
      ..._noQuestionRequiresInputJob(),
      'questions': [
        {'id': 7, 'question': 'Current salary?', 'answer': '', 'qkey': 'ctc'},
      ],
    };
    expect(applicationLabel(job), 'Needs your answers');
    expect(jobPrimaryAction(job).action, 'answer');
  });

  testWidgets(
    'job box shows Career when application_method is career and omits source chip when missing',
    (tester) async {
      phoneSize(tester);
      final careerNoSource = {
        'id': 1,
        'title': 'DevOps Engineer',
        'company': '10decoders',
        'application_method': 'career',
        'status': 'scored',
      };
      final unknownSource = {
        'id': 2,
        'title': 'SRE',
        'company': 'ExampleCo',
        'status': 'scored',
      };
      expect(jobSource(careerNoSource), 'Career');
      expect(jobSource(unknownSource), isEmpty);

      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: Builder(
              builder: (context) => Column(
                children: [
                  ElevatedButton(
                    onPressed: () => showJobDetails(context, careerNoSource),
                    child: const Text('Career job'),
                  ),
                  ElevatedButton(
                    onPressed: () => showJobDetails(context, unknownSource),
                    child: const Text('Unknown job'),
                  ),
                ],
              ),
            ),
          ),
          client: testClient(handler: (_) async => http.Response('{}', 200)),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Career job'));
      await tester.pumpAndSettle();
      expect(find.text('Company site'), findsOneWidget);
      expect(find.text('Source not provided'), findsNothing);

      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Unknown job'));
      await tester.pumpAndSettle();
      expect(find.text('Source not provided'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Task progress header agrees with a Running outcome instead of saying Waiting',
    (tester) async {
      phoneSize(tester);
      final run = {
        'run_id': 'run-wait-run',
        'kind': 'autopilot-selected',
        'state': 'queued',
        'queued': true,
        'running': false,
        'started': '2026-12-26T19:16:00+05:30',
        'application_outcomes': [
          {
            'job_id': 936,
            'title': 'DevOps Engineer 01',
            'company': '10decoders',
            'state': 'running',
            'status': 'running',
          },
        ],
      };
      expect(runPhase(run), 'running');

      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/runs/run-wait-run') {
            return http.Response(jsonEncode(run), 200);
          }
          return http.Response('{}', 200);
        },
      );
      await tester.pumpWidget(
        testApp(const RunDetailScreen(runId: 'run-wait-run'), client: client),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(find.text('Waiting'), findsNothing);
      expect(find.textContaining('Waiting to start'), findsNothing);
      // The card counts what is done; the job itself says Running.
      expect(find.text('0 of 1 finished'), findsOneWidget);
      expect(find.text('Running'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Home cooldown banner shows plain calm Naukri copy with no raw BLOCKED code',
    (tester) async {
      phoneSize(tester);
      final status = _homeStatus({
        'naukri_search': 'BLOCKED naukri navigation timeout',
      });
      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode({'is_error': false, 'result': status}),
              200,
            );
          }
          if (req.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode({'counts': <String, int>{}, 'items': <dynamic>[]}),
              200,
            );
          }
          return http.Response('[]', 200);
        },
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith((ref) async => status),
            attentionProvider.overrideWith((ref) async => const []),
            pendingQuestionsProvider.overrideWith((ref) async => const []),
            reviewProvider.overrideWith(
              (ref) async => {'counts': <String, int>{}, 'items': <dynamic>[]},
            ),
            queueProvider.overrideWith(
              (ref) async => {'running': const [], 'queued': const []},
            ),
          ],
          child: const MaterialApp(home: HomeScreen()),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('BLOCKED'), findsNothing);
      expect(find.textContaining('navigation timeout'), findsNothing);
      expect(
        find.text(
          'Naukri blocks our server. Search Naukri on your phone. We try again later.',
        ),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());

      // When the server includes a retry time, preserve it in plain words.
      final statusWithTime = _homeStatus({
        'naukri_search':
            'BLOCKED naukri navigation timeout. Resumes 01:30 tomorrow',
      });
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith((ref) async => statusWithTime),
            attentionProvider.overrideWith((ref) async => const []),
            pendingQuestionsProvider.overrideWith((ref) async => const []),
            reviewProvider.overrideWith(
              (ref) async => {'counts': <String, int>{}, 'items': <dynamic>[]},
            ),
            queueProvider.overrideWith(
              (ref) async => {'running': const [], 'queued': const []},
            ),
          ],
          child: const MaterialApp(home: HomeScreen()),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('BLOCKED'), findsNothing);
      expect(
        find.text(
          'Naukri blocks our server. Search Naukri on your phone. We try again 01:30 tomorrow.',
        ),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );
}
