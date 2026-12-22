import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/lucide_icon.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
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

void main() {
  group('Fix 1: Home setup readiness requires all platforms linked', () {
    testWidgets(
      'missing LinkedIn shows 2 / 3 Ready with warn badge and alert icon',
      (tester) async {
        _phone(tester);
        await tester.pumpWidget(
          _homeApp(
            _statusWithSessions({
              'linkedin': false,
              'naukri': true,
              'indeed': true,
            }),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('2 / 3 Ready'), findsOneWidget);
        expect(find.text('3 / 3 Ready'), findsNothing);
        expect(
          find.text('2. Naukri & Indeed linked · add LinkedIn'),
          findsOneWidget,
        );
        expect(find.text('Naukri · Phone apply'), findsOneWidget);

        final readyBadge = tester.widget<NrBadge>(
          find.widgetWithText(NrBadge, '2 / 3 Ready'),
        );
        final ctx = tester.element(find.byKey(const ValueKey('home-setup')));
        expect(readyBadge.background, AppTheme.warnSoftOf(ctx));
        expect(readyBadge.foreground, AppTheme.warnOf(ctx));

        final platformRow = find.ancestor(
          of: find.text('2. Naukri & Indeed linked · add LinkedIn'),
          matching: find.byType(NrSoftRow),
        );
        final icon = tester.widget<LucideIcon>(
          find.descendant(of: platformRow, matching: find.byType(LucideIcon)),
        );
        expect(icon.name, 'circle-alert');
        expect(icon.color, AppTheme.warnAccentOf(ctx));
      },
    );

    testWidgets(
      'all three platforms linked shows 3 / 3 Ready with check icon',
      (tester) async {
        _phone(tester);
        await tester.pumpWidget(
          _homeApp(
            _statusWithSessions({
              'linkedin': true,
              'naukri': true,
              'indeed': true,
            }),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('3 / 3 Ready'), findsOneWidget);
        expect(
          find.text('2. LinkedIn, Naukri & Indeed linked'),
          findsOneWidget,
        );

        final readyBadge = tester.widget<NrBadge>(
          find.widgetWithText(NrBadge, '3 / 3 Ready'),
        );
        final ctx = tester.element(find.byKey(const ValueKey('home-setup')));
        expect(readyBadge.background, AppTheme.successSoftOf(ctx));
        expect(readyBadge.foreground, AppTheme.successOf(ctx));

        final platformRow = find.ancestor(
          of: find.text('2. LinkedIn, Naukri & Indeed linked'),
          matching: find.byType(NrSoftRow),
        );
        final icon = tester.widget<LucideIcon>(
          find.descendant(of: platformRow, matching: find.byType(LucideIcon)),
        );
        expect(icon.name, 'circle-check');
      },
    );
  });

  group('Fix 2: Runs titles, mode chip, and login completion copy', () {
    test('runTitle maps send HR email variants to Send HR Emails', () {
      expect(runTitle('task-send_hr_emails'), 'Send HR Emails');
      expect(runTitle('task_send_hr_emails'), 'Send HR Emails');
      expect(runTitle('send-hr-emails'), 'Send HR Emails');
      expect(runTitle('send_hr_emails'), 'Send HR Emails');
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
                (ref) async => {
                  'running': [],
                  'queued': [],
                  'max_parallel': 4,
                },
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const RunsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Send HR Emails'), findsOneWidget);
        expect(find.text('Sign-in saved on your server.'), findsNWidgets(2));
        // Only the autopilot dry-run keeps the Preview badge and preview copy.
        expect(find.text('Preview'), findsOneWidget);
        expect(
          find.text('Preview finished. No emails or applications submitted.'),
          findsOneWidget,
        );
        // Failed login run does not claim sign-in was saved.
        expect(
          find.text(
            'This task could not finish. Open details to see what happened.',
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
              runDetailProvider('login-detail-1').overrideWith((ref) async => run),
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
                (ref) async => {
                  'running': [],
                  'queued': [],
                  'max_parallel': 4,
                },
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
        expect(find.text('Preview'), findsNothing);
        expect(
          find.text('Preview only. Nothing was sent to employers.'),
          findsNothing,
        );
        expect(
          find.text('Preview finished. No emails or applications submitted.'),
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
