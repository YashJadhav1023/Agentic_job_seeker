import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart'
    show reviewProvider;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'ui_regression_test.dart' show testApp, testClient;
import 'field_finder.dart';

class _Store implements SettingsStore {
  @override
  Future<ServerSettings> load() async => const ServerSettings(
    baseUrl: 'https://hub.example',
    token: 'fixture-only',
  );
  @override
  Future<void> save(ServerSettings s) async {}
}

void _phone(WidgetTester tester, {double height = 900}) {
  tester.view.physicalSize = Size(320, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  group('PendingQuestionsScreen source link and remove', () {
    Future<List<http.Request>> pump(
      WidgetTester tester,
      List<Map<String, dynamic>> questions,
    ) async {
      final calls = <http.Request>[];
      var rows = [...questions];
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'x' * 40,
        httpClient: MockClient((req) async {
          calls.add(req);
          if (req.method == 'DELETE') {
            rows = [];
            return http.Response('{"deleted":true}', 200);
          }
          if (req.url.path == '/api/v1/form-questions') {
            return http.Response(jsonEncode({'questions': rows}), 200);
          }
          return http.Response('{}', 200);
        }),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            attentionProvider.overrideWith((ref) async => const []),
            statusProvider.overrideWith((ref) async => const {}),
            reviewProvider.overrideWith(
              (ref) async => const {'items': [], 'counts': {}},
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const PendingQuestionsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      return calls;
    }

    Map<String, dynamic> q({Object? url, Object? title}) => {
      'id': 5,
      'question': 'Do you need a work permit in this country?',
      'company': 'Acme Corporation International',
      'scope': 'acme',
      'source_job_url': url,
      'source_job_title': title,
    };

    testWidgets(
      'valid source shows title and Open posting; Remove confirms and deletes at 320px',
      (tester) async {
        _phone(tester);
        final calls = await pump(tester, [
          q(
            url: 'https://jobs.example.com/p/1',
            title: 'Senior Platform Engineer, Infrastructure',
          ),
        ]);
        expect(
          find.text('Senior Platform Engineer, Infrastructure'),
          findsOneWidget,
        );
        // Open posting and Remove stand in the card's own menu.
        final more = find.byKey(const ValueKey('pending-more-5'));
        await tester.ensureVisible(more);
        await tester.tap(more);
        await tester.pumpAndSettle();
        expect(find.text('Open posting'), findsOneWidget);
        final remove = find.text('Remove question');
        expect(remove, findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.tap(remove);
        await tester.pumpAndSettle();
        expect(find.text('Remove question?'), findsOneWidget);
        // Cancel first: nothing is deleted.
        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();
        expect(calls.where((c) => c.method == 'DELETE'), isEmpty);

        await tester.tap(more);
        await tester.pumpAndSettle();
        await tester.tap(remove);
        await tester.pumpAndSettle();
        await tester.tap(find.widgetWithText(FilledButton, 'Remove'));
        await tester.pumpAndSettle();
        final deletes = calls.where((c) => c.method == 'DELETE').toList();
        expect(deletes.single.url.path, '/api/v1/form-questions/5');
        expect(find.text('All caught up'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    for (final bad in [
      'javascript:alert(1)',
      'https://',
      'https://a b.com/x',
      'ftp://x.com/y',
      '',
    ]) {
      testWidgets('invalid source "$bad" hides Open posting and title', (
        tester,
      ) async {
        _phone(tester);
        await pump(tester, [q(url: bad, title: 'Hidden Title')]);
        await tester.tap(find.byKey(const ValueKey('pending-more-5')));
        await tester.pumpAndSettle();
        expect(find.text('Remove question'), findsOneWidget);
        expect(find.text('Open posting'), findsNothing);
        expect(find.text('Hidden Title'), findsNothing);
      });
    }

    testWidgets('missing source invents no link', (tester) async {
      _phone(tester);
      await pump(tester, [q()]);
      expect(find.text('Open posting'), findsNothing);
    });
  });

  testWidgets('Memory Vault edit asks for country and sends it', (
    tester,
  ) async {
    _phone(tester, height: 1600);
    final answers = <Map<String, dynamic>>[];
    final client = testClient(
      handler: (req) async {
        if (req.url.path == '/api/v1/form-questions/answer') {
          answers.add(jsonDecode(req.body) as Map<String, dynamic>);
          return http.Response('{"saved":true}', 200);
        }
        if (req.url.path.contains('form-questions')) {
          return http.Response(
            jsonEncode({
              'questions': [
                {
                  'id': 9,
                  'question': 'Need sponsorship?',
                  'answer': 'No',
                  'company': 'Acme',
                  'scope': 'acme',
                  'requires_country': true,
                },
                {
                  'id': 10,
                  'question': 'Notice period?',
                  'answer': '30 days',
                  'company': 'Acme',
                  'scope': 'acme',
                },
              ],
            }),
            200,
          );
        }
        return http.Response(
          jsonEncode({
            'yaml': 'applicant:\n  name: T\n',
            'parsed': {
              'applicant': {'name': 'T'},
            },
          }),
          200,
        );
      },
    );
    await tester.pumpWidget(
      testApp(const ProfileEditorScreen(), client: client),
    );
    await tester.pumpAndSettle();

    final section = find.text('Saved form answers');
    await tester.ensureVisible(section);
    await tester.tap(section);
    await tester.pumpAndSettle();
    for (final group in ['Acme']) {
      await tester.ensureVisible(find.text(group));
      await tester.pumpAndSettle();
      await tester.tap(find.text(group));
      await tester.pumpAndSettle();
    }

    Future<void> edit(int id) async {
      final btn = find.descendant(
        of: find.byKey(ValueKey('saved-question-$id')),
        matching: find.byTooltip('Edit'),
      );
      await tester.ensureVisible(btn);
      await tester.pumpAndSettle();
      await tester.tap(btn);
      await tester.pumpAndSettle();
    }

    await edit(10);
    expect(find.text('Country of employment'), findsNothing);
    await tester.tap(find.text('Save answer'));
    await tester.pumpAndSettle();
    expect(answers.last.containsKey('country'), isFalse);

    await edit(9);
    expect(find.text('Country of employment'), findsOneWidget);
    await tester.tap(find.text('Save answer'));
    await tester.pumpAndSettle();
    expect(find.text('Enter a country'), findsOneWidget);
    await tester.enterText(fieldLabelled('Country of employment'), 'India');
    await tester.tap(find.text('Save answer'));
    await tester.pumpAndSettle();
    expect(answers.last['id'], 9);
    expect(answers.last['country'], 'India');
  });

  testWidgets(
    'malformed fresh URL in _watchQueue leaves the active run unchanged',
    (tester) async {
      final calls = <String>[];
      var sessions = 0;
      final client = MockClient((r) async {
        calls.add('${r.method} ${r.url.path} ${r.body}');
        if (r.url.path == '/api/v1/accounts') {
          return http.Response('{"platforms":{"linkedin":false}}', 200);
        }
        if (r.url.path == '/api/v1/browser/session') {
          sessions++;
          return http.Response(
            jsonEncode(
              sessions == 1
                  ? {
                      'run_id': 'q1',
                      'queued': true,
                      'url': 'https://hub.example/start',
                    }
                  : {'run_id': 'fresh', 'queued': false, 'url': 'http://[bad'},
            ),
            200,
          );
        }
        if (r.url.path == '/api/v1/runs/q1') {
          return http.Response('{"running":true}', 200);
        }
        return http.Response('{}', 200);
      });
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_Store()),
            httpClientProvider.overrideWithValue(client),
          ],
          child: MaterialApp(
            home: LinkAccountScreen(launchBrowser: (u) async => false),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(NrButton, 'Link').first);
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(sessions, 2);
      await tester.tap(find.text('Cancel wait'));
      await tester.pumpAndSettle();
      final cancel = calls.firstWhere((c) => c.contains('cancel_run'));
      expect(cancel, contains('q1'));
      expect(cancel, isNot(contains('fresh')));
    },
  );

  testWidgets('Settings shows Unknown when real_actions_allowed is missing', (
    tester,
  ) async {
    _phone(tester, height: 3000);
    final client = testClient(
      handler: (request) async {
        if (request.url.path == '/api/v1/tools/hub_status') {
          return http.Response(
            jsonEncode({
              'tool': 'hub_status',
              'is_error': false,
              'result': {
                'dry_run_default': false,
                'credentials': {},
                'login_sessions_saved': {},
                'resume': {'exists': false},
                'runs': {'running': [], 'queued': []},
                'today': {
                  'applications': 0,
                  'emails_sent': 0,
                  'caps': {'applications': 10, 'emails': 20},
                },
              },
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: MaterialApp(
          theme: AppTheme.darkTheme,
          home: const SettingsScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    final texts = find.textContaining('Scheduled runs:');
    await tester.dragUntilVisible(
      texts,
      find.byType(ListView).first,
      const Offset(0, -300),
    );
    final shown = tester.widget<Text>(texts.first).data!;
    expect(shown, contains('Scheduled runs: mode not known'));
    expect(shown, isNot(contains('blocked')));
  });

  group('AutomationProgress AI activity copy', () {
    Widget card(Map<String, dynamic> d) => MaterialApp(
      home: Scaffold(body: SingleChildScrollView(child: AutomationProgress(d))),
    );

    testWidgets(
      'omits the unrecorded sentence when every job has an AI answer',
      (tester) async {
        await tester.pumpWidget(
          card({'jobs': 4, 'hands_free': 4, 'model_answered': 4}),
        );
        await tester.tap(find.text('What happened to the rest'));
        await tester.pumpAndSettle();
        expect(
          find.textContaining('AI answers recorded for 4 of 4'),
          findsOneWidget,
        );
        expect(find.textContaining('not recorded'), findsNothing);
      },
    );

    testWidgets('keeps the sentence when some jobs have no recorded answer', (
      tester,
    ) async {
      await tester.pumpWidget(
        card({'jobs': 4, 'hands_free': 4, 'model_answered': 1}),
      );
      await tester.tap(find.text('What happened to the rest'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Other AI activity was not recorded.'),
        findsOneWidget,
      );
    });
  });

  testWidgets('Needs Review pill count ignores the search filter', (
    tester,
  ) async {
    _phone(tester);
    final items = [
      for (var i = 1; i <= 3; i++)
        {'id': 'r$i', 'title': 'Role $i', 'company': 'Co $i', 'need': 'answer'},
    ];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(handler: (_) async => http.Response('{}', 200)),
          ),
          reviewProvider.overrideWith(
            (ref) async => {
              'items': items,
              'counts': {'answer': 3},
            },
          ),
          jobsProvider.overrideWith(
            (ref, f) async => {'jobs': const [], 'total': 0},
          ),
          statusProvider.overrideWith((ref) async => const {}),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const JobsScreen(initialStage: 'review'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Need you, 3'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('jobs-search')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'zzz-no-match');
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Need you, 3'), findsOneWidget);
  });
}
