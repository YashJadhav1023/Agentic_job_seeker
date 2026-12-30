import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart'
    show reviewProvider;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _site = 'https://jobs.example.com/apply/7';

/// The app around [home] with every list empty, so each test only sets what it
/// is about. A null [questions] answer means that list cannot be loaded.
Widget _app(
  Widget home, {
  List<Map<String, dynamic>>? calls,
  Future<List<Map<String, dynamic>>> Function()? questions,
}) => ProviderScope(
  retry: (_, _) => null,
  overrides: [
    clientProvider.overrideWithValue(
      ApiClient(
        baseUrl: 'https://hub.example.com',
        token: 'x' * 40,
        httpClient: MockClient((req) async {
          if (req.url.path == '/api/v1/review/actions') {
            calls?.add(jsonDecode(req.body) as Map<String, dynamic>);
            return http.Response(
              jsonEncode({
                'results': [
                  {'job_id': 7, 'ok': true},
                ],
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        }),
      ),
    ),
    statusProvider.overrideWith(
      (ref) async => {
        'candidate': 'Asha Rao',
        'resume': {'exists': true},
        'dry_run_default': true,
        'real_actions_allowed': true,
        'today': {'applications': 0, 'emails_sent': 0, 'caps': {}},
        'autopilot': {'stopped': false, 'cooldowns': {}},
        'login_sessions_saved': {
          'linkedin': true,
          'naukri': true,
          'indeed': true,
        },
      },
    ),
    attentionProvider.overrideWith((ref) async => []),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    runsProvider.overrideWith((ref) async => []),
    reviewProvider.overrideWith((ref) async => {'counts': {}, 'items': []}),
    pendingQuestionsProvider.overrideWith(
      (ref) => (questions ?? () async => <Map<String, dynamic>>[])(),
    ),
  ],
  child: MaterialApp.router(
    theme: AppTheme.lightTheme,
    routerConfig: GoRouter(
      routes: [
        GoRoute(path: '/', builder: (_, _) => home),
        GoRoute(
          path: '/runs/:id',
          builder: (_, s) =>
              Scaffold(body: Text('run ${s.pathParameters['id']}')),
        ),
      ],
    ),
  ),
);

Widget _opener(Map<String, dynamic> job) => Scaffold(
  body: Builder(
    builder: (context) => TextButton(
      onPressed: () => showJobDetails(context, job),
      child: const Text('Open sheet'),
    ),
  ),
);

/// Needs review by its state, but the review list no longer has it.
Map<String, dynamic> _reviewJob(Map<String, dynamic> display) => {
  'id': 7,
  'title': 'Platform Engineer',
  'company': 'Acme',
  'url': _site,
  'application_state': 'needs_review',
  'application_outcome': {'submission_attempted': false},
  'display': display,
};

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets(
    'a job to finish on the company site asks for the result, and only a yes records it',
    (tester) async {
      _phone(tester);
      const channel = MethodChannel('plugins.flutter.io/url_launcher');
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(channel, (_) async => true);
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
      final calls = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        _app(
          _opener(
            _reviewJob({
              'state': 'company_site',
              'label': 'Apply on company site',
              'action': 'open_site',
              'url': _site,
            }),
          ),
          calls: calls,
        ),
      );
      await tester.tap(find.text('Open sheet'));
      await tester.pumpAndSettle();

      Future<void> tap(String text) async {
        await tester.ensureVisible(find.text(text));
        await tester.pumpAndSettle();
        await tester.tap(find.text(text));
        await tester.pumpAndSettle();
      }

      await tap('Open company site');
      expect(find.text('Did you send this application?'), findsOneWidget);
      await tap('Not yet');
      expect(calls, isEmpty);
      await tap('Open company site');
      await tap('I applied');
      expect(calls, [
        {
          'action': 'mark_applied',
          'job_ids': [7],
        },
      ]);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('a review job that is being worked on opens its run', (
    tester,
  ) async {
    _phone(tester);
    await tester.pumpWidget(
      _app(
        _opener({
          ..._reviewJob({
            'state': 'running',
            'label': 'In progress',
            'action': 'view_progress',
          }),
          'active_run_id': 'run-9',
        }),
      ),
    );
    await tester.tap(find.text('Open sheet'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('View progress'));
    await tester.pumpAndSettle();
    expect(find.text('run run-9'), findsOneWidget);
  });

  testWidgets('Home never says all is clear while the questions are unknown', (
    tester,
  ) async {
    _phone(tester);
    var fail = true;
    await tester.pumpWidget(
      _app(
        const HomeScreen(),
        questions: () async =>
            fail ? throw StateError('offline') : <Map<String, dynamic>>[],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('All caught up'), findsNothing);
    final notice = find.textContaining('open questions could not be loaded');
    expect(notice, findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('home-bell')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('alerts-caught-up')), findsNothing);
    expect(find.byKey(const ValueKey('alerts-unchecked')), findsOneWidget);

    fail = false;
    await tester.tap(
      find.descendant(
        of: find.byKey(const ValueKey('alerts-unchecked')),
        matching: find.text('Try again'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('alerts-caught-up')), findsOneWidget);
    expect(find.byKey(const ValueKey('home-caught-up')), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
