import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/contacts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/recruiter_inbox_screen.dart';
import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

http.Response _reply(String tool, Object result, {bool error = false}) =>
    http.Response(
      jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
      200,
    );

void _size(WidgetTester tester, [Size size = const Size(390, 844)]) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// Every text of the page, joined, so that a wording can be looked for in rich
/// text too.
Finder _says(String text) => find.textContaining(text, findRichText: true);

Map<String, dynamic> _outcome(
  int id,
  String state, {
  String? display,
  String evidence = '',
}) => {
  'job_id': id,
  'title': 'Role $id',
  'company': 'Company $id',
  'state': state,
  if (evidence.isNotEmpty) 'evidence': evidence,
  // As core.application_display names them.
  'display': {'state': display ?? state, 'label': 'x', 'action': 'view'},
};

Future<void> _openRun(WidgetTester tester, Map<String, dynamic> run) async {
  _size(tester, const Size(390, 1600));
  await tester.pumpWidget(
    testApp(
      RunDetailScreen(runId: '${run['run_id']}'),
      runDetail: (_) async => run,
    ),
  );
  await tester.pumpAndSettle();
}

/// The start page inside a router, with what the server allows.
Future<GoRouter> _openStart(
  WidgetTester tester, {
  required Map<String, dynamic> status,
  List<String>? calls,
}) async {
  _size(tester);
  final router = GoRouter(
    initialLocation: '/start',
    routes: [
      GoRoute(
        path: '/start',
        builder: (_, _) => const ToolRunScreen(name: 'autopilot_run'),
      ),
      GoRoute(
        path: '/settings/profile',
        builder: (_, state) => Scaffold(
          body: Text('profile ${state.uri.queryParameters['section']}'),
        ),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(
          testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (request.method == 'GET') {
                return http.Response(
                  jsonEncode({
                    'tools': [
                      {
                        'name': 'autopilot_run',
                        'description': 'Full autopilot',
                        'inputSchema': {
                          'type': 'object',
                          'properties': {
                            for (final name in ['discover', 'apply', 'email'])
                              name: {'type': 'boolean', 'default': true},
                            'platforms': {
                              'type': 'array',
                              'items': {
                                'type': 'string',
                                'enum': ['linkedin', 'naukri', 'indeed'],
                              },
                            },
                            'dry_run': {'type': 'boolean', 'default': true},
                          },
                        },
                        'annotations': {'destructiveHint': true},
                      },
                    ],
                  }),
                  200,
                );
              }
              calls?.add('$tool ${request.body}');
              return _reply(tool, {'ok': true});
            },
          ),
        ),
        statusProvider.overrideWith((ref) async => status),
        accountsProvider.overrideWith(
          (ref) async => {
            'platforms': {'linkedin': true, 'naukri': false, 'indeed': false},
          },
        ),
      ],
      child: MaterialApp.router(
        theme: AppTheme.lightTheme,
        routerConfig: router,
      ),
    ),
  );
  await tester.pumpAndSettle();
  return router;
}

void main() {
  group('WhatsApp', () {
    Future<List<String>> open(
      WidgetTester tester, {
      required bool linked,
      Map<String, dynamic> unlink = const {'ok': true},
    }) async {
      _size(tester);
      final calls = <String>[];
      await tester.pumpWidget(
        testApp(
          const WhatsAppScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              calls.add(tool);
              return _reply(
                tool,
                tool == 'whatsapp_unlink'
                    ? unlink
                    : {
                        'configured': true,
                        'linked': linked,
                        'number': '+91 90000 00000',
                        'daily_cap': 20,
                        'sent_today': 2,
                        'counts': {'sent': 4},
                        'contacts': {'new': 2},
                      },
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      return calls;
    }

    testWidgets('Unlink asks first; keeping it linked sends nothing', (
      tester,
    ) async {
      final calls = await open(tester, linked: true);
      await tester.tap(find.byKey(const ValueKey('wa-unlink')));
      await tester.pumpAndSettle();
      expect(find.text('Are you sure?'), findsOneWidget);
      expect(calls, isNot(contains('whatsapp_unlink')));
      await tester.tap(find.text('Keep it linked'));
      await tester.pumpAndSettle();
      expect(calls, isNot(contains('whatsapp_unlink')));

      await tester.tap(find.byKey(const ValueKey('wa-unlink')));
      await tester.pumpAndSettle();
      // Tapping beside the question is not a yes.
      await tester.tapAt(const Offset(4, 4));
      await tester.pumpAndSettle();
      expect(calls, isNot(contains('whatsapp_unlink')));

      await tester.tap(find.byKey(const ValueKey('wa-unlink')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('wa-unlink-confirm')));
      await tester.pumpAndSettle();
      expect(calls.where((c) => c == 'whatsapp_unlink'), hasLength(1));
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a refused unlink says that the number is still linked', (
      tester,
    ) async {
      await open(
        tester,
        linked: true,
        unlink: {'error': 'Evolution did not answer'},
      );
      await tester.tap(find.byKey(const ValueKey('wa-unlink')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('wa-unlink-confirm')));
      await tester.pump(const Duration(milliseconds: 500));
      expect(_says('WhatsApp was not unlinked'), findsOneWidget);
      expect(_says('Evolution did not answer'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a number that is not linked shows only the steps', (
      tester,
    ) async {
      await open(tester, linked: false);
      expect(find.text('Link with phone number'), findsOneWidget);
      expect(find.text('Link with a QR code'), findsOneWidget);
      expect(find.byType(NrActionBar), findsNothing);
      expect(find.text('Send'), findsNothing);
      expect(find.text('Your message'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('Start applying', () {
    const allowed = {
      'real_actions_allowed': true,
      'autopilot': {'stopped': false},
    };

    testWidgets('opens on Practice and the button says so', (tester) async {
      final calls = <String>[];
      await _openStart(tester, status: allowed, calls: calls);
      expect(find.text('Start practice'), findsOneWidget);
      expect(find.text('Start for real'), findsNothing);
      expect(
        find.text('Finds jobs and drafts emails. Nothing is sent.'),
        findsOneWidget,
      );
      // Only the site with a saved sign-in is chosen at first.
      expect(
        tester
            .widget<SiteChoice>(find.byKey(const ValueKey('start-site:linkedin')))
            .selected,
        isTrue,
      );
      expect(
        tester
            .widget<SiteChoice>(find.byKey(const ValueKey('start-site:naukri')))
            .selected,
        isFalse,
      );
      await tester.tap(find.text('Start practice'));
      await tester.pumpAndSettle();
      expect(calls, hasLength(1));
      expect(calls.single, startsWith('autopilot_run '));
      expect(calls.single, contains('"dry_run":true'));
      expect(calls.single, contains('"platforms":["linkedin"]'));
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('for real asks first and never becomes practice', (
      tester,
    ) async {
      final calls = <String>[];
      await _openStart(tester, status: allowed, calls: calls);
      await tester.tap(find.text('For real'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start for real'));
      await tester.pumpAndSettle();
      expect(find.text('Run for real?'), findsOneWidget);
      expect(calls, isEmpty);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
      expect(find.text('Start for real'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('not allowed in the profile: leads there, stays on Practice', (
      tester,
    ) async {
      final calls = <String>[];
      final router = await _openStart(
        tester,
        status: {
          'real_actions_allowed': false,
          'autopilot': {'stopped': false},
        },
        calls: calls,
      );
      expect(
        find.text('Not allowed yet. Tap to change this in Profile.'),
        findsOneWidget,
      );
      await tester.tap(find.text('For real'));
      await tester.pumpAndSettle();
      expect(find.text('profile sending'), findsOneWidget);
      router.pop();
      await tester.pumpAndSettle();
      expect(find.text('Start practice'), findsOneWidget);
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('automatic mode off: nothing can start, not even practice', (
      tester,
    ) async {
      final calls = <String>[];
      await _openStart(
        tester,
        status: {
          'real_actions_allowed': true,
          'autopilot': {'stopped': true},
        },
        calls: calls,
      );
      expect(
        find.text(
          'Automatic mode is off. Nothing can start, not even practice.',
        ),
        findsOneWidget,
      );
      expect(find.text('Start practice'), findsNothing);
      expect(find.byKey(const ValueKey('start-turn-on')), findsOneWidget);
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('Failed task', () {
    Map<String, dynamic> run({String evidence = 'LinkedIn: Application sent'}) =>
        {
          'run_id': 'failed-1',
          'kind': 'apply-linkedin',
          'state': 'failed',
          'started': '2026-12-20T16:00:00Z',
          'finished': '2026-12-20T16:30:00Z',
          'application_outcomes': [
            _outcome(1, 'applied', evidence: evidence),
            _outcome(2, 'applied', evidence: evidence),
            _outcome(3, 'form_unconfirmed', display: 'check_sent'),
            _outcome(4, 'cancelled', display: 'skipped'),
            _outcome(5, 'cancelled', display: 'skipped'),
          ],
          'log_tail': ['LinkedIn login required: the session expired'],
        };

    testWidgets('says why, one button, and what is safe', (tester) async {
      await _openRun(tester, run());
      expect(
        _says('LinkedIn asked you to sign in again, so this task stopped.'),
        findsOneWidget,
      );
      expect(find.text('Sign in to LinkedIn again'), findsOneWidget);
      expect(find.text('View jobs'), findsNothing);
      expect(find.text('2 applied'), findsOneWidget);
      expect(find.text('The site confirmed them'), findsOneWidget);
      expect(find.text('1 not confirmed'), findsOneWidget);
      expect(
        find.text('Check on LinkedIn before you try it again'),
        findsOneWidget,
      );
      expect(find.text('2 not tried'), findsOneWidget);
      // Not confirmed never wears the tick or the colour of a confirmed one.
      final icon = tester.widget<NrIconTile>(
        find.descendant(
          of: find.ancestor(
            of: find.text('1 not confirmed'),
            matching: find.byType(NrListRow),
          ),
          matching: find.byType(NrIconTile),
        ),
      );
      final colors = NrColors.of(tester.element(find.text('1 not confirmed')));
      expect(icon.icon, isNot('circle-check'));
      expect(icon.foreground, colors.needsYouText);
      expect(icon.foreground, isNot(colors.confirmed));
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('without a proof it does not claim that the site confirmed', (
      tester,
    ) async {
      await _openRun(tester, run(evidence: ''));
      expect(find.text('2 applied'), findsOneWidget);
      expect(find.text('The site confirmed them'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('an unknown reason is said plainly', (tester) async {
      await _openRun(tester, {
        'run_id': 'failed-2',
        'kind': 'search-global',
        'state': 'failed',
        'started': '2026-12-20T16:00:00Z',
        'log_tail': ['exit code 1'],
      });
      expect(
        _says('We do not know why. Nothing was confirmed.'),
        findsOneWidget,
      );
      expect(find.text('Before it stopped'), findsNothing);
      expect(find.text('Try again'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  });

  testWidgets('Stop asks first, and says Stopping only after the yes', (
    tester,
  ) async {
    _size(tester);
    final calls = <String>[];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(
              handler: (request) async {
                calls.add(request.url.path.split('/').last);
                return _reply('cancel_run', {'cancelled': true});
              },
            ),
          ),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith(
            (ref) async => [
              {
                'run_id': 'live-1',
                'kind': 'apply-linkedin',
                'state': 'running',
                'running': true,
              },
            ],
          ),
        ],
        child: MaterialApp(theme: AppTheme.lightTheme, home: const RunsScreen()),
      ),
    );
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byKey(const ValueKey('runs-stop:live-1')));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Stop applying now?'), findsOneWidget);
    expect(_says('may still go out'), findsOneWidget);
    expect(find.text('Stopping…'), findsNothing);
    await tester.tap(find.text('Keep going'));
    await tester.pump(const Duration(milliseconds: 400));
    expect(calls, isEmpty);
    await tester.tap(find.byKey(const ValueKey('runs-stop:live-1')));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.widgetWithText(FilledButton, 'Stop'));
    await tester.pump(const Duration(milliseconds: 400));
    expect(calls, contains('cancel_run'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a failed check for waiting job sites is said, not hidden', (
    tester,
  ) async {
    _size(tester, const Size(390, 1600));
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runDetailProvider.overrideWith(
            (ref, id) async => {
              'run_id': id,
              'kind': 'apply-linkedin',
              'state': 'running',
              'running': true,
            },
          ),
          attentionProvider.overrideWith(
            (ref) async => throw ApiException('no answer'),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const RunDetailScreen(runId: 'live-1'),
        ),
      ),
    );
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    expect(
      find.text('Could not check whether a job site is waiting for you.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Search says when the saved roles and places did not load', (
    tester,
  ) async {
    _size(tester);
    var fail = true;
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async => fail
              ? http.Response('{"detail":"down"}', 500)
              : http.Response(
                  '{"profile":{"search":{"keywords":["Welder"],"locations":["Leeds"]}}}',
                  200,
                ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('Could not load your saved roles and places.'),
      findsOneWidget,
    );
    fail = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(
      find.text('Could not load your saved roles and places.'),
      findsNothing,
    );
    expect(find.text('Leeds'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a new alarm marks all seven days and needs at least one', (
    tester,
  ) async {
    _size(tester);
    final sent = <String>[];
    await tester.pumpWidget(
      testApp(
        const ScheduleScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'alarm_set') sent.add(request.body);
            return _reply(tool, {
              'alarms': [],
              'tasks': {'find_emails': 'Find HR emails'},
              'server_time': '2026-12-15T18:30',
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('New alarm'));
    await tester.pumpAndSettle();
    expect(find.text('Every day'), findsOneWidget);
    for (final day in ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']) {
      await tester.tap(find.byKey(ValueKey('alarm-day:$day')));
      await tester.pumpAndSettle();
    }
    expect(find.text('Every day'), findsNothing);
    await tester.tap(find.text('Save alarm'));
    await tester.pumpAndSettle();
    expect(find.text('Pick at least one day.'), findsOneWidget);
    expect(sent, isEmpty);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Inbox: Reply needed only where an answer is waited for', (
    tester,
  ) async {
    _size(tester);
    await tester.pumpWidget(
      testApp(
        const RecruiterInboxScreen(),
        client: testClient(
          handler: (request) async => http.Response(
            jsonEncode({
              'replies': [
                {
                  'id': 1,
                  'subject': 'Slots for a call',
                  'status': 'pending_review',
                  'classification': 'interview',
                },
                {
                  'id': 2,
                  'subject': 'Thank you for your interest',
                  'status': 'pending_review',
                  'classification': 'rejection',
                },
              ],
            }),
            200,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    Finder inRow(String subject, String words) => find.descendant(
      of: find.ancestor(
        of: find.text(subject),
        matching: find.byType(NrListRow),
      ),
      matching: find.text(words),
    );
    expect(inRow('Slots for a call', 'Reply needed'), findsOneWidget);
    expect(
      inRow('Thank you for your interest', 'Reply needed'),
      findsNothing,
    );
    await tester.pumpWidget(const SizedBox());
  });

  group('Server status', () {
    Future<void> open(WidgetTester tester, Map<String, dynamic> status) async {
      _size(tester, const Size(390, 1600));
      await tester.pumpWidget(
        testApp(
          const StatusScreen(),
          client: testClient(
            handler: (request) async =>
                _reply(request.url.path.split('/').last, status),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('problems come first; saved is not called working', (
      tester,
    ) async {
      await open(tester, {
        'resume': {'exists': false},
        'credentials': {'gmail_app_password': true, 'gmail_user': 'a@b.test'},
        'login_sessions_saved': {'linkedin': true},
        'llm': {'ready': true, 'provider': 'synthetic'},
        'today': {'applications': 0, 'emails_sent': 0},
        'autopilot': {'stopped': false, 'cooldowns': {}},
      });
      expect(find.text('Needs fixing'), findsOneWidget);
      expect(find.text('Everything needed is working'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('unchecked sign-ins never add up to "everything works"', (
      tester,
    ) async {
      await open(tester, {
        'resume': {'exists': true},
        'credentials': {'gmail_app_password': true, 'gmail_user': 'a@b.test'},
        'login_sessions_saved': {
          'linkedin': true,
          'naukri': true,
          'indeed': true,
        },
        'llm': {'ready': true, 'provider': 'synthetic'},
        'scheduler': {'thread_running': true},
        'today': {'applications': 0, 'emails_sent': 0},
        'autopilot': {'stopped': false, 'cooldowns': {}},
      });
      expect(find.text('Everything needed is working'), findsNothing);
      expect(find.text('Saved, not checked yet'), findsWidgets);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('small phone', () {
    for (final scale in [1.3, 2.0]) {
      final screens = <String, Widget Function()>{
        'search': GlobalSearchScreen.new,
        'activity': RunsScreen.new,
        'start times': ScheduleScreen.new,
        'reports': ReportScreen.new,
        'inbox': RecruiterInboxScreen.new,
        'WhatsApp': WhatsAppScreen.new,
        'contacts': ContactsScreen.new,
      };
      for (final MapEntry(key: name, value: build) in screens.entries) {
        testWidgets('$name fits 320 at ${scale}x', (tester) async {
          _size(tester, const Size(320, 640));
          await tester.pumpWidget(
            testApp(
              build(),
              textScale: scale,
              client: testClient(
                handler: (request) async {
                  final tool = request.url.path.split('/').last;
                  return switch (tool) {
                    'replies' => http.Response(
                      jsonEncode({
                        'replies': [
                          {
                            'id': 1,
                            'subject': 'Interview slots for Platform Engineer',
                            'from_email': 'a.long.address@example.invalid',
                            'status': 'pending_review',
                            'classification': 'interview',
                          },
                        ],
                      }),
                      200,
                    ),
                    'profile' => http.Response(
                      '{"profile":{"search":{"keywords":["Warehouse Operations Manager"],"locations":["Remote"]}}}',
                      200,
                    ),
                    _ => _reply(tool, {
                      'configured': true,
                      'linked': true,
                      'daily_cap': 20,
                      'counts': {'sent': 24, 'failed': 1},
                      'contacts': {'new': 18},
                      'totals': {'applied': 1204, 'sent_emails': 3310},
                      'alarms': [
                        {
                          'id': 'al-1',
                          'label': 'Weekday morning applications',
                          'time': '09:00',
                          'days': ['mon', 'wed', 'fri'],
                          'tasks': ['find_emails'],
                          'enabled': true,
                          'dry_run': false,
                          'next': '2026-12-19T09:00',
                        },
                      ],
                      'tasks': {'find_emails': 'Find HR emails'},
                      'server_time': '2026-12-18T10:00',
                    }),
                  };
                },
              ),
            ),
          );
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          final list = find.byType(Scrollable).first;
          for (var i = 0; i < 6; i++) {
            await tester.drag(list, const Offset(0, -300), warnIfMissed: false);
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull, reason: 'scroll $i');
          }
          await tester.pumpWidget(const SizedBox());
        });
      }
    }
  });
}
