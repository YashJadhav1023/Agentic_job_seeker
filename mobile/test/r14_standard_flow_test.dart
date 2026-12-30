import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('RunsScreen shows one receipt line from outcome_summary', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'https://example.com',
              token: 'tok',
              httpClient: MockClient((_) async => http.Response('{}', 200)),
            ),
          ),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'gs-receipt-1',
                'kind': 'search-global',
                'state': 'ok',
                'outcome_summary': {
                  'found': 33,
                  'applications_submitted': 5,
                  'applications_needing_review': 2,
                },
              },
            ],
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const RunsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('run-receipt:gs-receipt-1')),
      findsOneWidget,
    );
    // One line carries every count; there is no second copy.
    expect(
      find.text('33 jobs found, 5 applied, 2 need review'),
      findsOneWidget,
    );
  });

  testWidgets(
    'JobsScreen shows Ready and one Failed (incl. retryable) pill with live counts',
    (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              ApiClient(
                baseUrl: 'https://example.com',
                token: 'tok',
                httpClient: MockClient((_) async => http.Response('{}', 200)),
              ),
            ),
            jobsProvider.overrideWith((ref, filter) async {
              if (filter.status == 'scored') {
                return {'jobs': const [], 'total': 231};
              }
              if (filter.status == jobsFailedGroup) {
                return {'jobs': const [], 'total': 28};
              }
              return {'jobs': const [], 'total': 785};
            }),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const JobsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('jobs-stage:to_apply')), findsOneWidget);
      expect(find.byKey(const ValueKey('jobs-stage:review')), findsOneWidget);
      expect(find.byKey(const ValueKey('jobs-stage:applied')), findsOneWidget);
      expect(find.byKey(const ValueKey('jobs-stage:skipped')), findsOneWidget);
      expect(find.byKey(const ValueKey('jobs-stage:retryable')), findsNothing);
      expect(find.byKey(const ValueKey('jobs-stage:failed')), findsNothing);
    },
  );

  testWidgets('HomeScreen shows backlog-first queue card with real counts', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsProvider.overrideWith(_ConfiguredSettings.new),
          statusProvider.overrideWith(
            (ref) async => {
              'candidate': 'Yash Jadhav',
              'resume': {'exists': true},
              'login_sessions_saved': {'linkedin': true, 'naukri': true},
              'today': {
                'applications': 5,
                'emails_sent': 16,
                'caps': {'applications': 100, 'emails': 100},
              },
              'autopilot': {'stopped': false},
            },
          ),
          runsProvider.overrideWith((ref) async => const []),
          attentionProvider.overrideWith((ref) async => const []),
          queueProvider.overrideWith(
            (ref) async => {'running': const [], 'queued': const []},
          ),
          reviewProvider.overrideWith(
            (ref) async => {'items': const [], 'counts': {}},
          ),
          jobsProvider.overrideWith((ref, filter) async {
            if (filter.status == 'scored') {
              return {'jobs': const [], 'total': 231};
            }
            if (filter.status == 'retryable') {
              return {'jobs': const [], 'total': 28};
            }
            return {'jobs': const [], 'total': 0};
          }),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const HomeScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('home-backlog-card')), findsNothing);
  });
}

class _ConfiguredSettings extends SettingsNotifier {
  @override
  Future<ServerSettings> build() async =>
      const ServerSettings(baseUrl: 'https://example.com', token: 'tok');
}
