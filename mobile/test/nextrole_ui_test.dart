import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/match_ring.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('NextRole lightTheme uses crisp light palette and darkTheme stays dark', () {
    expect(AppTheme.lightTheme.brightness, Brightness.light);
    expect(AppTheme.lightTheme.scaffoldBackgroundColor, AppTheme.lightBackground);
    expect(AppTheme.darkTheme.brightness, Brightness.dark);
  });

  testWidgets('MatchRing renders rounded score and clamps bounds', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: const Scaffold(
          body: Column(
            children: [
              MatchRing(score: 87.6),
              MatchRing(score: -10),
              MatchRing(score: 150),
            ],
          ),
        ),
      ),
    );
    expect(find.text('88%'), findsOneWidget);
    expect(find.text('0%'), findsOneWidget);
    expect(find.text('100%'), findsOneWidget);
  });

  testWidgets('FeatureMenuScreen shows AI Memory Vault and key real features', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          darkTheme: AppTheme.darkTheme,
          themeMode: ThemeMode.light,
          home: const FeatureMenuScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('theme-mode-toggle')),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.byKey(const ValueKey('theme-mode-toggle')), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byType(TextField),
      -300,
      scrollable: find.byType(Scrollable).first,
    );

    for (final label in [
      'Full Autopilot',
      'Candidate Profile',
      'Recruiter Inbox',
      'Settings & Linked Accounts',
      'Verify Email',
      'Server Status',
      'Reports',
    ]) {
      await tester.enterText(find.byType(TextField), label);
      await tester.pumpAndSettle();
      expect(
        find.byKey(ValueKey('feature:$label')),
        findsOneWidget,
        reason: 'Expected FeatureMenuScreen to expose $label',
      );
    }
    // All Tools is found under Advanced (Developer Tools) when searched.
    await tester.enterText(find.byType(TextField), 'All Tools');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('feature:All Tools')), findsOneWidget);
    // Zero duplication: these live in a bottom tab or in Settings.
    for (final label in [
      'AI Memory Vault',
      'Link Accounts',
      'Phone Alerts',
      'WhatsApp Bulk Outreach',
      'Autopilot Controls',
      'Apply on LinkedIn',
      'Apply on Naukri',
      'Apply on Indeed',
      'Apply to Jobs',
      'Company Career Search',
      'Company Career Applications',
      'Hiring Posts',
      'Search Jobs',
      'Saved Jobs & Applications',
      'Run History',
      'Schedule',
      'Find HR Emails',
      'Send HR Emails',
      'HR Contacts',
      'Review Pending Actions',
    ]) {
      expect(
        find.byKey(ValueKey('feature:$label')),
        findsNothing,
        reason: '$label must have exactly one home outside the Menu',
      );
    }
    // Searching a moved feature finds its canonical home instead.
    await tester.enterText(find.byType(TextField), 'whatsapp');
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('feature:Settings & Linked Accounts')),
      findsOneWidget,
    );
  });

  testWidgets('GlobalSearchScreen shows NextRole search quick-switch bar', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'https://jobs.example.com',
              token: 't' * 40,
              httpClient: MockClient((_) async => http.Response('{}', 200)),
            ),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.darkTheme,
          home: const GlobalSearchScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('search-mode-bar')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:boards')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:career')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:posts')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:hr')), findsOneWidget);
  });

  testWidgets('JobsScreen shows NextRole pipeline stage pills', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'https://jobs.example.com',
              token: 't' * 40,
              httpClient: MockClient((_) async => http.Response('{}', 200)),
            ),
          ),
          jobsProvider.overrideWith((ref, filter) async => {'jobs': const [], 'total': 0}),
        ],
        child: MaterialApp(
          theme: AppTheme.darkTheme,
          home: const JobsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('jobs-pipeline-pills')), findsOneWidget);
    expect(find.byKey(const ValueKey('jobs-stage:all')), findsOneWidget);
    expect(find.byKey(const ValueKey('jobs-stage:review')), findsOneWidget);
    expect(find.byKey(const ValueKey('jobs-stage:previewed')), findsOneWidget);
    expect(find.byKey(const ValueKey('jobs-stage:applied')), findsOneWidget);
    expect(find.byKey(const ValueKey('jobs-stage:failed')), findsOneWidget);
  });

  testWidgets('RunsScreen shows Live Timeline and Schedule bar', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'https://jobs.example.com',
              token: 't' * 40,
              httpClient: MockClient((_) async => http.Response('{}', 200)),
            ),
          ),
          runsProvider.overrideWith((ref) async => const []),
        ],
        child: MaterialApp(
          theme: AppTheme.darkTheme,
          home: const RunsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('runs-mode-bar')), findsOneWidget);
    expect(find.byKey(const ValueKey('runs-mode:timeline')), findsOneWidget);
    expect(find.byKey(const ValueKey('runs-mode:schedule')), findsOneWidget);
  });

  test('themeModeProvider defaults to light and toggles cleanly', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);
    expect(container.read(themeModeProvider), ThemeMode.light);
    container.read(themeModeProvider.notifier).toggle();
    expect(container.read(themeModeProvider), ThemeMode.dark);
  });
}
