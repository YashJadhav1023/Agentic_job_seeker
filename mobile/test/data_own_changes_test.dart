// What may be shown before the server answers, how it goes back, and Undo.
import 'dart:async';

import 'package:agentic_job_seeker/models/answers.dart';
import 'package:agentic_job_seeker/state/known.dart';
import 'package:agentic_job_seeker/state/own_changes.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'data_world.dart';

const _jobs = 'POST /api/v1/tools/list_jobs';
const _action = 'POST /api/v1/review/actions';
const _alerts = 'PUT /api/v1/naukri-alerts';
const _profile = 'PATCH /api/v1/profile';
const _about = 'setting:naukri_alerts';

http.Response _did(http.Request r) => jsonReply({
  'done': [1],
  'skipped': [],
});
Never _lost(http.Request _) =>
    throw http.ClientException('Connection reset by peer');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late DataWorld world;

  OwnChanges changes() => world.container.read(ownChangesProvider.notifier);
  OwnChangeStates states() => world.container.read(ownChangesProvider);
  UndoBar bar() => world.container.read(undoBarProvider.notifier);
  bool shown(bool server, {int order = 0}) =>
      states().shown(_about, server, order: order);

  Future<void> start() async {
    world = DataWorld();
    await world.connect();
    world
      ..watch(ownChangesProvider)
      ..watch(undoBarProvider);
  }

  setUp(start);
  tearDown(() => world.dispose());

  group('the guard', () {
    test('only what stays inside the app is shown early', () {
      expect(OwnChange.skipJob(1).early, ShownEarly.withUndo);
      expect(OwnChange.skipRequest(1).early, ShownEarly.withUndo);
      expect(OwnChange.dismissReply(1).early, ShownEarly.withUndo);
      expect(OwnChange.removeQuestion(1).early, ShownEarly.withUndo);
      expect(OwnChange.naukriAlerts(true).early, ShownEarly.atOnce);
      for (final rule in StandingAnswer.values) {
        expect(
          OwnChange.standingAnswer(
            rule,
            StandingValue.ask,
            from: StandingValue.yes,
          ).early,
          ShownEarly.atOnce,
        );
      }
      expect(OwnChange.answerQuestion(1, 'x').early, ShownEarly.asSaving);
    });

    test('refuses everything else, whatever it is called', () {
      final refused = <(String, String, Object?)>[
        (
          'POST',
          '/api/v1/tools/apply_to_jobs',
          {
            'job_ids': [1],
          },
        ),
        ('POST', '/api/v1/tools/autopilot_run', {'dry_run': false}),
        ('POST', '/api/v1/tools/autopilot_run', {'dry_run': true}),
        ('POST', '/api/v1/tools/autopilot_stop', {'stop': true}),
        ('POST', '/api/v1/tools/send_email', {'to': 'a@b.example'}),
        ('POST', '/api/v1/tools/send_hr_emails', <String, dynamic>{}),
        ('POST', '/api/v1/tools/whatsapp_send', <String, dynamic>{}),
        ('POST', '/api/v1/tools/login_platform', {'platform': 'naukri'}),
        ('POST', '/api/v1/tools/alarm_set', {'enabled': true}),
        ('POST', '/api/v1/tools/alarm_delete', {'id': 1}),
        ('POST', '/api/v1/tools/decide_message', {'id': 1, 'sent': true}),
        (
          'POST',
          '/api/v1/tools/attention_resolve',
          {'id': 1, 'status': 'done'},
        ),
        (
          'POST',
          '/api/v1/tools/attention_resolve',
          {'id': 1, 'status': 'skipped', 'value': '123456'},
        ),
        for (final action in ['mark_applied', 'not_applied', 'retry', 'undo'])
          (
            'POST',
            '/api/v1/review/actions',
            {
              'action': action,
              'job_ids': [1],
            },
          ),
        (
          'POST',
          '/api/v1/review/actions',
          {
            'action': 'skip',
            'job_ids': [1],
            'dry_run': false,
          },
        ),
        ('POST', '/api/v1/review/actions', null),
        ('PATCH', '/api/v1/profile', {'dry_run': false}),
        (
          'PATCH',
          '/api/v1/profile',
          {
            'answer_rules': {'other_job_offers': true},
            'dry_run': false,
          },
        ),
        (
          'PATCH',
          '/api/v1/profile',
          {
            'answer_rules': {'new_rule': true},
          },
        ),
        (
          'PATCH',
          '/api/v1/profile',
          {
            'answer_rules': {'other_job_offers': 'yes'},
          },
        ),
        ('PATCH', '/api/v1/profile', {'answer_rules': <String, dynamic>{}}),
        (
          'PUT',
          '/api/v1/profile',
          {
            'answer_rules': {'other_job_offers': true},
          },
        ),
        ('PUT', '/api/v1/naukri-alerts', {'enabled': 'yes'}),
        ('DELETE', '/api/v1/documents/degree', null),
        ('DELETE', '/api/v1/form-questions/all', null),
        ('POST', '/api/v1/email_replies/1/send', {'draft': 'x'}),
        ('GET', '/api/v1/review', null),
      ];
      for (final (method, path, body) in refused) {
        expect(
          () => shownEarly(method, path, body),
          throwsA(isA<NotShownEarly>()),
          reason: '$method $path $body',
        );
      }
    });

    test('a refused kind is never sent and never shown', () async {
      var sent = 0;
      final change = OwnChange(
        'POST',
        '/api/v1/tools/apply_to_jobs',
        about: 'job:1',
        value: 'applied',
        body: const {
          'job_ids': [1],
        },
        send: (_) async {
          sent++;
          return '';
        },
      );
      await expectLater(changes().apply(change), throwsA(isA<NotShownEarly>()));
      expect(
        () => changes().hold(change, text: 'Applied'),
        throwsA(isA<NotShownEarly>()),
      );
      // Something that goes away needs its time to undo.
      await expectLater(
        changes().apply(OwnChange.skipJob(1)),
        throwsA(isA<NotShownEarly>()),
      );
      expect(
        () => changes().hold(OwnChange.naukriAlerts(true), text: 'On'),
        throwsA(isA<NotShownEarly>()),
      );
      await settle();
      expect(sent, 0);
      expect(world.server.asked, isEmpty);
      expect(states().all, isEmpty);
    });
  });

  group('a switch', () {
    test('moves at once and stays when the server has it', () async {
      final gate = Completer<http.Response>();
      world.server.answers[_alerts] = (_) => gate.future;
      expect(shown(false), isFalse);
      final done = changes().apply(OwnChange.naukriAlerts(true));
      expect(shown(false), isTrue);
      gate.complete(jsonReply({'enabled': true}));
      expect((await done).step, ChangeStep.done);
      final after = states()[_about]!.confirmedAfter;
      expect(shown(false, order: after), isTrue, reason: 'an older answer');
      expect(shown(false, order: after + 1), isFalse, reason: 'a newer one');
    });

    test('goes back with the sentence of the server', () async {
      world.server.answers[_alerts] = (_) =>
          jsonReply({'detail': 'Link Gmail first.'}, 409);
      final result = await changes().apply(OwnChange.naukriAlerts(true));
      expect(result.step, ChangeStep.refused);
      expect(result.message, 'Link Gmail first.');
      expect(shown(false), isFalse);
      expect(states()[_about]!.failed, isTrue);
      changes().seen(_about);
      expect(states()[_about], isNull);
    });

    test(
      'without an answer it goes back, says so, and is asked again',
      () async {
        final keys = <String?>[];
        world.server.answers[_alerts] = (r) {
          keys.add(r.headers['Idempotency-Key']);
          return keys.length == 1 ? _lost(r) : jsonReply({'enabled': true});
        };
        final result = await changes().apply(OwnChange.naukriAlerts(true));
        expect(result.step, ChangeStep.notConfirmed);
        expect(shown(false), isFalse);
        expect(
          (await changes().apply(OwnChange.naukriAlerts(true))).step,
          ChangeStep.done,
        );
        expect(keys[1], keys[0], reason: 'the same intention');
      },
    );

    test('quick taps: one after the other, and the last one counts', () async {
      final gates = <Completer<http.Response>>[];
      world.server.answers[_alerts] = (_) {
        gates.add(Completer());
        return gates.last.future;
      };
      final first = changes().apply(OwnChange.naukriAlerts(true));
      await settle(); // It is on its way.
      final second = changes().apply(OwnChange.naukriAlerts(false));
      await settle();
      expect(shown(false), isFalse);
      expect(gates, hasLength(1), reason: 'the second one waits');
      gates[0].complete(jsonReply({}));
      await first;
      await settle();
      expect(shown(true), isFalse);
      gates[1].complete(jsonReply({}));
      await second;
      expect(world.server.bodies(_alerts), [
        {'enabled': true},
        {'enabled': false},
      ]);
      expect(states()[_about]!.step, ChangeStep.done);
      expect(shown(true), isFalse);
    });

    test('on and off again before anything left: nothing is sent', () async {
      final results = await Future.wait([
        changes().apply(OwnChange.naukriAlerts(true)),
        changes().apply(OwnChange.naukriAlerts(false)),
      ]);
      expect(results.last.step, ChangeStep.done);
      expect(world.server.asked, isEmpty);
      expect(shown(true), isFalse);
    });

    test(
      'three quick taps end where the first one went: nothing more is sent',
      () async {
        final gate = Completer<http.Response>();
        world.server.answers[_alerts] = (_) => gate.future;
        final all = [
          for (final on in [true, false, true])
            changes().apply(OwnChange.naukriAlerts(on)),
        ];
        gate.complete(jsonReply({}));
        final results = await Future.wait(all);
        expect(results.last.step, ChangeStep.done);
        expect(world.server.count(_alerts), 1);
        expect(shown(false), isTrue);
      },
    );

    test(
      'the first tap fails while the second waits: it is as before',
      () async {
        final gate = Completer<http.Response>();
        world.server.answers[_alerts] = (_) => gate.future;
        final first = changes().apply(OwnChange.naukriAlerts(true));
        await settle(); // It is on its way.
        final second = changes().apply(OwnChange.naukriAlerts(false));
        gate.complete(jsonReply({'detail': 'No.'}, 409));
        await first;
        expect((await second).step, ChangeStep.done);
        expect(world.server.count(_alerts), 1, reason: 'it was off already');
        expect(shown(false), isFalse);
      },
    );

    test('a standing answer can be switched back from the bar', () async {
      world.server.answers[_profile] = (_) => jsonReply({'saved': 'x'});
      await changes().apply(
        OwnChange.standingAnswer(
          StandingAnswer.otherPaidWork,
          StandingValue.no,
          from: StandingValue.open,
        ),
        undoText: 'Saved',
      );
      final offer = world.container.read(undoBarProvider)!;
      expect(offer.text, 'Saved');
      expect(offer.held, isFalse);
      expect(await bar().undo(), '');
      expect(world.server.bodies(_profile), [
        {
          'answer_rules': {'other_paid_work': false},
        },
        {
          'answer_rules': {'other_paid_work': null},
        },
      ]);
      expect(world.container.read(undoBarProvider), isNull);
    });
  });

  group('an answer to a question', () {
    test('says saving, and the question is still there', () async {
      final gate = Completer<http.Response>();
      world.server.answers['GET /api/v1/form-questions'] = (_) => jsonReply({
        'questions': [
          {'id': 5, 'question': 'Notice period?'},
        ],
      });
      world.server.answers['POST /api/v1/form-questions/answer'] = (_) =>
          gate.future;
      final list = world.watch(knownQuestionsProvider);
      await settle();
      final done = changes().apply(OwnChange.answerQuestion(5, '30 days'));
      await settle();
      expect(states().saving('question:5'), isTrue);
      expect(list.last.value, hasLength(1));
      world.server.answers['GET /api/v1/form-questions'] = (_) =>
          jsonReply({'questions': []});
      gate.complete(jsonReply({'saved': true}));
      await done;
      expect(states().saving('question:5', order: list.last.order), isTrue);
      await settle();
      expect(list.last.value, isEmpty);
      expect(states().saving('question:5', order: list.last.order), isFalse);
    });

    test('one that is too long stays here, with the sentence', () async {
      final result = await changes().apply(
        OwnChange.answerQuestion(5, 'x' * 201, limit: const AnswerLimit(200)),
      );
      expect(result.step, ChangeStep.refused);
      expect(result.message, startsWith('Your answer has 201 characters'));
      expect(world.server.count('POST /api/v1/form-questions/answer'), 0);
    });
  });

  group('held back with undo', () {
    setUp(() {
      world.server.answers[_action] = _did;
      world.server.answers[_jobs] = (_) => toolReply({
        'jobs': [row(1, 'Data Engineer'), row(2, 'Designer')],
        'total': 2,
      });
    });

    test(
      'the job is gone at once, nothing is sent, undo brings it back',
      () async {
        final list = world.watch(knownJobsProvider(firstJobsFilter));
        await settle();
        changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
        await settle();
        expect((list.last.value!['jobs'] as List).single['id'], 2);
        expect(list.last.value!['total'], 1);
        expect(world.container.read(undoBarProvider)!.held, isTrue);
        expect(await bar().undo(), '');
        await settle();
        expect(list.last.value!['jobs'], hasLength(2));
        bar().close();
        await settle();
        expect(world.server.count(_action), 0);
      },
    );

    test('closing the bar sends it, once', () async {
      changes()
        ..hold(OwnChange.skipJob(1), text: 'Job skipped')
        ..hold(OwnChange.skipJob(1), text: 'Job skipped');
      bar()
        ..close()
        ..close();
      await bar().undo();
      await settle();
      expect(world.server.bodies(_action), [
        {
          'action': 'skip',
          'job_ids': [1],
        },
      ]);
      expect(states()['job:1']!.step, ChangeStep.done);
    });

    testWidgets('the time is over by itself, or never when it stays', (
      tester,
    ) async {
      changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
      await tester.pump(const Duration(seconds: 5));
      expect(world.server.count(_action), 0);
      await tester.pump(const Duration(seconds: 2));
      expect(world.server.count(_action), 1);
      changes().hold(OwnChange.skipJob(2), text: 'Job skipped', stays: true);
      await tester.pump(const Duration(minutes: 5));
      expect(world.server.count(_action), 1);
      bar().close();
      await tester.pump();
      expect(world.server.count(_action), 2);
    });

    test('a new bar sends the one before', () async {
      changes()
        ..hold(OwnChange.skipJob(1), text: 'Job skipped')
        ..hold(OwnChange.skipJob(2), text: 'Job skipped');
      await settle();
      expect(world.server.bodies(_action).single['job_ids'], [1]);
      await bar().undo();
      await settle();
      expect(world.server.count(_action), 1);
    });

    test('a refused skip brings the job back with the reason', () async {
      world.server.answers[_action] = (_) => jsonReply({
        'done': [],
        'skipped': [
          {'job_id': 1, 'reason': 'It is being applied to right now.'},
        ],
      });
      final list = world.watch(knownJobsProvider(firstJobsFilter));
      await settle();
      changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
      bar().close();
      await settle();
      expect(list.last.value!['jobs'], hasLength(2));
      expect(states()['job:1']!.message, 'It is being applied to right now.');
    });

    test('a lost answer brings it back as not confirmed', () async {
      world.server.answers[_action] = _lost;
      changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
      bar().close();
      await settle();
      expect(states()['job:1']!.step, ChangeStep.notConfirmed);
      expect(states()['job:1']!.message, contains('may or may not'));
    });

    test(
      'a list that was asked before the skip does not bring it back',
      () async {
        final answers = <Completer<http.Response>>[];
        world.server.answers[_jobs] = (_) {
          answers.add(Completer());
          return answers.last.future;
        };
        final both = toolReply({
          'jobs': [row(1, 'Data Engineer'), row(2, 'Designer')],
          'total': 2,
        });
        final list = world.watch(knownJobsProvider(firstJobsFilter));
        await settle();
        answers[0].complete(both);
        await settle();
        world.container.invalidate(jobsProvider);
        await settle(); // Asked again: this one will be old.
        changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
        bar().close();
        await settle();
        expect(states()['job:1']!.step, ChangeStep.done);
        answers[1].complete(both);
        await settle();
        expect((list.last.value!['jobs'] as List), hasLength(1));
        answers[2].complete(
          toolReply({
            'jobs': [row(2, 'Designer')],
            'total': 1,
          }),
        );
        await settle();
        expect(list.last.value!['total'], 1, reason: 'not counted twice');
      },
    );

    test('the app goes to the background: it is sent, not lost', () async {
      changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
      changes().didChangeAppLifecycleState(AppLifecycleState.inactive);
      await settle();
      expect(world.server.count(_action), 0, reason: 'only a pulled shade');
      changes().didChangeAppLifecycleState(AppLifecycleState.hidden);
      changes().didChangeAppLifecycleState(AppLifecycleState.paused);
      await settle();
      expect(world.server.count(_action), 1);
    });

    test(
      'the app is closed: nothing is sent and the job is still there',
      () async {
        changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
        world.dispose();
        await settle();
        expect(world.server.count(_action), 0);
        await start();
      },
    );

    test('another server never gets it', () async {
      changes().hold(OwnChange.skipJob(1), text: 'Job skipped');
      await world.container.read(settingsProvider.notifier).save(secondServer);
      await settle();
      expect(world.container.read(undoBarProvider), isNull);
      bar().close();
      await settle();
      expect(world.server.count(_action), 0);
      expect(states().all, isEmpty);
    });
  });

  group('"it was sent" and back', () {
    test('is shown only when the server has it, then undone there', () async {
      final gate = Completer<http.Response>();
      world.server.answers[_action] = (_) => gate.future;
      final done = changes().answerSent(1, sent: true, taskId: 9);
      await settle();
      expect(world.container.read(undoBarProvider), isNull);
      expect(states().all, isEmpty, reason: 'nothing is shown early');
      gate.complete(_did(world.server.asked.first));
      await done;
      expect(
        world.container.read(undoBarProvider)!.text,
        'You marked it as applied',
      );
      world.server.answers[_action] = _did;
      expect(await bar().undo(), '');
      expect(world.server.bodies(_action), [
        {
          'action': 'mark_applied',
          'job_ids': [1],
          'task_ids': {'1': 9},
        },
        {
          'action': 'undo',
          'job_ids': [1],
        },
      ]);
    });

    test('a refusal offers no undo; a refused undo says why', () async {
      world.server.answers[_action] = (_) => jsonReply({
        'done': [],
        'skipped': [
          {'job_id': 1, 'reason': 'Look at the latest try first.'},
        ],
      });
      final result = await changes().answerSent(1, sent: false, taskId: 9);
      expect(result.why, 'Look at the latest try first.');
      expect(world.container.read(undoBarProvider), isNull);

      world.server.answers[_action] = _did;
      await changes().answerSent(1, sent: false, taskId: 9);
      world.server.answers[_action] = _lost;
      final two = [bar().undo(), bar().undo()]; // A double tap.
      expect(await two[1], '');
      expect(await two[0], contains('may or may not'));
      final offer = world.container.read(undoBarProvider)!;
      expect(offer.problem, contains('may or may not'));
      expect(world.server.count(_action), 3);
      bar().close();
    });

    test('a lost answer is an error for the page, not "marked"', () async {
      world.server.answers[_action] = _lost;
      await expectLater(
        changes().answerSent(1, sent: true),
        throwsA(isA<Exception>()),
      );
      expect(world.container.read(undoBarProvider), isNull);
    });
  });
}
