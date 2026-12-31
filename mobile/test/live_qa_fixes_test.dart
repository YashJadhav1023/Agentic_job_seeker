import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/lucide_icon.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

ApiClient _mockClient() => ApiClient(
  baseUrl: 'https://jobs.example.com',
  token: 'x' * 40,
  httpClient: MockClient((req) async {
    if (req.url.path == '/api/v1/form-questions') {
      return http.Response(
        jsonEncode({
          'questions': [
            {'id': 1, 'question': 'Notice period?', 'answer': '30 days'},
          ],
        }),
        200,
      );
    }
    return http.Response('{}', 200);
  }),
);

Map<String, dynamic> _statusWithSessions(Map<String, bool> sessions) => {
  'candidate': 'Asha Rao',
  'resume': {'exists': true, 'original_filename': 'Asha_CV.pdf'},
  'missing_profile_fields': [],
  'autopilot': {'stopped': false, 'cooldowns': {}},
  'today': {
    'applications': 2,
    'emails_sent': 1,
    'caps': {'applications': 20, 'emails': 10},
  },
  'login_sessions_saved': sessions,
};

Widget _homeApp(Map<String, dynamic> status) => ProviderScope(
  overrides: [
    clientProvider.overrideWithValue(_mockClient()),
    statusProvider.overrideWith((ref) async => status),
    attentionProvider.overrideWith((ref) async => []),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    runsProvider.overrideWith((ref) async => []),
    reviewProvider.overrideWith(
      (ref) async => {'counts': <String, int>{}, 'items': []},
    ),
  ],
  child: MaterialApp(theme: AppTheme.lightTheme, home: const HomeScreen()),
);

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(390, 844);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Finder _icon(String name) =>
    find.byWidgetPredicate((w) => w is LucideIcon && w.name == name);

void main() {
  group('Fix 1: Home asks for one signed-in job site, not for all three', () {
    testWidgets('no site signed in leaves that step open, without a tick', (
      tester,
    ) async {
      _phone(tester);
      await tester.pumpWidget(
        _homeApp(
          _statusWithSessions({
            'linkedin': false,
            'naukri': false,
            'indeed': false,
          }),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('1 step left'), findsOneWidget);
      final sites = find.byKey(const ValueKey('home-setup:sites'));
      Finder inSites(Finder f) => find.descendant(of: sites, matching: f);
      expect(inSites(find.text('Sign in to one job site')), findsOneWidget);
      expect(
        inSites(
          find.textContaining(
            'With Naukri and Indeed you finish applying on your phone.',
          ),
        ),
        findsOneWidget,
      );
      // A step number, not the done tick.
      expect(inSites(find.text('3')), findsOneWidget);
      expect(inSites(_icon('circle-check')), findsNothing);
      // The resume is there, so its step has the tick in the confirmed colour.
      final resume = find.byKey(const ValueKey('home-setup:resume'));
      final tick = tester.widget<LucideIcon>(
        find.descendant(of: resume, matching: _icon('circle-check')),
      );
      expect(tick.color, NrColors.of(tester.element(resume)).confirmed);
    });

    for (final sessions in [
      {'linkedin': false, 'naukri': true, 'indeed': false},
      {'linkedin': true, 'naukri': true, 'indeed': true},
    ]) {
      testWidgets('setup leaves Home once a site is signed in: $sessions', (
        tester,
      ) async {
        _phone(tester);
        await tester.pumpWidget(_homeApp(_statusWithSessions(sessions)));
        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('home-setup')), findsNothing);
        expect(find.text('Start applying'), findsOneWidget);
      });
    }
  });

  group('Fix 2: Runs titles, mode chip, and login completion copy', () {
    test('runTitle maps send HR email variants to Recruiter emails', () {
      expect(runTitle('task-send_hr_emails'), 'Recruiter emails');
      expect(runTitle('task_send_hr_emails'), 'Recruiter emails');
      expect(runTitle('send-hr-emails'), 'Recruiter emails');
      expect(runTitle('send_hr_emails'), 'Recruiter emails');
    });

    testWidgets(
      'RunsScreen hides Preview chip and uses saved-session copy for completed login runs',
      (tester) async {
        tester.view.physicalSize = const Size(800, 1200);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final runs = <Map<String, dynamic>>[
          {
            'run_id': 'login-1',
            'kind': 'login-linkedin',
            'state': 'ok',
            'dry_run': true,
          },
          {
            'run_id': 'login-2',
            'kind': 'login_indeed',
            'state': 'ok',
            'dry_run': true,
          },
          {
            'run_id': 'login-3',
            'kind': 'login-naukri',
            'state': 'failed',
            'dry_run': true,
          },
          {
            'run_id': 'mail-1',
            'kind': 'task-send_hr_emails',
            'state': 'ok',
            'dry_run': false,
          },
          {
            'run_id': 'auto-1',
            'kind': 'autopilot',
            'state': 'ok',
            'dry_run': true,
          },
        ];

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(_mockClient()),
              runsProvider.overrideWith((ref) async => runs),
              queueProvider.overrideWith(
                (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const RunsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recruiter emails'), findsOneWidget);
        expect(find.text('Sign-in saved on your server.'), findsNWidgets(2));
        // Only the autopilot dry-run says Practice, as the start of its line.
        expect(find.textContaining('Practice'), findsOneWidget);
        expect(
          find.text('Practice finished. No emails or applications were sent.'),
          findsOneWidget,
        );
        // Failed login run does not claim sign-in was saved.
        expect(
          find.textContaining(
            'The sign-in to Naukri was not finished, so nothing was saved.',
          ),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'RunDetailScreen omits Preview chip and preview note for completed login runs',
      (tester) async {
        final run = <String, dynamic>{
          'run_id': 'login-detail-1',
          'kind': 'login-linkedin',
          'state': 'ok',
          'dry_run': true,
        };
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(_mockClient()),
              runDetailProvider('login-detail-1')
                  .overrideWith((ref) async => run),
              runsProvider.overrideWith((ref) async => [run]),
              statusProvider.overrideWith(
                (ref) async => _statusWithSessions({
                  'linkedin': true,
                  'naukri': false,
                  'indeed': false,
                }),
              ),
              attentionProvider.overrideWith((ref) async => []),
              queueProvider.overrideWith(
                (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
              ),
              profileProvider.overrideWith((ref) async => {'profile': {}}),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const RunDetailScreen(runId: 'login-detail-1'),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('LinkedIn sign-in'), findsOneWidget);
        expect(find.text('Sign-in saved on your server.'), findsOneWidget);
        expect(find.text('Practice'), findsNothing);
        expect(
          find.text('Practice mode: nothing was sent to employers.'),
          findsNothing,
        );
        expect(
          find.text('Practice finished. No emails or applications were sent.'),
          findsNothing,
        );
      },
    );
  });

  group('Fix 3: emailed stage badge label', () {
    testWidgets('jobStageBadge labels emailed jobs as Emailed', (tester) async {
      late (String, Color, Color) badge;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Builder(
            builder: (context) {
              badge = jobStageBadge(context, {'status': 'emailed'});
              return const SizedBox.shrink();
            },
          ),
        ),
      );
      expect(badge.$1, 'Emailed');
    });
  });
}
