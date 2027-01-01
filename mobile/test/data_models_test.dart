// Reads the new fields of the server. `server_answers.json` was written by the
// server's own code from invented jobs and an invented profile.
import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/models/answers.dart';
import 'package:agentic_job_seeker/models/job_fields.dart';
import 'package:agentic_job_seeker/models/task_words.dart';
import 'package:flutter_test/flutter_test.dart';

final _answers = jsonDecode(
  File('test/fixtures/server_answers.json').readAsStringSync(),
) as Map<String, dynamic>;
Map<String, dynamic> _body(String name) =>
    (_answers[name]['body'] as Map).cast<String, dynamic>();
Map<String, dynamic> _job(String name) =>
    (_body(name)['result']['jobs'] as List).single as Map<String, dynamic>;

void main() {
  group('a job from an older server', () {
    final old = <String, dynamic>{
      'id': 4,
      'title': 'Data Engineer',
      'status': 'scored',
    };

    test('has none of the new fields and nothing breaks', () {
      expect(WaitingFor.of(old), isNull);
      expect(AnswerToUndo.of(old), isNull);
      expect(StopNote.of(old), isNull);
      expect(OfferedReceipt.of(old), isNull);
      final retry = RetryState.of(old);
      expect(retry.known, isFalse);
      expect(retry.offer, isTrue);
      expect(jobIdOf(old), 4);
      expect(jobIdOf({'job_id': '7', 'id': 1}), 7);
      expect(jobIdOf({}), isNull);
    });

    test('fields in another form are as if they were not there', () {
      for (final odd in <Object?>[null, 3, 'text', <Object>[], true]) {
        final job = <String, dynamic>{
          'waiting_for': odd,
          'retry': odd,
          'undo': odd,
          'stopped': odd,
          'maybe_receipt': odd,
          'need': 'check_sent',
        };
        expect(WaitingFor.of(job), isNull);
        expect(AnswerToUndo.of(job), isNull);
        expect(StopNote.of(job), isNull);
        expect(OfferedReceipt.of(job), isNull);
        expect(RetryState.of(job).known, isFalse);
      }
    });
  });

  group('waiting_for', () {
    test('every kind of the server is known, and who has to act', () {
      const owner = {
        'your_sign_in',
        'your_check',
        'your_code',
        'your_answer',
        'your_choice',
      };
      for (final kind in const [
        'your_sign_in', 'your_check', 'your_code', 'your_answer', //
        'your_choice', 'queue', 'other_job', 'starting', 'pause',
      ]) {
        final waits = WaitingFor.of({
          'waiting_for': {'kind': kind, 'text': 'Waits.', 'position': 2},
        })!;
        expect(waits.kind, isNot(WaitKind.other), reason: kind);
        expect(waits.kind.needsOwner, owner.contains(kind), reason: kind);
        expect(waits.position, 2);
      }
    });

    test('a kind of a newer server keeps its text', () {
      final waits = WaitingFor.of({
        'waiting_for': {'kind': 'moon', 'text': 'Waits for the moon.'},
      })!;
      expect(waits.kind, WaitKind.other);
      expect(waits.kind.needsOwner, isFalse);
      expect(waits.text, 'Waits for the moon.');
    });
  });

  group('retry', () {
    test('the button is there only when it is possible', () {
      RetryState of(Map<String, dynamic> retry) =>
          RetryState.of({'retry': retry});
      expect(
        of({'automatic': true, 'possible': true, 'text': 'Soon.'}).offer,
        isTrue,
      );
      final no = of({'automatic': false, 'possible': false, 'text': 'Why.'});
      expect(no.offer, isFalse);
      expect(no.text, 'Why.');
      expect(no.known, isTrue);
      // Missing is not yes.
      expect(of({'text': 'Hm.'}).offer, isFalse);
    });

    test('blocked without an end: no button, only the reason', () {
      final state = RetryState.of({
        'retry_blocked_reason': 'Only for people in Norway.',
        'retry': {'possible': true},
      });
      expect(state.offer, isFalse);
      expect(state.after, isNull);
      expect(state.text, 'Only for people in Norway.');
    });

    test('blocked until a time: the button comes back after it', () {
      final job = {
        'retry_blocked_reason': 'This site is paused.',
        'retry_after': '2027-01-01T09:00:00+00:00',
      };
      final end = DateTime.utc(2027, 1, 1, 9);
      expect(
        RetryState.of(job, now: end.subtract(const Duration(minutes: 1))).offer,
        isFalse,
      );
      expect(RetryState.of(job, now: end).offer, isTrue);
    });
  });

  group('stopped', () {
    Map<String, dynamic> job(Map<String, dynamic> note) => {'stopped': note};

    test('the options stay in the order of the server', () {
      final note = StopNote.of(
        job({
          'answered': 2,
          'answers_kept': false,
          'site_words': 'Pick a street from the list',
          'what': 'The form did not take the address.',
          'sent': 'maybe',
          'options': ['open_on_phone', 'sent', 'dance', 'not_sent'],
          'retry_blocked': '',
        }),
      )!;
      expect(note.options, [
        StopOption.openOnPhone,
        StopOption.sent,
        StopOption.notSent,
      ]);
      expect(note.surelyNotSent, isFalse);
      expect(note.answersKept, isFalse);
      expect(note.siteWords, 'Pick a street from the list');
      expect(
        RetryState.of(
          job({
            'options': ['open_on_phone'],
            'retry_blocked': 'No.',
          }),
        ).offer,
        isFalse,
      );
    });

    test('only a clear "no" means that nothing was sent', () {
      expect(StopNote.of(job({'sent': 'no'}))!.surelyNotSent, isTrue);
      for (final said in [null, '', 'maybe', 'yes', false]) {
        expect(StopNote.of(job({'sent': said}))!.surelyNotSent, isFalse);
      }
    });

    test('opens the best address and never something else than a web page', () {
      expect(
        pageOnPhone({
          'handoff_url': '',
          'apply_url': 'https://a.example/1',
          'url': 'https://b.example/2',
        }),
        'https://a.example/1',
      );
      expect(pageOnPhone({'apply_url': 'intent://x', 'url': null}), '');
    });
  });

  group('undo and receipts, as the server writes them', () {
    test('an answer can be taken back, and after that there is no button', () {
      final undo = AnswerToUndo.of(_job('job_marked'))!;
      expect(undo.answer, OwnerAnswer.applied);
      expect(undo.label, 'Undo "applied"');
      expect(undo.at, isNotNull);
      expect(AnswerToUndo.of(_job('job_undone')), isNull);
    });

    test('a mail that fits two jobs names the other one', () {
      final items = (_body('review')['items'] as List)
          .cast<Map<String, dynamic>>();
      final mail = items.map(OfferedReceipt.of).nonNulls.single;
      expect(mail.from, 'jobs@globex.com');
      expect(mail.also.single.name, 'Office Manager at Globex');
      expect(
        mail.alsoText,
        'It could also be for Office Manager at Globex. Say yes only if you are sure.',
      );
    });

    test('three other jobs read as one sentence', () {
      final mail = OfferedReceipt.of({
        'need': 'check_sent',
        'maybe_receipt': {
          'from': 'x@y.example',
          'also': [
            {'job_id': 1, 'title': 'A', 'company': 'B'},
            {'job_id': 2, 'title': 'C', 'company': ''},
            {'job_id': 3, 'title': 'D', 'company': 'E'},
            {'job_id': 4},
          ],
        },
      })!;
      expect(mail.alsoText, contains('A at B, C or D at E.'));
    });

    test('a refusal keeps the reason as written', () {
      final no = ReviewResult.of(_body('undo_again'));
      expect(no.allDone, isFalse);
      expect(no.why, 'There is no answer of yours to take back for this job.');
      expect(ReviewResult.of(_body('undo')).done, [1]);
      expect(ReviewResult.of(null).done, isEmpty);
    });
  });

  group('the result of a task', () {
    test('shows the reason of the server, else a sentence for the code', () {
      expect(
        TaskOutcome.of({
          'reason_code': 'site_refused',
          'reason': 'They said no.',
        }).reason,
        'They said no.',
      );
      for (final code in const [
        'site_refused', 'job_site', 'apply_unclear', 'signup_in_progress', //
        'owner_hold', 'platform_pause', 'limit_check_busy',
        'posting_mismatch', 'ambiguous_posting', 'unverified_redirect',
        'unsupported_control', 'step_stuck', 'account_required',
      ]) {
        final said = TaskOutcome.of({'reason_code': code}).reason;
        expect(said, endsWith('.'), reason: code);
        expect(said, isNot(contains('_')), reason: code);
      }
      expect(TaskOutcome.of({'reason_code': 'new_one'}).reason, '');
    });

    test('nothing is called sent without proof', () {
      expect(TaskOutcome.of({}).provenSent, isFalse);
      expect(TaskOutcome.of({}).surelyNotSent, isFalse);
      expect(TaskOutcome.of({'status': 'applied'}).provenSent, isFalse);
      expect(TaskOutcome.of({'submission_confirmed': true}).provenSent, isTrue);
      expect(
        TaskOutcome.of({'submission_attempted': false}).surelyNotSent,
        isTrue,
      );
    });

    test('missing fields keep what the list on the page showed', () {
      final missing = TaskOutcome.of({
        'missing_fields': [
          {
            'label': 'Street',
            'kind': 'select',
            'options': ['Main', '', null, 'Side'],
          },
          {'group': 'Address'},
          {'kind': 'text'},
          'x',
        ],
        'resume_action': 'upload_later',
      });
      expect(missing.missing.map((f) => f.label), ['Street', 'Address']);
      expect(missing.missing.first.options, ['Main', 'Side']);
      expect(missing.resumeComesLater, isTrue);
    });

    test('new stages have words; only "filling" promises nothing was sent', () {
      expect(taskStageLabel('sign_in'), 'Signing in or creating the account');
      expect(taskStageLabel('filling'), 'Filling the form');
      expect(taskStageLabel('later'), 'Working on the application');
      expect(nothingSentYet('filling'), isTrue);
      expect(nothingSentYet('confirmation'), isFalse);
      expect(nothingSentYet('apply_click'), isFalse);
    });
  });

  group('answers', () {
    test('sources are all listed, also with 0', () {
      final sources = AnswerSources.of(_body('sources'));
      expect(sources.days, 7);
      expect(sources.shares.map((s) => s.source), AnswerSource.values);
      final some = AnswerSources.of({
        'total': 3,
        'sources': [
          {'source': 'ai', 'count': 1, 'percent': 33.3},
          {'source': 'stars', 'count': 2, 'percent': 66.7},
        ],
        'asked_most': [
          {'topic': 'notice_period', 'count': 4},
        ],
      });
      expect(some.shares.single.percent, 33.3);
      expect(some.askedMost.single.topic, 'Notice period');
      expect(AnswerSource.of(''), isNull);
      expect(AnswerSource.of('saved_answer')!.label, 'Your saved answers');
    });

    test('the sentence about a long answer is the one of the server', () {
      const limit = AnswerLimit();
      expect(limit.problem('  ${'é' * 1001}  '), _body('too_long')['detail']);
      expect(limit.problem('${' ' * 50}${'x' * 1000}'), isNull);
      expect(limit.left('abc'), 997);
      expect(AnswerLimit.of({'max_chars': 200}).max, 200);
      expect(AnswerLimit.of({'max_chars': null}).max, 1000);
      expect(AnswerLimit.of({'max_chars': 0}).max, 1000);
      // One sign, two code units.
      expect(const AnswerLimit(1).problem('😀'), isNull);
    });

    test('standing answers: yes, no, ask me, and a server without them', () {
      final rules = StandingAnswers.of(_body('profile'));
      expect(rules.supported, isTrue);
      expect(rules[StandingAnswer.salaryWithoutCurrency], StandingValue.yes);
      expect(rules[StandingAnswer.otherPaidWork], StandingValue.no);
      expect(rules[StandingAnswer.otherOffers], StandingValue.ask);
      final old = StandingAnswers.of({
        'profile': {'applicant': {}},
      });
      expect(old.supported, isFalse);
      expect(old[StandingAnswer.otherOffers], StandingValue.open);
      expect(StandingAnswer.values, hasLength(10));
    });

    test('the title filter says what it leaves out', () {
      expect(TitleFilter.of({}), isNull);
      expect(TitleFilter.of(_body('profile'))!.own, isFalse);
      final own = TitleFilter.of({
        'title_filter': {
          'include': 'cloud',
          'exclude': '',
          'source': 'own',
          'left_out': ['Data Engineer'],
        },
      })!;
      expect(own.own, isTrue);
      expect(own.leftOut, ['Data Engineer']);
    });
  });

  group('guided questions', () {
    final guided = GuidedQuestions.of(_body('guided'));
    GuidedQuestion of(
      GuidedType type, {
      num? min,
      num? max,
      bool whole = false,
    }) => GuidedQuestion(
      key: 'k',
      group: 'g',
      type: type,
      question: 'q',
      min: min,
      max: max,
      whole: whole,
    );

    test('every question of the server can be read', () {
      expect(guided.done, isFalse);
      expect(
        guided.questions,
        hasLength((_body('guided')['questions'] as List).length),
      );
      expect(
        guided.questions.map((q) => q.type).toSet(),
        containsAll([
          GuidedType.text,
          GuidedType.choice,
          GuidedType.number,
          GuidedType.yesNo,
          GuidedType.list,
        ]),
      );
      final mode = guided.questions.firstWhere((q) => q.key == 'work_mode');
      expect(mode.options.map((o) => o.value), [
        'any',
        'remote',
        'hybrid',
        'onsite',
      ]);
      expect(mode.encode('remote'), 'remote');
    });

    test('the server knows each of the ten standing answers', () {
      final rules = _body('profile')['profile']['answer_rules'] as Map;
      for (final rule in StandingAnswer.values) {
        expect(rules, contains(rule.id));
      }
    });

    test('a type of a newer server is left out', () {
      final some = GuidedQuestions.of({
        'questions': [
          {'key': 'a', 'type': 'map', 'question': 'Where?'},
          {'key': 'b', 'type': 'text', 'question': 'Who?'},
          {'type': 'text', 'question': 'No key'},
        ],
        'done': true,
      });
      expect(some.questions.single.key, 'b');
      expect(some.done, isTrue);
    });

    test('each type gives the form the server wants', () {
      expect(of(GuidedType.text).encode(' Oslo '), 'Oslo');
      expect(of(GuidedType.number).encode('1,200'), 1200);
      expect(of(GuidedType.number).encode('2.5'), 2.5);
      expect(of(GuidedType.yesNo).encode(true), 'yes');
      expect(of(GuidedType.yesNoAsk).encode('ask'), 'ask');
      expect(of(GuidedType.list).encode(['English - fluent', ' ']), [
        'English - fluent',
      ]);
      expect(
        of(GuidedType.money)
            .encode(const GuidedMoney(amount: ' 1200000 ', currency: 'inr')),
        {'amount': '1200000', 'currency': 'INR', 'period': 'year', 'basis': ''},
      );
    });

    test('a wrong form is a sentence, before anything is sent', () {
      void wrong(GuidedQuestion q, Object answer) => expect(
        () => q.encode(answer),
        throwsA(
          isA<FormatException>().having(
            (e) => e.message,
            'message',
            endsWith('.'),
          ),
        ),
      );
      wrong(of(GuidedType.text), '  ');
      wrong(of(GuidedType.number), 'two');
      wrong(of(GuidedType.number, whole: true), 2.5);
      wrong(of(GuidedType.number, min: 0, max: 50), 51);
      wrong(of(GuidedType.yesNo), 'ask');
      wrong(of(GuidedType.choice), 'anything');
      wrong(of(GuidedType.money), '12');
      wrong(of(GuidedType.list), <String>[]);
    });

    test('the preview keeps the answers it was made from', () {
      final answers = <String, Object>{'willing_to_travel_percent': 3};
      final preview = GuidedPreview.of(_body('guided_preview'), answers);
      answers['willing_to_travel_percent'] = 90;
      expect(preview.answers, {'willing_to_travel_percent': 3});
      expect(preview.changes.single.line, 'Willing to travel: 3%');
      expect(preview.review, hasLength(32));
      expect(preview.masterPrompt, startsWith('## Location'));
    });
  });
}
