import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart'
    show reviewProvider;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// Mutable fake server behind the mock HTTP client.
class _Server {
  _Server({List<Map<String, dynamic>>? pending}) : pending = pending ?? [];
  final List<Map<String, dynamic>> pending;
  final List<Map<String, dynamic>> answers = [];
  int todayStatus = 200;
  Map<String, dynamic> today = {
    'applications': [
      {
        'title': 'Staff SRE',
        'company': 'Acme',
        'platform': 'linkedin',
        'at': '2026-05-01T09:30:00+00:00',
        'url': 'https://jobs.example.com/1',
      },
    ],
    'emails_sent': [
      {
        'subject': 'Hello from Asha',
        'to_email': 'hr@acme.test',
        'domain': 'acme.test',
        'sent_at': '2026-05-01T10:15:00+00:00',
      },
    ],
  };

  ApiClient client() => ApiClient(
    baseUrl: 'https://jobs.example.com',
    token: 'x' * 40,
    httpClient: MockClient((req) async {
      final path = req.url.path;
      if (path == '/api/v1/form-questions/answer') {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        answers.add(body);
        pending.removeWhere((q) => q['id'] == body['id']);
        return http.Response(jsonEncode({'saved': true}), 200);
      }
      if (path == '/api/v1/form-questions') {
        return http.Response(jsonEncode({'questions': pending}), 200);
      }
      if (path == '/api/v1/today') {
        return todayStatus == 200
            ? http.Response(jsonEncode(today), 200)
            : http.Response(jsonEncode({'detail': 'Not Found'}), todayStatus);
      }
      return http.Response('{}', 200);
    }),
  );
}

List<Map<String, dynamic>> _questions(int n) => [
  for (var i = 1; i <= n; i++)
    {
      'id': i,
      'question': 'Question number $i?',
      'scope': 'acme',
      'company': 'Acme',
      'seen': 1,
    },
];

Map<String, dynamic> _status({Map<String, dynamic> cooldowns = const {}}) => {
  'candidate': 'Asha Rao',
  'resume': {'exists': true},
  'dry_run_default': true,
  'real_actions_allowed': true,
  'today': {
    'applications': 7,
    'emails_sent': 3,
    'caps': {'applications': 40, 'emails': 12},
  },
  'autopilot': {'stopped': false, 'cooldowns': cooldowns},
  'login_sessions_saved': {'linkedin': true, 'naukri': true, 'indeed': true},
};

void _size(WidgetTester tester, {double width = 320, double height = 900}) {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Widget _app(
  _Server server, {
  String initial = '/',
  Map<String, dynamic>? status,
  Map<String, int> reviewCounts = const {},
  List<Map<String, dynamic>> attention = const [],
  int ready = 0,
  int retryable = 0,
  ThemeData? theme,
}) {
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(path: '/', builder: (_, _) => const HomeScreen()),
      GoRoute(
        path: '/questions',
        builder: (_, _) => const PendingQuestionsScreen(),
      ),
      GoRoute(
        path: '/jobs',
        builder: (_, s) => Scaffold(body: Text('jobs-page ${s.uri}')),
      ),
      GoRoute(
        path: '/attention/:id/view',
        builder: (_, s) =>
            Scaffold(body: Text('attention-page ${s.pathParameters['id']}')),
      ),
    ],
  );
  return ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(server.client()),
      statusProvider.overrideWith((ref) async => status ?? _status()),
      attentionProvider.overrideWith((ref) async => attention),
      queueProvider.overrideWith(
        (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
      ),
      runsProvider.overrideWith((ref) async => []),
      reviewProvider.overrideWith(
        (ref) async => {
          'counts': reviewCounts,
          'items': [
            for (final entry in reviewCounts.entries)
              for (var i = 0; i < entry.value.toInt(); i++)
                {'job_id': 100 + i, 'need': entry.key},
          ],
        },
      ),
      jobsProvider.overrideWith((ref, filter) async {
        final total = switch (filter.status) {
          'scored' => ready,
          'retryable' => retryable,
          _ => 0,
        };
        return {'jobs': const [], 'total': total};
      }),
    ],
    child: MaterialApp.router(
      theme: theme ?? AppTheme.lightTheme,
      darkTheme: AppTheme.darkTheme,
      routerConfig: router,
    ),
  );
}

Future<void> _tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(ValueKey(key));
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  group('PendingQuestionsScreen', () {
    testWidgets(
      'lists the exact pending questions, saves an answer, then shows all caught up at 320px',
      (tester) async {
        _size(tester);
        final server = _Server(
          pending: [
            {
              'id': 1,
              'question': 'Notice period?',
              'scope': 'acme',
              'company': 'Acme Corp',
              'options': ['Immediate', '15 days', '30 days'],
              'seen': 3,
            },
            {
              'id': 2,
              'question': r'$36,000 to $45,000 per year',
              'context': 'Expected salary range',
              'scope': '',
              'seen': 1,
            },
          ],
        );
        await tester.pumpWidget(_app(server, initial: '/questions'));
        await tester.pumpAndSettle();

        expect(find.text('2 questions to answer'), findsOneWidget);
        expect(
          find.text('Acme Corp, asked on 3 applications'),
          findsOneWidget,
        );
        expect(find.text('All companies'), findsOneWidget);
        expect(find.text('Expected salary range'), findsOneWidget);
        final choices = find.byType(NrChoiceGrid<String>);
        expect(
          tester.widget<NrChoiceGrid<String>>(choices).choices,
          hasLength(3),
        );
        expect(tester.takeException(), isNull);

        // Nothing can be saved until something is chosen or typed.
        expect(find.byKey(const ValueKey('pending-save-1')), findsNothing);
        await tester.tap(find.byKey(const ValueKey('pending-option-1-30 days')));
        await tester.pumpAndSettle();
        expect(
          tester.widget<NrChoiceGrid<String>>(choices).selected,
          {'30 days'},
        );
        await tester.tap(find.byKey(const ValueKey('pending-save-1')));
        await tester.pumpAndSettle();

        expect(server.answers, [
          {'id': 1, 'answer': '30 days'},
        ]);
        expect(
          find.text('Answer saved — reused only for matching forms.'),
          findsOneWidget,
        );
        expect(find.text('1 question to answer'), findsOneWidget);

        await tester.enterText(
          find.byKey(const ValueKey('pending-answer-2')),
          r'$40,000',
        );
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('pending-save-2')));
        await tester.pumpAndSettle();
        expect(server.answers.last, {'id': 2, 'answer': r'$40,000'});
        expect(find.text('All caught up'), findsOneWidget);
        expect(find.text('Back to Jobs'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets('offers to try again when the list cannot load', (
      tester,
    ) async {
      _size(tester);
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'x' * 40,
        httpClient: MockClient(
          (_) async => http.Response('{"detail":"boom"}', 500),
        ),
      );
      await tester.pumpWidget(
        ProviderScope(
          retry: (_, _) => null,
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.darkTheme,
            home: const PendingQuestionsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Try again'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('Home drill-downs', () {
    testWidgets('a country-dependent answer requires a country before saving', (
      tester,
    ) async {
      _size(tester);
      final server = _Server(
        pending: [
          {
            'id': 7,
            'question': 'Do you require sponsorship?',
            'company': 'Example',
            'scope': 'example',
            'requires_country': true,
            'options': ['Yes', 'No'],
          },
        ],
      );
      await tester.pumpWidget(_app(server, initial: '/questions'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('pending-option-7-No')));
      await tester.pumpAndSettle();
      final button = find.byKey(const ValueKey('pending-save-7'));
      expect(tester.widget<NrButton>(button).onPressed, isNull);
      await tester.enterText(
        find.byKey(const ValueKey('pending-country-7')),
        'India',
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(server.answers.single, {
        'id': 7,
        'answer': 'No',
        'country': 'India',
      });
    });

    testWidgets(
      'header keeps Find jobs while pending card shows review count',
      (tester) async {
        _size(tester);
        await tester.pumpWidget(
          _app(_Server(pending: _questions(11)), reviewCounts: {'answer': 4}),
        );
        await tester.pumpAndSettle();
        expect(find.text('Find jobs'), findsOneWidget);
        expect(find.text('4 jobs need you'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets('pending card and its Open button open Needs review', (
      tester,
    ) async {
      _size(tester);
      await tester.pumpWidget(
        _app(_Server(pending: _questions(11)), reviewCounts: {'answer': 4}),
      );
      await tester.pumpAndSettle();
      await _tapKey(tester, 'home-review');
      expect(find.text('jobs-page /jobs?stage=review'), findsOneWidget);
    });

    testWidgets('with no questions, pending card opens Needs review', (
      tester,
    ) async {
      _size(tester);
      await tester.pumpWidget(_app(_Server(), reviewCounts: {'answer': 4}));
      await tester.pumpAndSettle();
      expect(find.text('Find jobs'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('home-review')),
        160,
        scrollable: find.byType(Scrollable).first,
      );
      await _tapKey(tester, 'home-review');
      expect(find.text('jobs-page /jobs?stage=review'), findsOneWidget);
    });

    testWidgets('Home no longer shows a separate backlog card', (tester) async {
      _size(tester);
      await tester.pumpWidget(_app(_Server(), ready: 231, retryable: 28));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('home-backlog-card')), findsNothing);
    });

    testWidgets(
      'JobsScreen maps ready to To apply and failed to Needs review',
      (tester) async {
        _size(tester);
        Future<void> pump(String stage) async {
          await tester.pumpWidget(const SizedBox());
          await tester.pumpWidget(
            ProviderScope(
              overrides: [
                clientProvider.overrideWithValue(_Server().client()),
                reviewProvider.overrideWith(
                  (ref) async => {'items': const [], 'counts': const {}},
                ),
                jobsProvider.overrideWith(
                  (ref, filter) async => {'jobs': const [], 'total': 5},
                ),
              ],
              child: MaterialApp(
                theme: AppTheme.lightTheme,
                home: JobsScreen(initialStage: stage),
              ),
            ),
          );
          await tester.pumpAndSettle();
        }

        await pump('ready');
        expect(find.bySemanticsLabel('To apply, 5'), findsOneWidget);
        await pump('failed');
        expect(find.bySemanticsLabel('Need you, 0'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Home bell', () {
    testWidgets(
      'lists cooldowns, attention, questions and review, and navigates',
      (tester) async {
        _size(tester);
        await tester.pumpWidget(
          _app(
            _Server(pending: _questions(11)),
            status: _status(cooldowns: {'linkedin': 'cooldown until 18:00'}),
            reviewCounts: {'answer': 4},
            attention: [
              {
                'id': 5,
                'site': 'Naukri',
                'job': 'SRE at Acme',
                'kind': 'login',
              },
            ],
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('home-bell')));
        await tester.pumpAndSettle();

        expect(find.text('Needs your attention'), findsOneWidget);
        expect(
          find.byKey(const ValueKey('alert-cooldown-linkedin')),
          findsOneWidget,
        );
        expect(find.text('Paused for LinkedIn'), findsOneWidget);
        expect(find.text('cooldown until 18:00'), findsAtLeastNWidgets(1));
        expect(find.byKey(const ValueKey('alert-attention-5')), findsOneWidget);
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('alert-questions')),
            matching: find.text('Answer 11 questions'),
          ),
          findsOneWidget,
        );
        expect(find.text('Review 4 applications'), findsOneWidget);
        expect(find.byKey(const ValueKey('alerts-caught-up')), findsNothing);
        expect(tester.takeException(), isNull);

        await tester.tap(find.byKey(const ValueKey('alert-questions')));
        await tester.pumpAndSettle();
        expect(find.text('11 questions to answer'), findsOneWidget);

        await tester.pageBack();
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('home-bell')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('alert-review')));
        await tester.pumpAndSettle();
        expect(find.text('jobs-page /jobs?stage=review'), findsOneWidget);

        await tester.pumpWidget(const SizedBox());
        await tester.pumpWidget(
          _app(
            _Server(),
            attention: [
              {
                'id': 5,
                'site': 'Naukri',
                'job': 'SRE at Acme',
                'kind': 'login',
              },
            ],
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('home-bell')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('alert-attention-5')));
        await tester.pumpAndSettle();
        expect(find.text('attention-page 5'), findsOneWidget);
      },
    );

    testWidgets('says all caught up when nothing needs the user (dark theme)', (
      tester,
    ) async {
      _size(tester);
      await tester.pumpWidget(_app(_Server(), theme: AppTheme.darkTheme));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('home-bell')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('alerts-caught-up')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('Today activity sheet', () {
    testWidgets(
      'Applied today opens Applications, Emails sent opens the emails view',
      (tester) async {
        _size(tester);
        final server = _Server();
        await tester.pumpWidget(_app(server));
        await tester.pumpAndSettle();

        await _tapKey(tester, 'cap:applications');
        expect(find.text('Staff SRE'), findsOneWidget);
        expect(find.text('Acme, LinkedIn'), findsOneWidget);
        expect(find.text('Hello from Asha'), findsNothing);
        expect(tester.takeException(), isNull);

        await tester.tapAt(const Offset(10, 10));
        await tester.pumpAndSettle();
        await _tapKey(tester, 'cap:emails');
        expect(find.text('Hello from Asha'), findsOneWidget);
        expect(find.text('hr@acme.test'), findsOneWidget);
        expect(find.text('Staff SRE'), findsNothing);
        expect(tester.takeException(), isNull);

        await tester.tap(find.text('Applied'));
        await tester.pumpAndSettle();
        expect(find.text('Staff SRE'), findsOneWidget);
      },
    );

    testWidgets('an older server without /api/v1/today gets a clear message', (
      tester,
    ) async {
      _size(tester);
      final server = _Server()..todayStatus = 404;
      await tester.pumpWidget(_app(server));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'cap:applications');
      // The app asks again by itself for a while. The still skeleton no longer
      // keeps the test clock running, so the time passes here.
      for (var i = 0; i < 60; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
      expect(
        find.text("Update your server to see today's breakdown."),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });

    testWidgets('shows empty states', (tester) async {
      _size(tester);
      final server = _Server()..today = {'applications': [], 'emails_sent': []};
      await tester.pumpWidget(_app(server, theme: AppTheme.darkTheme));
      await tester.pumpAndSettle();
      await _tapKey(tester, 'cap:emails');
      expect(find.text('No emails sent yet today'), findsOneWidget);
      await tester.tap(find.text('Applied'));
      await tester.pumpAndSettle();
      expect(find.text('No applications yet today'), findsOneWidget);
    });
  });

  group('RunDetailScreen posts run', () {
    testWidgets('shows the run breakdown and matched post findings at 320px', (
      tester,
    ) async {
      _size(tester, height: 2400);
      final run = {
        'run_id': 'posts-1',
        'kind': 'posts',
        'state': 'ok',
        'dry_run': true,
        'outcome_summary': {
          'details': {
            'phase_notes': ['Scanned 3 posts, 2 matched your profile.'],
            'post_findings': [
              {
                'role': 'Site Reliability Engineer',
                'company': 'Acme',
                'author': 'Jane',
                'location': 'Pune',
                'emails': ['jobs@acme.test'],
                'links': ['https://acme.test/careers/sre'],
                'apply_channel': 'both',
                'apply_status': 'dry_run',
              },
              {
                'role': 'DevOps Lead',
                'company': '',
                'author': 'Ravi',
                'location': '',
                'emails': ['ravi@corp.test'],
                'links': <String>[],
                'apply_channel': 'email',
                'apply_status': 'email_queued',
              },
              {
                'role': 'Platform Engineer',
                'company': 'Beta',
                'emails': <String>[],
                'links': ['https://beta.test/job'],
                'apply_channel': 'link',
                'apply_status': 'no_link',
                'apply_reason': 'No verified role on the directory page.',
                'application_run_id': 'applications-selected-child-2',
              },
            ],
          },
        },
        'log_tail': <String>[],
      };
      final router = GoRouter(
        routes: [
          GoRoute(
            path: '/',
            builder: (_, _) => const RunDetailScreen(runId: 'posts-1'),
          ),
        ],
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(_Server().client()),
            runDetailProvider.overrideWith((ref, id) async => run),
            attentionProvider.overrideWith((ref) async => []),
          ],
          child: MaterialApp.router(
            theme: AppTheme.lightTheme,
            routerConfig: router,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('What happened'), findsOneWidget);
      expect(
        find.text('Scanned 3 posts, 2 matched your profile.'),
        findsOneWidget,
      );
      expect(find.text('Matched posts (3)'), findsOneWidget);
      expect(find.text('Site Reliability Engineer'), findsOneWidget);
      expect(find.text('Acme, Pune'), findsOneWidget);
      expect(find.text('Ravi'), findsOneWidget);
      expect(find.text('Email or link'), findsOneWidget);
      expect(find.text('Apply by email'), findsOneWidget);
      expect(find.text('Career link'), findsOneWidget);
      expect(find.text('Practice, not sent'), findsOneWidget);
      expect(find.text('Waiting'), findsOneWidget);
      expect(find.text('No link'), findsOneWidget);
      expect(
        find.text('No verified role on the directory page.'),
        findsOneWidget,
      );
      expect(find.text('View application progress'), findsOneWidget);
      expect(find.text('jobs@acme.test'), findsOneWidget);
      expect(find.text('https://acme.test/careers/sre'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
