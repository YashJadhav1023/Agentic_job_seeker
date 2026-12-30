import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/recruiter_inbox_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

void main() {
  test('jobSource formats careerops and post into readable labels', () {
    expect(jobSource({'source': 'careerops'}), 'Career');
    expect(jobSource({'source': 'post'}), 'Hiring post');
    expect(jobSource({'source': 'jobspy-linkedin'}), 'LinkedIn');
    expect(jobSource({'source': 'jobspy-naukri'}), 'Naukri');
  });

  test('runOutcomeText uses plain short label for retry later', () {
    final text = runOutcomeText({
      'outcome_summary': {'applications_retryable': 2},
    });
    expect(text, '2 to retry later');
  });

  testWidgets(
    'Retryable job card shows actual failure reason instead of skills',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: const Scaffold(
            body: JobCard(
              job: {
                'id': 42,
                'title': 'DevOps Engineer',
                'company': 'Acme',
                'source': 'careerops',
                'status': 'retryable',
                'detail': 'TargetClosedError during browser launch',
                'matched': ['Kubernetes', 'Docker'],
              },
            ),
          ),
        ),
      );
      expect(find.textContaining('Company site'), findsOneWidget);
      expect(find.textContaining('TargetClosedError'), findsOneWidget);
      expect(find.textContaining('Matching skills:'), findsNothing);
    },
  );

  testWidgets('Jobs To apply empty state uses stage-specific copy', (
    tester,
  ) async {
    final client = testClient(
      handler: (req) async {
        if (req.url.path == '/api/v1/jobs') {
          return http.Response(
            jsonEncode({'jobs': [], 'total': 0, 'has_more': false}),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
          jobsProvider.overrideWith(
            (ref, f) async => const <String, dynamic>{
              'jobs': [],
              'total': 0,
              'has_more': false,
            },
          ),
          reviewProvider.overrideWith(
            (ref) async => const <String, dynamic>{'items': [], 'counts': {}},
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const JobsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('No jobs to apply to right now'), findsOneWidget);
    expect(find.text('Your next opportunity starts here'), findsNothing);
  });

  testWidgets('Login run detail hides View applications button', (
    tester,
  ) async {
    final client = testClient(handler: (_) async => http.Response('{}', 200));
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
          runDetailProvider.overrideWith(
            (ref, runId) async => {
              'run_id': runId,
              'kind': 'login-linkedin',
              'state': 'ok',
              'dry_run': true,
              'started': '2026-12-22T18:53:00+05:30',
              'log': const [],
            },
          ),
          statusProvider.overrideWith((ref) async => const <String, dynamic>{}),
          reviewProvider.overrideWith(
            (ref) async => const <String, dynamic>{'items': [], 'counts': {}},
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const RunDetailScreen(runId: 'login-linkedin-1'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Sign-in saved on your server.'), findsOneWidget);
    expect(find.text('View applications'), findsNothing);
  });

  testWidgets(
    'Profile initialSection answers opens the answers on a narrow screen',
    (tester) async {
      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final client = testClient(
        handler: (req) async {
          if (req.url.path == '/api/v1/profile') {
            return http.Response(
              jsonEncode({
                'yaml': 'applicant:\n  name: Test\n',
                'parsed': {
                  'applicant': {'name': 'Test'},
                },
              }),
              200,
            );
          }
          return http.Response(jsonEncode({'items': []}), 200);
        },
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const ProfileEditorScreen(initialSection: 'answers'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.widgetWithText(NrHeader, 'Saved form answers'), findsOneWidget);
      expect(find.text('No saved answers yet'), findsOneWidget);
      expect(find.text('Add an answer'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'RecruiterInbox does not prompt to connect Gmail while status loads',
    (tester) async {
      final client = testClient(
        handler: (_) async => http.Response(jsonEncode({'replies': []}), 200),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith(
              (ref) => const Stream<Map<String, dynamic>>.empty().first,
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const RecruiterInboxScreen(),
          ),
        ),
      );
      await tester.pump();
      expect(find.textContaining('Connect Gmail in Settings'), findsNothing);
    },
  );

  testWidgets(
    'WhatsApp shows friendly activation hint for 503 or license errors',
    (tester) async {
      final client = testClient(handler: (_) async => http.Response('{}', 200));
      await tester.pumpWidget(
        ProviderScope(
          key: const ValueKey('wa-503'),
          overrides: [
            clientProvider.overrideWithValue(client),
            whatsappProvider.overrideWith(
              (ref) async => const {
                'configured': true,
                'linked': false,
                'gateway_error': 'HTTP 503 service not activated',
              },
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const WhatsAppScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining("isn't activated yet"), findsOneWidget);
      expect(find.textContaining('license registration'), findsOneWidget);

      await tester.pumpWidget(
        ProviderScope(
          key: const ValueKey('wa-empty-err'),
          overrides: [
            clientProvider.overrideWithValue(client),
            whatsappProvider.overrideWith(
              (ref) async => const {
                'configured': true,
                'linked': false,
                'gateway_error': '   ',
              },
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const WhatsAppScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('temporarily unavailable'), findsNothing);
      expect(find.textContaining("isn't activated yet"), findsNothing);
      expect(find.textContaining('license registration'), findsNothing);
    },
  );
}
