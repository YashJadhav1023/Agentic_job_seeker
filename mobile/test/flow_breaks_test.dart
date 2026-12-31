// Ways the phone and the server used to lose sight of each other: a lost reply,
// a failed refresh, an old copy, a refused access code. Synthetic data only.
import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'application_flow_test.dart' show confirmPreview;
import 'profile_details_helper.dart';
import 'r7_alarm_test.dart' show catalogue, openEditor, reply, savedAlarm;
import 'ui_regression_test.dart' show testApp, testClient;

typedef _Handler = Future<http.Response> Function(http.Request);

class _Store implements SettingsStore {
  @override
  Future<ServerSettings> load() async =>
      ServerSettings(baseUrl: 'https://jobs.example.com', token: 'x' * 40);
  @override
  Future<void> save(ServerSettings v) async {}
}

class _Fcm extends NoopFcmClient {
  final opened = StreamController<Map<String, dynamic>>.broadcast();
  @override
  Future<String?> getToken() async => 'device';
  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData => opened.stream;
}

http.Response _json(Object v, [int code = 200]) => http.Response(
  jsonEncode(v),
  code,
  headers: {'content-type': 'application/json'},
);

ApiClient _api(_Handler h) => ApiClient(
  baseUrl: 'https://jobs.example.com',
  token: 'x' * 40,
  httpClient: MockClient(h),
);

Never _lost() => throw http.ClientException(
  'Connection closed before full header was received',
);

const _live = {
  'id': 9,
  'kind': 'question',
  'site': 'Beta',
  'job': 'Engineer @ Beta',
  'needs_value': true,
  'reason': 'Which cloud regions have you operated?',
  'expect': <String, dynamic>{},
  'open_url': '',
  'minutes_left': 5,
};

const _pending = {
  'id': 31,
  'question': 'Describe your largest migration',
  'options': <String>[],
  'answer': null,
  'company': 'Beta',
  'scope': 'beta',
  'seen': 1,
};

Widget _banner(ApiClient api, List<Map<String, dynamic>> requests) =>
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(api),
        attentionProvider.overrideWith((ref) async => requests),
      ],
      child: const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
      ),
    );

Widget _questions(ApiClient api) => ProviderScope(
  retry: (_, _) => null,
  overrides: [
    clientProvider.overrideWithValue(api),
    attentionProvider.overrideWith((ref) async => const []),
  ],
  child: const MaterialApp(home: PendingQuestionsScreen()),
);

ProviderContainer _container(WidgetTester tester, Type of) =>
    ProviderScope.containerOf(tester.element(find.byType(of)), listen: false);

Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump();
}

/// The whole app, opened by a tap on an alert.
Future<GoRouter> _openAlert(
  WidgetTester tester,
  Map<String, dynamic> alert, {
  required List<Map<String, dynamic>> live,
  List<Map<String, dynamic>> pending = const [],
}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.5;
  addTearDown(tester.view.reset);
  final fcm = _Fcm();
  final router = buildRouter();
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        settingsStoreProvider.overrideWithValue(_Store()),
        fcmClientProvider.overrideWithValue(fcm),
        statusProvider.overrideWith((ref) async => {'today': {}}),
        queueProvider.overrideWith(
          (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
        ),
        runsProvider.overrideWith((ref) async => const []),
        httpClientProvider.overrideWithValue(
          MockClient(
            (r) async => switch (r.url.path) {
              '/api/v1/tools/attention_list' => _json({
                'tool': 'attention_list',
                'is_error': false,
                'result': {'requests': live},
              }),
              '/api/v1/form-questions' => _json({'questions': pending}),
              '/api/v1/review' => _json({'counts': {}, 'items': []}),
              _ => _json({'saved': true}),
            },
          ),
        ),
      ],
      child: JobSeekerApp(router: router),
    ),
  );
  await tester.pump(const Duration(seconds: 1));
  await tester.pump(const Duration(seconds: 1));
  fcm.opened.add(alert);
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(seconds: 1));
  }
  return router;
}

Future<Object?> _error(Future<Object?> Function() call) async {
  try {
    await call();
    return null;
  } catch (e) {
    return e;
  }
}

void main() {
  group('the waiting question', () {
    testWidgets('a security code with letters can be typed', (tester) async {
      await tester.pumpWidget(
        _banner(_api((_) async => _json({})), [
          {
            ..._live,
            'kind': 'otp',
            'reason': 'Enter the security code the site emailed you',
          },
        ]),
      );
      await tester.pump();
      final field = tester.widget<TextField>(find.byType(TextField));
      await tester.pumpWidget(const SizedBox());
      expect(field.keyboardType, isNot(TextInputType.number));
      expect(field.autocorrect, isFalse);
    });

    testWidgets('its alert opens exactly that question', (tester) async {
      final router = await _openAlert(
        tester,
        {'kind': 'question', 'job_id': '', 'attention_id': '9'},
        live: [
          {..._live, 'id': 8, 'reason': 'Another question'},
          _live,
        ],
      );
      final asked = find.text('Which cloud regions have you operated?');
      expect(asked, findsOneWidget);
      expect(
        tester.getTopLeft(asked).dy,
        lessThan(tester.getTopLeft(find.text('Another question')).dy),
      );
      expect(find.text('All caught up'), findsNothing);
      await tester.pumpWidget(const SizedBox());
      router.dispose();
    });

    testWidgets('an alert of a closed question says so', (tester) async {
      final router = await _openAlert(tester, {
        'kind': 'question',
        'attention_id': '9',
      }, live: const []);
      expect(
        find.textContaining('The question from this alert is closed'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
      router.dispose();
    });

    testWidgets('one that is live and saved is shown once', (tester) async {
      final router = await _openAlert(
        tester,
        {'kind': 'question', 'attention_id': '9'},
        live: const [_live],
        pending: [
          {..._pending, 'question': '${_live['reason']} *'},
          {..._pending, 'id': 32},
        ],
      );
      expect(
        find.textContaining('Which cloud regions have you operated?'),
        findsOneWidget,
      );
      expect(find.text('1 question to answer'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      router.dispose();
    });

    testWidgets(
      'a No to an offered answer keeps the job waiting for a real one',
      (tester) async {
        final sent = <String>[];
        var refused = false;
        Map<String, dynamic> row() => {
          'id': 7,
          'question': refused
              ? 'What is your notice period?'
              : 'You answered "15 days" to "Notice". Use it here?',
          'original_question': 'What is your notice period?',
          'options': refused ? <String>[] : ['Yes', 'No'],
          if (!refused) 'suggestion': {'answer': '15 days'},
          'answer': null,
        };
        final api = _api((r) async {
          if (r.method == 'POST') {
            sent.add(r.url.path);
            refused = true;
            return _json({'saved': true, 'done': [], 'skipped': []});
          }
          return _json({
            'questions': [row()],
          });
        });
        await tester.pumpWidget(
          ProviderScope(
            retry: (_, _) => null,
            overrides: [
              clientProvider.overrideWithValue(api),
              attentionProvider.overrideWith((ref) async => const []),
            ],
            child: MaterialApp(
              home: Scaffold(
                body: SingleChildScrollView(
                  child: Consumer(
                    builder: (context, ref, _) {
                      ref.watch(pendingQuestionsProvider);
                      return ReviewWhatsNeededSection(
                        job: const {
                          'id': 42,
                          'need': 'answer',
                          'title': 'Cloud Engineer',
                          'questions': [
                            {
                              'id': 7,
                              'question': 'What is your notice period?',
                              'answer': null,
                            },
                          ],
                        },
                        onActionDone: () {},
                      );
                    },
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('Use it here?'), findsOneWidget);
        await tester.tap(find.text('No'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Save and apply'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Save and apply'));
        await tester.pumpAndSettle();
        await confirmPreview(tester);
        await tester.pump();
        await tester.pump(const Duration(seconds: 1));
        expect(sent, ['/api/v1/form-questions/answer']);
        expect(
          find.textContaining('suggested answer is not used'),
          findsOneWidget,
        );
        await tester.pumpAndSettle(const Duration(seconds: 1));
        expect(find.textContaining('Use it here?'), findsNothing);
        expect(find.byType(TextField), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      },
    );
  });

  group('a lost reply', () {
    testWidgets('an answer that hangs is given up while it still counts', (
      tester,
    ) async {
      await tester.pumpWidget(
        _banner(_api((_) => Completer<http.Response>().future), [_live]),
      );
      await tester.pump();
      await tester.enterText(find.byType(TextField), 'Mumbai');
      await tester.tap(find.text('Send'));
      var waited = 0;
      while (waited < 400 && find.byType(SnackBar).evaluate().isEmpty) {
        await tester.pump(const Duration(seconds: 5));
        waited += 5;
      }
      await tester.pump(const Duration(seconds: 20));
      await tester.pumpWidget(const SizedBox());
      expect(waited, lessThanOrEqualTo(30));
    });

    testWidgets('the question is read again and says what is true now', (
      tester,
    ) async {
      final log = <String>[];
      await tester.pumpWidget(
        _questions(
          _api((r) async {
            log.add(r.method);
            if (r.method == 'POST') _lost();
            return _json({
              'questions': [
                // The first Yes was taken: the next question is another one.
                if (log.contains('POST'))
                  {..._pending, 'question': 'Your notice period in days'}
                else
                  {
                    ..._pending,
                    'options': ['Yes', 'No'],
                  },
              ],
            });
          }),
        ),
      );
      await _settle(tester);
      await tester.tap(find.text('Yes'));
      await tester.pump(const Duration(seconds: 1));
      await tester.tap(find.text('Save answer'));
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      expect(log.where((m) => m == 'POST'), hasLength(1));
      expect(log.last, 'GET');
      expect(find.textContaining('did not confirm it'), findsOneWidget);
      // The Yes belonged to the other words.
      final field = tester.widget<TextField>(find.byType(TextField));
      expect(field.controller!.text, isEmpty);
      await tester.pumpWidget(const SizedBox());
    });

    test('a repeated change keeps its id, a new one gets its own', () async {
      final ids = <String?>[];
      var fail = true;
      final api = _api((r) async {
        ids.add(r.headers['Idempotency-Key']);
        if (fail) _lost();
        return _json({'saved': true});
      });
      final first = await _error(() => api.answerFormQuestion(31, 'Yes'));
      expect('$first', contains('may or may not have been done'));
      await _error(() => api.answerFormQuestion(31, 'No'));
      fail = false;
      await api.answerFormQuestion(31, 'Yes');
      await api.answerFormQuestion(31, 'Yes');
      expect(ids.first, hasLength(32));
      expect(ids[1], isNot(ids[0]));
      expect(ids[2], ids[0]);
      expect(ids[3], isNot(ids[0]));
    });

    testWidgets('an alarm that was made is not made twice', (tester) async {
      var saves = 0;
      await tester.pumpWidget(
        testApp(
          const ScheduleScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.endsWith('/alarm_list')) {
                return reply('alarm_list', {
                  'alarms': [if (saves > 0) savedAlarm],
                  'tasks': catalogue,
                });
              }
              saves++;
              _lost();
            },
          ),
        ),
      );
      await openEditor(tester);
      await tester.tap(find.text('Save alarm'));
      await tester.pumpAndSettle();
      expect(saves, 1);
      expect(find.text('Save alarm'), findsNothing);
      expect(find.textContaining('Saved'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  });

  testWidgets('a half typed answer survives a failed refresh', (tester) async {
    var calls = 0;
    await tester.pumpWidget(
      _questions(
        _api((r) async {
          calls++;
          if (calls == 2) return _json({'detail': 'boom'}, 500);
          return _json({
            'questions': [_pending],
          });
        }),
      ),
    );
    await _settle(tester);
    const typed = 'I moved 140 services to a new cluster';
    await tester.enterText(find.byType(TextField), typed);
    final container = _container(tester, PendingQuestionsScreen);
    container.invalidate(pendingQuestionsProvider);
    await _settle(tester);
    expect(find.byType(ErrorPanel), findsNothing);
    expect(find.textContaining('could not be refreshed'), findsOneWidget);
    expect(find.text(typed), findsOneWidget);
    container.invalidate(pendingQuestionsProvider);
    await _settle(tester);
    expect(find.text(typed), findsOneWidget);
    expect(find.textContaining('could not be refreshed'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  test('a job that could not be skipped is not called skipped', () {
    final said = formatReviewActionResult({
      'done': [],
      'skipped': [
        {'job_id': 3, 'reason': 'already being sent'},
      ],
    }, action: 'skip');
    expect(said, contains('1 not skipped: already being sent'));
  });

  group('the profile', () {
    void size(WidgetTester tester) {
      tester.view.physicalSize = const Size(800, 1100);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
    }

    ApiClient server(
      List<http.Request> writes,
      Map<String, dynamic> Function() now,
    ) => testClient(
      handler: (request) async {
        if (request.url.path.contains('form-questions')) {
          return _json({'questions': []});
        }
        if (request.method != 'GET') {
          writes.add(request);
          return _json({'missing_profile_fields': []});
        }
        return _json(now());
      },
    );

    testWidgets('a skill learned while the page is open is kept', (
      tester,
    ) async {
      size(tester);
      var skills = ['Docker'];
      final writes = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: server(
            writes,
            () => {
              'profile': {
                'screening': {
                  'skill_years': {for (final s in skills) s: 3},
                },
              },
              'yaml': '',
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await openProfileDetails(tester, 'Screening answers');
      final years = find.widgetWithText(TextField, '3');
      await tester.ensureVisible(years);
      await tester.enterText(years, '5');
      skills = ['Docker', 'Terraform']; // Learned from an answer.
      await saveProfile(tester);
      final sent = jsonDecode(writes.single.body) as Map<String, dynamic>;
      expect((sent['screening'] as Map)['skill_years'], {
        'Docker': 5,
        'Terraform': 3,
      });
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('an old raw file does not undo practice mode', (tester) async {
      size(tester);
      var yaml = 'safety: {dry_run_default: false}';
      final writes = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: server(writes, () => {'profile': {}, 'yaml': yaml}),
        ),
      );
      await tester.pumpAndSettle();
      await openProfileDetails(tester, 'Advanced');
      final file = find.widgetWithText(TextField, yaml);
      await tester.enterText(file, '$yaml\nsearch: {}');
      yaml = 'safety: {dry_run_default: true}'; // Switched on elsewhere.
      await tester.tap(find.text('Save raw file'));
      await tester.pumpAndSettle();
      expect(writes, isEmpty);
      expect(
        find.textContaining('It changed on your server after you opened it'),
        findsWidgets,
      );
      expect(find.textContaining('search: {}'), findsOneWidget);
      // The way on: load the file of now, then change that.
      await tester.tap(find.text('Save form changes and reload this file'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(TextField, yaml),
        '$yaml\nsearch: {}',
      );
      await tester.tap(find.text('Save raw file'));
      await tester.pumpAndSettle();
      expect(writes.single.body, '$yaml\nsearch: {}');
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('a refused request', () {
    testWidgets('a locked out phone is told so', (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [settingsStoreProvider.overrideWithValue(_Store())],
          child: MaterialApp(
            home: Scaffold(
              body: ErrorPanel(
                error: ApiException(
                  'too many failed auth attempts; try later',
                  status: 429,
                ),
                onRetry: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.textContaining('Check that your server'), findsNothing);
      expect(find.textContaining('15 minutes later'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    test('the reason of an unhealthy server reaches the owner', () async {
      final e = await _error(
        _api(
          (_) async => _json({
            'ok': false,
            'reason': 'scheduler tick thread is not alive',
          }, 503),
        ).health,
      );
      expect('$e', contains('scheduler tick thread'));
    });

    test('a rejected value is explained and never shown back', () async {
      final e = await _error(
        () => _api(
          (_) async => _json({
            'detail': [
              {
                'type': 'string_too_long',
                'loc': ['body', 'app_password'],
                'msg': 'String should have at most 64 characters',
                'input': 'synthetic-secret',
              },
            ],
          }, 422),
        ).linkGmail('a@example.test', 'synthetic-secret'),
      );
      expect('$e', isNot(contains('synthetic-secret')));
      expect('$e', contains('app password: String should have at most'));
    });

    for (final (code, reason) in [
      (401, 'bad token'),
      (429, 'too many failed auth attempts; try later'),
    ]) {
      test('after HTTP $code the app stops asking by itself', () async {
        var asked = 0;
        final api = _api((_) async {
          asked++;
          return _json({'detail': reason}, code);
        });
        for (var i = 0; i < 20; i++) {
          final e = await _error(api.runs) as ApiException;
          expect(e.status, code);
        }
        expect(asked, 1);
        api.askAgain(); // "Try again"
        await _error(api.runs);
        await _error(api.runs);
        expect(asked, 2);
      });
    }

    test('one busy page does not stop the others', () async {
      var asked = 0;
      final api = _api((_) async {
        asked++;
        return _json({'detail': 'browser view is busy'}, 429);
      });
      await _error(api.runs);
      await _error(api.runs);
      expect(asked, 2);
    });
  });
}
