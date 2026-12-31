import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/models/tool_spec.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/decisions.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/widgets/decision_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

const _receipt = {
  'subject': 'We got your application',
  'from': 'jobs@kestrel.example',
  'at': '2026-12-30T08:15:00+00:00',
};

Map<String, dynamic> _unconfirmed(int id, {Map<String, dynamic>? mail}) => {
  'job_id': id,
  'task_id': 1000 + id,
  'title': 'Platform Engineer $id',
  'company': 'Kestrel Systems',
  'location': 'Pune',
  'score': 80,
  'need': 'check_sent',
  'reason': mail == null
      ? 'The bot pressed Submit but saw no confirmation.'
      : 'Is this for this job? ${mail['from']} wrote. If yes, mark it applied.',
  'maybe_receipt': ?mail,
};

Map<String, dynamic> _asking(int id, {bool paused = false}) => {
  'job_id': id,
  'task_id': 1000 + id,
  'title': 'Cloud Engineer $id',
  'company': 'Orbit Payments',
  'location': 'Pune',
  'need': 'answer',
  'reason': 'Not sent: 1 answer missing.',
  'not_sent': true,
  'missing': ['What is your notice period?'],
  if (paused) 'retry_blocked_reason': 'Paused for now.',
  'questions': [
    {'id': id, 'question': 'What is your notice period?', 'scope': ''},
  ],
};

Map<String, dynamic> _message(String kind, int id) => {
  'kind': kind,
  'id': id,
  'to': kind == 'whatsapp' ? '+91 00000 00000' : 'hr@orbit.example',
  'at': '2026-12-30T10:00:00+05:30',
  'subject': kind == 'whatsapp' ? null : 'Application for Cloud Engineer',
  'check': kind == 'whatsapp'
      ? 'Look in the WhatsApp chat.'
      : 'Look in Gmail\'s Sent folder.',
};

Map<String, dynamic> _outage(int id, {bool maybe = false}) => {
  'job_id': id,
  'title': 'Outage Job $id',
  'company': 'Lumen Retail',
  'to': 'hr@lumen.example',
  'at': '2026-12-20T10:00:00+05:30',
  'maybe_sent': maybe,
};

/// Sample server. Without [decisions] it is one that does not know any of the
/// new questions, like the server that runs today.
class _World {
  Map<String, List<Map<String, dynamic>>>? decisions;
  List<Map<String, dynamic>> review = [];
  List<Map<String, dynamic>> questions = [];
  Map<String, dynamic> extra = const {};
  Map<String, Object?> caps = {'applications': 40, 'emails': 50};

  /// What the server says to `mark_applied`, `decide_message` and so on.
  Map<String, Object?> answers = {};
  Set<String> broken = {};

  /// No connection for these.
  Set<String> offline = {};

  /// A server before the answer "this mail is not for this job".
  bool keepsNo = true;

  /// How long the server takes for these.
  Map<String, Duration> slow = {};
  final calls = <(String, Map<String, dynamic>)>[];

  Iterable<Map<String, dynamic>> sent(String name) =>
      calls.where((c) => c.$1 == name).map((c) => c.$2);

  Future<http.Response> answer(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1', '');
    final name = path.split('/').last;
    final args = request.body.isEmpty
        ? <String, dynamic>{}
        : jsonDecode(request.body) as Map<String, dynamic>;
    calls.add((path == '/review/actions' ? '${args['action']}' : name, args));
    if (slow[name] ?? slow[args['action']] case final wait?) {
      await Future<void>.delayed(wait);
    }
    if (offline.contains(name) || offline.contains(args['action'])) {
      throw http.ClientException('Connection refused');
    }
    if (args['action'] == 'not_this_mail' && !answers.containsKey(name)) {
      if (!keepsNo) {
        return http.Response(
          '{"detail":"action must be retry, skip, mark_applied, or not_applied"}',
          422,
        );
      }
      if (!answers.containsKey('not_this_mail')) {
        for (final job in review) {
          if ((args['job_ids'] as List).contains(job['job_id'])) {
            job
              ..remove('maybe_receipt')
              ..['reason'] = 'The bot pressed Submit but saw no confirmation.';
          }
        }
      }
    }
    if (broken.contains(name)) {
      return http.Response('{"detail":"The server had a problem"}', 400);
    }
    final decided = decisions;
    if (decided == null &&
        const {
          'waiting_decisions',
          'decide_message',
          'retry_outage_jobs',
        }.contains(name)) {
      return http.Response('{"detail":"unknown tool"}', 404);
    }
    final Object body = switch (path) {
      '/review' => {'items': review, 'counts': const {}},
      '/review/actions' =>
        answers[args['action']] ??
            {'done': args['job_ids'], 'skipped': const []},
      '/form-questions' => {'questions': questions},
      '/form-questions/answer' => () {
        questions.removeWhere((q) => q['id'] == args['id']);
        return {'saved': true};
      }(),
      '/runs' => const {'runs': []},
      '/queue' => const {'running': [], 'queued': []},
      _ when path.startsWith('/tools/') => {
        'tool': name,
        'is_error':
            answers[name] is Map && (answers[name] as Map)['error'] != null,
        'result':
            answers[name] ??
            switch (name) {
              'attention_list' => const {'requests': []},
              'list_jobs' => const {'jobs': [], 'total': 0, 'offset': 0},
              'waiting_decisions' => decided,
              'decide_message' => () {
                decided!['messages']!.removeWhere(
                  (m) => m['kind'] == args['kind'] && m['id'] == args['id'],
                );
                return {'ok': true, ...args};
              }(),
              'retry_outage_jobs' => () {
                final ids = args['job_ids'] as List;
                decided!['outage_jobs']!.removeWhere(
                  (j) => ids.contains(j['job_id']),
                );
                return {'done': ids, 'skipped': const []};
              }(),
              _ => {
                'candidate': 'Asha Rao',
                'resume': {'exists': true},
                'login_sessions_saved': {'linkedin': true},
                'dry_run_default': false,
                'real_actions_allowed': true,
                'today': {'applications': 9, 'emails_sent': 14, 'caps': caps},
                'autopilot': {'stopped': false, 'cooldowns': const {}},
                ...extra,
              },
            },
      },
      _ => const {},
    };
    return http.Response(
      jsonEncode(body),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

class _Alerts extends NoopFcmClient {
  final opened = StreamController<Map<String, dynamic>>.broadcast();
  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData => opened.stream;
}

class _Receipts implements ReceiptStore {
  List<String> kept = [];
  @override
  Future<List<String>> load() async => kept;
  @override
  Future<void> save(List<String> keys) async => kept = keys;
}

Future<void> _open(
  WidgetTester tester,
  _World world, {
  String at = '/',
  _Receipts? receipts,
  FcmClient? fcm,
  Size size = const Size(390, 1600),
  double text = 1,
  ThemeMode mode = ThemeMode.light,
  NrPalette palette = NrPalette.blue,

  /// As on the phone: what failed is asked for again by itself.
  bool retries = false,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.platformDispatcher.textScaleFactorTestValue = text;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  final router = buildRouter(initialLocation: at);
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      retry: retries ? null : (_, _) => null,
      overrides: [
        clientProvider.overrideWithValue(testClient(handler: world.answer)),
        receiptStoreProvider.overrideWithValue(receipts ?? _Receipts()),
        themeModeProvider.overrideWithBuild((_, _) => mode),
        paletteProvider.overrideWithBuild((_, _) => palette),
        if (fcm != null) fcmClientProvider.overrideWithValue(fcm),
      ],
      child: JobSeekerApp(router: router),
    ),
  );
  await _settle(tester);
}

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> _tap(WidgetTester tester, Finder what) async {
  // Far down a long page a row is not built yet.
  for (var i = 0; i < 40 && what.evaluate().isEmpty; i++) {
    await tester.drag(find.byType(Scrollable).last, const Offset(0, -300));
    await tester.pump(const Duration(milliseconds: 100));
  }
  await tester.ensureVisible(what);
  await tester.pump();
  await tester.tap(what);
  await _settle(tester);
}

Future<void> _close(WidgetTester tester) async {
  expect(tester.takeException(), isNull);
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 1));
}

Finder _key(String key) => find.byKey(ValueKey(key));

void main() {
  group('a server without the new answers', () {
    for (final at in ['/', '/jobs?stage=review', '/decisions']) {
      testWidgets('shows no new part and no error at $at', (tester) async {
        final world = _World()..review = [_unconfirmed(1)];
        await _open(tester, world, at: at);
        expect(world.sent('waiting_decisions'), isNotEmpty);
        for (final key in [
          'decide-messages',
          'decide-outage',
          'home-paused',
          'home-receipt',
          'receipt-yes',
        ]) {
          expect(_key(key), findsNothing, reason: key);
        }
        expect(find.textContaining('could not be loaded'), findsNothing);
        if (at == '/decisions') {
          expect(_key('decisions-empty'), findsOneWidget);
        }
        await _close(tester);
      });
    }

    testWidgets('Home still says that nothing waits', (tester) async {
      await _open(tester, _World());
      expect(_key('home-caught-up'), findsOneWidget);
      await _tap(tester, _key('home-bell'));
      expect(_key('alerts-caught-up'), findsOneWidget);
      await _close(tester);
    });
  });

  testWidgets('a new server that fails is not "nothing needs you"', (
    tester,
  ) async {
    final world = _World()
      ..decisions = {}
      ..broken = {'waiting_decisions'};
    await _open(tester, world);
    expect(_key('home-caught-up'), findsNothing);
    expect(
      find.text('Messages that may not have been sent could not be loaded.'),
      findsOneWidget,
    );
    await _close(tester);
  });

  group('a message of unknown delivery', () {
    _World world(String kind) => _World()
      ..decisions = {
        'messages': [_message(kind, 7)],
        'outage_jobs': [],
      };

    testWidgets('is on Home, says what to check, and Sent only records it', (
      tester,
    ) async {
      final w = world('email');
      await _open(tester, w);
      expect(_key('home-caught-up'), findsNothing);
      await _tap(tester, _key('decide-messages'));
      expect(find.text('We don\'t know if this was sent'), findsOneWidget);
      expect(find.text('Email to hr@orbit.example'), findsOneWidget);
      expect(find.text('Look in Gmail\'s Sent folder.'), findsOneWidget);
      expect(
        find.textContaining('it is noted as sent and is not sent again'),
        findsOneWidget,
      );
      expect(w.sent('decide_message'), isEmpty);
      await _tap(tester, _key('sent-email-7'));
      expect(w.sent('decide_message').single, {
        'kind': 'email',
        'id': 7,
        'sent': true,
      });
      expect(find.text('Noted as sent. It is not sent again.'), findsOneWidget);
      expect(_key('decisions-empty'), findsOneWidget);
      await _close(tester);
    });

    for (final (kind, back) in [
      ('email', 'a new email can be sent later'),
      ('whatsapp', 'can get a new message later'),
      ('reply', 'back to the Recruiter inbox'),
    ]) {
      testWidgets('$kind: Not sent asks first and says what follows', (
        tester,
      ) async {
        final w = world(kind);
        await _open(tester, w, at: '/decisions');
        expect(find.textContaining(back), findsOneWidget);
        await _tap(tester, _key('not-sent-$kind-7'));
        expect(find.text('Are you sure it was not sent?'), findsOneWidget);
        expect(find.textContaining('can get it twice'), findsOneWidget);
        await _tap(tester, find.text('Go back'));
        expect(w.sent('decide_message'), isEmpty);

        await _tap(tester, _key('not-sent-$kind-7'));
        await _tap(tester, _key('unsure-confirm'));
        expect(w.sent('decide_message').single['sent'], isFalse);
        expect(find.textContaining('Noted as not sent.'), findsOneWidget);
        await _close(tester);
      });
    }

    testWidgets('a refused answer is never shown as saved', (tester) async {
      final w = world('email')
        ..answers = {
          'decide_message': {
            'error': 'This message is already decided or does not exist.',
          },
        };
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('sent-email-7'));
      expect(find.textContaining('already decided'), findsOneWidget);
      expect(find.textContaining('Noted as'), findsNothing);
      expect(_key('sent-email-7'), findsOneWidget);

      w
        ..answers = {}
        ..broken = {'decide_message'};
      await _tap(tester, _key('sent-email-7'));
      expect(find.textContaining('Noted as'), findsNothing);
      expect(_key('sent-email-7'), findsOneWidget);
      await _close(tester);
    });

    test('its alert opens the page; a broken service opens Home', () {
      expect(
        reviewLocationFromAlertData({'kind': 'message_unknown'}),
        '/decisions',
      );
      expect(reviewLocationFromAlertData({'kind': 'service'}), '/');
    });
  });

  group('jobs stopped by an outage', () {
    _World world(List<Map<String, dynamic>> jobs) =>
        _World()..decisions = {'messages': [], 'outage_jobs': jobs};

    testWidgets('are offered, but do not block "Nothing needs you"', (
      tester,
    ) async {
      await _open(tester, world([_outage(1), _outage(2)]));
      expect(_key('home-caught-up'), findsOneWidget);
      expect(find.text('2 jobs stopped by an outage'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('one is retried after a clear warning', (tester) async {
      final w = world([_outage(1), _outage(2)]);
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('outage-retry-1'));
      expect(find.text('Retry this job?'), findsOneWidget);
      expect(
        find.textContaining('This is a real application or email'),
        findsOneWidget,
      );
      await _tap(tester, find.text('Go back'));
      expect(w.sent('retry_outage_jobs'), isEmpty);
      await _tap(tester, _key('outage-retry-1'));
      await _tap(tester, _key('outage-confirm'));
      expect(w.sent('retry_outage_jobs').single, {
        'job_ids': [1],
      });
      expect(find.text('1 job is back in line.'), findsOneWidget);
      expect(_key('outage-1'), findsNothing);
      expect(_key('outage-2'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('Retry all leaves out what may have been sent', (tester) async {
      final w = world([
        for (var i = 1; i <= 130; i++) _outage(i),
        _outage(900, maybe: true),
      ]);
      await _open(tester, w, at: '/decisions');
      expect(find.text('Retry the 130 not sent'), findsOneWidget);
      expect(_key('outage-21'), findsNothing, reason: 'the list is short');
      await _tap(tester, _key('outage-retry-all'));
      expect(
        find.textContaining('These are real applications or emails'),
        findsOneWidget,
      );
      await _tap(tester, _key('outage-confirm'));
      final asked = [
        for (final call in w.sent('retry_outage_jobs')) call['job_ids'] as List,
      ];
      expect(asked.map((ids) => ids.length), [100, 30]);
      expect(asked.expand((ids) => ids), isNot(contains(900)));
      expect(find.text('130 jobs are back in line.'), findsOneWidget);

      expect(find.text('May have been sent. Check first.'), findsOneWidget);
      await _tap(tester, _key('outage-retry-900'));
      expect(find.textContaining('can send it twice'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('says when scheduled runs send nothing', (tester) async {
      final w = world([_outage(1)])..extra = {'dry_run_default': true};
      await _open(tester, w);
      await _tap(tester, _key('decide-outage'));
      await _tap(tester, _key('outage-retry-1'));
      expect(find.textContaining('Practice mode is on for'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('a refused or failed retry is not a success', (tester) async {
      final w = world([_outage(1)])
        ..answers = {
          'retry_outage_jobs': {
            'done': const [],
            'skipped': [1],
          },
        };
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('outage-retry-1'));
      await _tap(tester, _key('outage-confirm'));
      expect(
        find.textContaining('Nothing was put back in line.'),
        findsOneWidget,
      );
      w
        ..answers = {}
        ..broken = {'retry_outage_jobs'};
      await _tap(tester, _key('outage-retry-1'));
      await _tap(tester, _key('outage-confirm'));
      expect(find.textContaining('back in line.'), findsNothing);
      expect(_key('outage-1'), findsOneWidget);
      await _close(tester);
    });
  });

  group('a mail that is probably the receipt', () {
    testWidgets('Yes marks the job as applied, and only then', (tester) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt), _unconfirmed(6)];
      await _open(tester, w, at: '/jobs?stage=review');
      expect(find.byType(ReceiptQuestion), findsOneWidget);
      expect(find.text('Is this for this job?'), findsOneWidget);
      expect(find.text('Mail: We got your application'), findsOneWidget);
      expect(w.sent('mark_applied'), isEmpty);
      w.review = [_unconfirmed(6)];
      await _tap(tester, _key('receipt-yes'));
      expect(w.sent('mark_applied').single['job_ids'], [5]);
      expect(find.text('This job is now marked as applied.'), findsOneWidget);
      expect(find.byType(ReceiptQuestion), findsNothing);
      await _close(tester);
    });

    testWidgets('a Yes the server refuses is not shown as applied', (
      tester,
    ) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt)]
        ..answers = {
          'mark_applied': {
            'done': const [],
            'skipped': [
              {'job_id': 5, 'reason': 'a newer attempt is running'},
            ],
          },
        };
      await _open(tester, w, at: '/jobs?stage=review');
      await _tap(tester, _key('receipt-yes'));
      expect(
        find.text('Not marked as applied: a newer attempt is running'),
        findsOneWidget,
      );
      expect(find.byType(ReceiptQuestion), findsOneWidget);
      await _close(tester);
    });

    testWidgets('No is kept by the server and the job stays open', (
      tester,
    ) async {
      final store = _Receipts();
      final w = _World()
        ..review = [
          _unconfirmed(5, mail: {..._receipt, 'key': 'a1'}),
        ];
      await _open(tester, w, at: '/jobs?stage=review', receipts: store);
      await _tap(tester, _key('receipt-no'));
      expect(w.sent('not_this_mail').single['job_ids'], [5]);
      expect(w.sent('mark_applied'), isEmpty);
      expect(w.sent('not_applied'), isEmpty);
      expect(find.textContaining('Noted. This mail is not for'), findsOne);
      expect(find.byType(ReceiptQuestion), findsNothing);
      expect(find.text('Platform Engineer 5'), findsOneWidget);
      expect(store.kept, isEmpty, reason: 'the server keeps it');
      // Another mail for the same job, even of the same second, is asked.
      w.review = [
        _unconfirmed(5, mail: {..._receipt, 'key': 'b2'}),
      ];
      await _close(tester);
      await _open(tester, w, at: '/jobs?stage=review', receipts: store);
      expect(find.byType(ReceiptQuestion), findsOneWidget);
      await _close(tester);
    });

    for (final at in [
      '/',
      '/jobs?stage=review',
      '/jobs?stage=review&job_id=5',
    ]) {
      testWidgets('without a connection a No is not saved, at $at', (
        tester,
      ) async {
        final store = _Receipts();
        final w = _World()
          ..review = [_unconfirmed(5, mail: _receipt)]
          ..offline = {'not_this_mail'};
        await _open(tester, w, at: at, receipts: store);
        if (at == '/') await _tap(tester, _key('home-receipt'));
        // The job's own sheet lies above the list, which asks the same.
        Finder top(String key) => _key(key).last;
        await _tap(tester, top('receipt-no'));
        // In the card itself: a message under a sheet is not seen.
        expect(
          find.textContaining('Your No was not saved.').hitTestable(),
          findsOneWidget,
        );
        expect(find.textContaining('Noted'), findsNothing);
        expect(find.byType(ReceiptQuestion), findsWidgets);
        expect(store.kept, isEmpty);
        w.offline = {};
        await _tap(tester, top('receipt-again'));
        expect(w.sent('not_this_mail'), hasLength(2));
        expect(find.textContaining('was not saved'), findsNothing);
        expect(find.byType(ReceiptQuestion), findsNothing);
        expect(find.textContaining('Noted. This mail is not for'), findsOne);
        await _close(tester);
      });
    }

    testWidgets('a failed Yes stays in the card and is tried again', (
      tester,
    ) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt)]
        ..offline = {'mark_applied'};
      await _open(tester, w);
      await _tap(tester, _key('home-receipt'));
      await _tap(tester, _key('receipt-yes'));
      expect(
        find.textContaining('Your Yes was not saved.').hitTestable(),
        findsOneWidget,
      );
      expect(find.textContaining('marked as applied.'), findsNothing);
      w.offline = {};
      await _tap(tester, _key('receipt-again'));
      expect(w.sent('mark_applied'), hasLength(2));
      expect(w.sent('not_this_mail'), isEmpty);
      expect(find.text('This job is now marked as applied.'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('a No of which the reply was lost is not a failure', (
      tester,
    ) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt)]
        ..answers = {
          'not_this_mail': {
            'done': const [],
            'skipped': [
              {'job_id': 5, 'reason': 'no mail is waiting for an answer'},
            ],
          },
        };
      await _open(tester, w, at: '/jobs?stage=review');
      await _tap(tester, _key('receipt-no'));
      expect(
        find.text('This mail question was already answered.'),
        findsOneWidget,
      );
      expect(find.byType(ReceiptQuestion), findsNothing);
      await _close(tester);
    });

    testWidgets('a slow No is sent once, and told after the sheet is closed', (
      tester,
    ) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt)]
        ..slow = {'not_this_mail': const Duration(seconds: 4)};
      await _open(tester, w);
      await _tap(tester, _key('home-receipt'));
      await _tap(tester, _key('receipt-no'));
      await tester.tap(_key('receipt-no'), warnIfMissed: false);
      await tester.tap(_key('receipt-yes'), warnIfMissed: false);
      await tester.tap(_key('receipt-look'), warnIfMissed: false);
      await _settle(tester);
      expect(find.text('The mail'), findsNothing);
      expect(find.textContaining('Noted'), findsNothing);
      await tester.tapAt(const Offset(20, 20));
      await _settle(tester);
      expect(find.byType(ReceiptQuestion), findsNothing);
      expect(_key('home-receipt'), findsOneWidget);
      await tester.pump(const Duration(seconds: 4));
      await _settle(tester);
      expect(find.textContaining('Noted. This mail is not for'), findsOne);
      expect(_key('home-receipt'), findsNothing);
      expect(w.sent('not_this_mail'), hasLength(1));
      expect(w.sent('mark_applied'), isEmpty);
      await _close(tester);
    });

    testWidgets('an older server: the phone remembers the No', (tester) async {
      final store = _Receipts();
      final w = _World()
        ..keepsNo = false
        ..review = [_unconfirmed(5, mail: _receipt)];
      await _open(tester, w, at: '/jobs?stage=review', receipts: store);
      await _tap(tester, _key('receipt-no'));
      expect(w.sent('mark_applied'), isEmpty);
      expect(w.sent('not_applied'), isEmpty);
      expect(find.byType(ReceiptQuestion), findsNothing);
      expect(find.text('Platform Engineer 5'), findsOneWidget);
      expect(find.textContaining('If yes, mark it applied'), findsNothing);
      expect(store.kept, hasLength(1));
      await _close(tester);

      // After a restart; a newer mail is a new question.
      await _open(tester, w, at: '/jobs?stage=review', receipts: store);
      expect(find.byType(ReceiptQuestion), findsNothing);
      await _close(tester);
      w.review = [
        _unconfirmed(5, mail: {..._receipt, 'at': '2026-12-31T08:15:00+00:00'}),
      ];
      await _open(tester, w, at: '/jobs?stage=review', receipts: store);
      expect(find.byType(ReceiptQuestion), findsOneWidget);
      await _close(tester);
    });

    testWidgets('Look at the mail shows it and changes nothing', (
      tester,
    ) async {
      String? copied;
      final opened = <String>[];
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String?;
        }
        return null;
      });
      const launcher = MethodChannel('plugins.flutter.io/url_launcher');
      messenger.setMockMethodCallHandler(launcher, (call) async {
        opened.add('${(call.arguments as Map)['url']}');
        return true;
      });
      addTearDown(() {
        messenger.setMockMethodCallHandler(SystemChannels.platform, null);
        messenger.setMockMethodCallHandler(launcher, null);
      });
      final w = _World()..review = [_unconfirmed(5, mail: _receipt)];
      await _open(tester, w, at: '/jobs?stage=review');
      await _tap(tester, _key('receipt-look'));
      expect(find.text('The mail'), findsOneWidget);
      expect(find.textContaining('The app keeps only this.'), findsOneWidget);
      expect(find.text('From jobs@kestrel.example'), findsNWidgets(2));
      await _tap(tester, _key('receipt-gmail'));
      expect(copied, 'We got your application');
      expect(opened, everyElement('https://mail.google.com/mail/'));
      expect(w.sent('mark_applied'), isEmpty);
      await _close(tester);
    });

    testWidgets('Home and the job itself ask the same', (tester) async {
      final w = _World()..review = [_unconfirmed(5, mail: _receipt)];
      await _open(tester, w);
      await _tap(tester, _key('home-receipt'));
      expect(find.text('Is this for this job?'), findsOneWidget);
      expect(find.text('Job: Platform Engineer 5, Kestrel Systems'), findsOne);
      await _tap(tester, _key('receipt-yes'));
      expect(w.sent('mark_applied').single['job_ids'], [5]);
      await _close(tester);

      await _open(tester, w, at: '/jobs?stage=review&job_id=5');
      expect(find.byType(NrSheet), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(NrSheet),
          matching: find.byType(ReceiptQuestion),
        ),
        findsOneWidget,
      );
      await _close(tester);
    });
  });

  group('a shared service that is down', () {
    final now = DateTime(2026, 12, 31, 12);
    Map<String, dynamic> down(String name, {int failures = 9, String? why}) => {
      'services_down': {
        name: {
          'since': '2026-12-31T09:00:00+05:30',
          'reason': why ?? 'x',
          'failures': failures,
        },
      },
    };

    test('nothing with a server that does not tell', () {
      expect(pausedServices(const {}), isEmpty);
      expect(
        pausedServices(const {'services_down': null, 'llm': 'x'}),
        isEmpty,
      );
      expect(
        pausedServices(const {
          'llm': {
            'ready': true,
            'breaker': {'state': 'closed', 'open_until': 0},
          },
        }),
        isEmpty,
      );
    });

    test('what the server lists is down, whatever its count', () {
      List<String> ids(Map<String, dynamic> s) => [
        for (final p in pausedServices(s, now: now)) p.id,
      ];
      for (final (name, id) in const [
        ('mail', 'mail'),
        ('mail_read', 'mail'),
        ('whatsapp', 'whatsapp'),
        ('browser', 'browser'),
        ('naukri_search', 'naukri_search'),
        ('disk', 'disk'),
      ]) {
        expect(ids(down(name, failures: 1)), [id]);
      }
      expect(ids(const {'services_down': <String, dynamic>{}}), isEmpty);
      expect(
        ids({
          ...down('naukri_search'),
          'autopilot': {
            'cooldowns': {'naukri_search': 'until later'},
          },
        }),
        isEmpty,
        reason: 'the pause of Naukri is already shown',
      );
    });

    test('a refused Gmail password opens Settings', () {
      final mail = pausedServices(
        down(
          'mail_read',
          failures: 1,
          why: 'Google refused the saved app password. Link Gmail again.',
        ),
      ).single;
      expect(mail.route, '/settings');
      expect(mail.line, contains('link Gmail again'));
    });

    test('the AI is paused until its time, not after it', () {
      Map<String, dynamic> open(DateTime until) => {
        'llm': {
          'ready': true,
          'breaker': {
            'state': 'open',
            'open_until': until.millisecondsSinceEpoch / 1000,
          },
        },
      };
      expect(
        pausedServices(
          open(now.add(const Duration(minutes: 5))),
          now: now,
        ).single.line,
        contains('It tries again by itself at 12:05 PM.'),
      );
      expect(
        pausedServices(
          open(now.subtract(const Duration(minutes: 5))),
          now: now,
        ),
        isEmpty,
      );
      expect(
        pausedServices(const {
          'llm': {'ready': false, 'reason': 'llm credits exhausted'},
        }).single.route,
        '/settings',
      );
    });

    testWidgets('Home names it, and the bell too', (tester) async {
      final w = _World()
        ..extra = {
          'services_down': {
            'mail': {'since': '', 'reason': 'x', 'failures': 1},
            'disk': {'since': '', 'reason': 'x', 'failures': 1},
          },
          'disk_free_mb': 320,
        };
      await _open(tester, w);
      expect(find.text('Sending email is paused'), findsOneWidget);
      expect(find.textContaining('go out by themselves'), findsOneWidget);
      expect(find.textContaining('320 MB of space left'), findsOneWidget);
      await _tap(tester, _key('home-bell'));
      expect(find.text('Sending email is paused'), findsNWidgets(2));
      await _close(tester);
    });
  });

  group('a page left before the server answers', () {
    for (final fails in [false, true]) {
      testWidgets(fails ? 'still says it failed' : 'still says it is done', (
        tester,
      ) async {
        final w = _World()
          ..decisions = {
            'messages': [_message('email', 7)],
            'outage_jobs': [_outage(1)],
          }
          ..offline = fails ? {'decide_message'} : {}
          ..slow = {'decide_message': const Duration(seconds: 4)};
        await _open(tester, w);
        await _tap(tester, _key('decide-messages'));
        await _tap(tester, _key('sent-email-7'));
        await tester.binding.handlePopRoute();
        await _settle(tester);
        expect(find.text('Please check'), findsNothing);
        await tester.pump(const Duration(seconds: 4));
        await _settle(tester);
        expect(
          find.text('Noted as sent. It is not sent again.'),
          fails ? findsNothing : findsOneWidget,
        );
        expect(
          find.textContaining('Cannot reach server'),
          fails ? findsOneWidget : findsNothing,
        );
        expect(_key('decide-messages'), fails ? findsOneWidget : findsNothing);
        await _close(tester);
      });
    }

    testWidgets('an answered message asks no more while the list is slow', (
      tester,
    ) async {
      final w = _World()
        ..decisions = {
          'messages': [_message('email', 7)],
          'outage_jobs': [_outage(1), _outage(2)],
        };
      await _open(tester, w, at: '/decisions');
      w.slow = {'waiting_decisions': const Duration(seconds: 6)};
      await _tap(tester, _key('sent-email-7'));
      expect(find.text('Noted as sent.'), findsOneWidget);
      expect(_key('not-sent-email-7'), findsNothing);
      await tester.pump(const Duration(seconds: 6));
      await _settle(tester);
      expect(_key('unsure-email-7'), findsNothing);
      await _tap(tester, _key('outage-retry-1'));
      await _tap(tester, _key('outage-confirm'));
      expect(_key('outage-1'), findsNothing);
      expect(_key('outage-2'), findsOneWidget);
      await tester.pump(const Duration(seconds: 6));
      await _settle(tester);
      expect(w.sent('retry_outage_jobs'), hasLength(1));
      await _close(tester);
    });
  });

  group('a first-time user', () {
    Map<String, List<Map<String, dynamic>>> both() => {
      'messages': [_message('email', 7), _message('whatsapp', 8)],
      'outage_jobs': [_outage(1), _outage(2)],
    };

    testWidgets('keeps the page while the lost connection is tried again', (
      tester,
    ) async {
      final w = _World()..decisions = both();
      await _open(tester, w, at: '/decisions', retries: true);
      w
        ..offline = {'decide_message', 'waiting_decisions'}
        ..slow = {'waiting_decisions': const Duration(milliseconds: 300)};
      await tester.tap(_key('sent-email-7'));
      // Each failed look is followed by another one, with a longer pause.
      for (var i = 0; i < 80; i++) {
        await tester.pump(const Duration(milliseconds: 100));
        expect(_key('unsure-email-7'), findsOneWidget, reason: '$i');
        expect(_key('unsure-whatsapp-8'), findsOneWidget, reason: '$i');
      }
      expect(w.sent('waiting_decisions').length, greaterThan(3));
      expect(find.textContaining('could not be refreshed'), findsOneWidget);
      expect(find.textContaining('Noted as'), findsNothing);
      w.offline = {};
      await tester.pump(const Duration(seconds: 7));
      await _settle(tester);
      expect(find.textContaining('could not be refreshed'), findsNothing);
      await _close(tester);
    });

    testWidgets('sees that a slow server is still working', (tester) async {
      final w = _World()
        ..decisions = both()
        ..slow = {'decide_message': const Duration(seconds: 5)};
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('sent-email-7'));
      await tester.tap(_key('sent-email-7'), warnIfMissed: false);
      await tester.tap(_key('not-sent-email-7'), warnIfMissed: false);
      await _settle(tester);
      expect(w.sent('decide_message'), hasLength(1));
      expect(find.textContaining('Noted as'), findsNothing);
      expect(find.text('Are you sure it was not sent?'), findsNothing);
      await tester.pump(const Duration(seconds: 5));
      await _settle(tester);
      expect(find.textContaining('Noted as sent'), findsOneWidget);
      expect(_key('unsure-email-7'), findsNothing);
      expect(_key('unsure-whatsapp-8'), findsOneWidget);
      expect(w.sent('decide_message'), hasLength(1));
      await _close(tester);
    });

    testWidgets('gets one retry from a double tap', (tester) async {
      final w = _World()
        ..decisions = both()
        ..slow = {'retry_outage_jobs': const Duration(seconds: 3)};
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('outage-retry-all'));
      await tester.tap(_key('outage-confirm'));
      await tester.tap(_key('outage-confirm'), warnIfMissed: false);
      await _settle(tester);
      await tester.tap(_key('outage-retry-1'), warnIfMissed: false);
      await _settle(tester);
      expect(find.text('Retry this job?'), findsNothing);
      await tester.pump(const Duration(seconds: 3));
      await _settle(tester);
      expect(w.sent('retry_outage_jobs'), hasLength(1));
      expect(find.text('2 jobs are back in line.'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('hears about practice mode also from an alert', (tester) async {
      final w = _World()
        ..decisions = both()
        ..extra = {'dry_run_default': true};
      await _open(tester, w, at: '/decisions');
      await _tap(tester, _key('outage-retry-1'));
      expect(
        find.textContaining('Practice mode is on for scheduled runs'),
        findsOneWidget,
      );
      await _close(tester);
    });

    testWidgets('answers one mail question with a double tap, not two', (
      tester,
    ) async {
      final w = _World()
        ..review = [
          _unconfirmed(5, mail: _receipt),
          _unconfirmed(6, mail: _receipt),
        ];
      await _open(tester, w, at: '/jobs?stage=review');
      final no = tester.getCenter(_key('receipt-no'));
      await tester.tapAt(no);
      await tester.pump(const Duration(milliseconds: 120));
      await tester.tapAt(no);
      await _settle(tester);
      expect(w.sent('not_this_mail').single['job_ids'], [5]);
      expect(find.text('Job: Platform Engineer 6, Kestrel Systems'), findsOne);
      await _tap(tester, _key('receipt-no'));
      expect(w.sent('not_this_mail').last['job_ids'], [6]);
      await _close(tester);
    });

    testWidgets('a Yes that had already arrived is not a failure', (
      tester,
    ) async {
      final w = _World()
        ..review = [_unconfirmed(5, mail: _receipt)]
        ..answers = {
          'mark_applied': {
            'done': const [],
            'skipped': [
              {'job_id': 5, 'reason': 'already applied'},
            ],
          },
        };
      await _open(tester, w);
      await _tap(tester, _key('home-receipt'));
      await _tap(tester, _key('receipt-yes'));
      expect(
        find.text('This job was already marked as applied.'),
        findsOneWidget,
      );
      expect(find.byType(ReceiptQuestion), findsNothing);
      await _close(tester);
    });

    testWidgets('a live question counts once', (tester) async {
      final w = _World()
        ..questions = [
          {
            'id': -9,
            'live': true,
            'attention_id': 9,
            'question': 'Notice period?',
            'answer': null,
          },
          {'id': 3, 'question': 'Current city?', 'answer': null},
        ];
      await _open(tester, w);
      expect(find.text('1 question for you'), findsOneWidget);
      await _close(tester);
    });
  });

  group('an alert', () {
    for (final (kind, page) in [
      ('message_unknown', 'Please check'),
      ('form_question', 'Questions'),
    ]) {
      testWidgets('$kind opens a page with a way back', (tester) async {
        final taps = _Alerts();
        addTearDown(taps.opened.close);
        await _open(tester, _World(), fcm: taps);
        taps.opened.add({'kind': kind});
        await _settle(tester);
        expect(find.text(page), findsWidgets);
        await _tap(tester, find.byTooltip('Back'));
        expect(_key('home-bell'), findsOneWidget);
        await _close(tester);
      });
    }
  });

  group('faults of the first version', () {
    testWidgets('a saved answer is no longer called missing', (tester) async {
      final w = _World()
        ..review = [_asking(3, paused: true)]
        ..questions = [
          {'id': 3, 'question': 'What is your notice period?', 'answer': ''},
        ];
      await _open(tester, w, at: '/jobs?stage=review&job_id=3');
      final sheet = find.byType(NrSheet);
      Finder inSheet(Finder f) => find.descendant(of: sheet, matching: f);
      expect(inSheet(find.text('Not sent: 1 answer missing.')), findsOneWidget);
      expect(
        inSheet(find.textContaining('Will be saved for every later form')),
        findsOneWidget,
      );
      expect(inSheet(find.textContaining('Saved for every')), findsNothing);

      final field = _key('review-question-answer-3');
      await tester.enterText(field, '30 days');
      await _settle(tester);
      expect(inSheet(find.textContaining('Saved for every')), findsNothing);
      await _tap(tester, find.text('Save answers'));
      expect(inSheet(find.text('Not sent: 1 answer missing.')), findsNothing);
      expect(
        inSheet(find.text('Your answers are saved. Nothing was sent yet.')),
        findsOneWidget,
      );
      // Once to read and once to hold the room.
      expect(inSheet(find.textContaining('Saved for every')), findsWidgets);
      expect(find.text('Save answers'), findsNothing);

      // Another answer is again something to save.
      await tester.enterText(field, '60 days');
      await _settle(tester);
      expect(find.text('Save answers'), findsOneWidget);
      expect(
        inSheet(find.textContaining('Will be saved for every')),
        findsWidgets,
      );
      await _close(tester);
    });

    testWidgets('an answer that was not saved stays missing', (tester) async {
      final w = _World()
        ..review = [_asking(3, paused: true)]
        ..broken = {'answer'};
      await _open(tester, w, at: '/jobs?stage=review&job_id=3');
      await tester.enterText(_key('review-question-answer-3'), '30 days');
      await _settle(tester);
      await _tap(tester, find.text('Save answers'));
      expect(find.text('Not sent: 1 answer missing.'), findsWidgets);
      expect(find.textContaining('Your answers are saved'), findsNothing);
      await _close(tester);
    });

    testWidgets('a saved answer is no longer counted as open', (tester) async {
      final w = _World()
        ..review = [_asking(3, paused: true)]
        ..questions = [
          for (var i = 3; i <= 5; i++)
            {'id': i, 'question': 'Q$i', 'answer': ''},
        ];
      await _open(tester, w, at: '/jobs?stage=review&job_id=3');
      expect(find.text('Answer 3 questions'), findsOneWidget);
      await tester.enterText(_key('review-question-answer-3'), '30 days');
      await _settle(tester);
      await _tap(tester, find.text('Save answers'));
      await _settle(tester);
      expect(find.text('Answer 2 questions'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('Home and Jobs count the same questions', (tester) async {
      final w = _World()
        ..review = [_asking(1), _asking(2)]
        ..questions = [
          for (var i = 1; i <= 5; i++)
            {'id': i, 'question': 'Q$i', 'answer': ''},
        ];
      await _open(tester, w);
      expect(find.text('Answer 5 questions'), findsOneWidget);
      await _close(tester);
      await _open(tester, w, at: '/jobs?stage=review');
      expect(find.text('Answer 5 questions'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('one Cancel while several jobs are selected', (tester) async {
      final w = _World()..review = [_unconfirmed(1), _unconfirmed(2)];
      await _open(tester, w, at: '/jobs?stage=review');
      await _tap(tester, find.text('Select several'));
      expect(find.text('Cancel'), findsOneWidget);
      await _tap(tester, find.text('Cancel'));
      expect(find.text('Select several'), findsOneWidget);
      await _close(tester);
    });

    test('the task is called as its page', () {
      expect(toolTitle('autopilot_run'), 'Start applying');
    });
  });

  group('no limit', () {
    testWidgets('Home says so, without a ring to fill', (tester) async {
      final w = _World()
        ..caps = {'applications': null, 'emails': 50}
        ..extra = {'services_down': const {}};
      await _open(tester, w);
      final tile = _key('cap:applications');
      expect(
        find.descendant(of: tile, matching: find.text('no limit')),
        findsOneWidget,
      );
      expect(
        find.descendant(of: tile, matching: find.byType(NrRing)),
        findsNothing,
      );
      expect(
        find.descendant(of: _key('cap:emails'), matching: find.byType(NrRing)),
        findsOneWidget,
      );
      await _close(tester);
    });

    testWidgets('a limit that is not reported is not "no limit"', (
      tester,
    ) async {
      await _open(tester, _World()..caps = {});
      expect(find.text('no limit'), findsNothing);
      await _close(tester);
      // With an older server null stops real applications.
      await _open(tester, _World()..caps = {'applications': null});
      expect(find.text('no limit'), findsNothing);
      await _close(tester);
    });

    for (final at in ['/schedule', '/status']) {
      testWidgets('$at says so', (tester) async {
        final w = _World()
          ..caps = {'applications': null, 'emails': 50}
          ..extra = {'services_down': const {}};
        await _open(tester, w, at: at);
        expect(find.text('no limit'), findsOneWidget);
        await _close(tester);
      });
    }
  });

  for (final palette in NrPalette.values) {
    for (final mode in ThemeMode.values.skip(1)) {
      testWidgets('very long texts fit a small phone ($palette, $mode)', (
        tester,
      ) async {
        final word = 'Verylongwordwithoutanyspace' * 4;
        final long = '$word ${'and many more words ' * 12}';
        final w = _World()
          ..decisions = {
            'messages': [
              {
                ..._message('email', 1),
                'to': '$word@x.example',
                'subject': long,
              },
              {..._message('reply', 2), 'at': null, 'subject': null},
            ],
            'outage_jobs': [
              _outage(1),
              {..._outage(2, maybe: true), 'title': long, 'company': word},
              {..._outage(3), 'title': null, 'company': null, 'at': null},
            ],
          }
          ..review = [
            {
              ..._unconfirmed(
                5,
                mail: {..._receipt, 'subject': long, 'from': '$word@x.example'},
              ),
              'title': long,
              'company': word,
            },
          ]
          ..extra = {
            'disk_free_mb': 12,
            'services_down': {
              for (final name in const [
                'mail',
                'whatsapp',
                'browser',
                'naukri_search',
                'disk',
              ])
                name: {'since': '', 'reason': long, 'failures': 9},
            },
          };
        for (final (width, text) in const [(320.0, 2.0), (360.0, 1.3)]) {
          final size = Size(width, 640);
          Future<void> open(String at) => _open(
            tester,
            w,
            at: at,
            size: size,
            text: text,
            mode: mode,
            palette: palette,
          );
          await open('/decisions');
          await _tap(tester, _key('not-sent-email-1'));
          await _tap(tester, find.text('Go back'));
          await _tap(tester, _key('outage-retry-2'));
          await _tap(tester, find.text('Go back'));
          await _close(tester);
          await open('/jobs?stage=review');
          await _tap(tester, _key('receipt-look'));
          await _close(tester);
          await open('/jobs?stage=review&job_id=5');
          await _close(tester);
          await open('/');
          await _tap(tester, _key('home-receipt'));
          w.offline = {'not_this_mail'};
          await _tap(tester, _key('receipt-no'));
          expect(_key('receipt-again'), findsOneWidget);
          w.offline = {};
          await _close(tester);
          await open('/');
          await _tap(tester, _key('home-bell'));
          await _close(tester);
          await open('/settings/profile?section=limits');
          await _close(tester);
        }
      });
    }
  }
}
