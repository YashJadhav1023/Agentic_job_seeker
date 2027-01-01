// One intention, one id: double taps, lost answers, and the app closed in the
// middle. Also the new calls.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/api/tap_memory.dart';
import 'package:agentic_job_seeker/models/answers.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _answers = jsonDecode(
  File('test/fixtures/server_answers.json').readAsStringSync(),
) as Map<String, dynamic>;

http.Response _json(Object? body, [int status = 200]) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
http.Response _recorded(String name) =>
    _json(_answers[name]['body'], _answers[name]['status'] as int);

ApiClient _api(
  Future<http.Response> Function(http.Request r) handler, {
  TapMemory? taps,
}) => ApiClient(
  baseUrl: 'https://jobs.example.com',
  token: 'x' * 40,
  httpClient: MockClient(handler),
  taps: taps,
);

String? _key(http.BaseRequest r) => r.headers['Idempotency-Key'];
Never _lost() => throw http.ClientException('Connection reset by peer');

Future<ApiException> _error(Future<Object?> Function() call) async {
  try {
    await call();
  } on ApiException catch (e) {
    return e;
  }
  fail('It should have failed.');
}

class _Notes implements TapMemory {
  Map<String, OpenTap> kept = {};
  @override
  Map<String, OpenTap> load() => {...kept};
  @override
  void save(Map<String, OpenTap> taps) => kept = {...taps};
}

void main() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('nr_taps_test'));
  tearDown(() => dir.deleteSync(recursive: true));

  group('one intention, one id', () {
    test('a double tap is one request with one answer', () async {
      final gate = Completer<void>();
      final keys = <String?>[];
      final api = _api((r) async {
        keys.add(_key(r));
        await gate.future;
        return _json({
          'tool': 'apply_to_jobs',
          'is_error': false,
          'result': {'run_id': 'r1'},
        });
      });
      final args = {
        'job_ids': [5],
        'dry_run': false,
      };
      final first = api.call('apply_to_jobs', args);
      final second = api.call('apply_to_jobs', args);
      // Another job is another intention.
      final other = api.call('apply_to_jobs', {
        'job_ids': [6],
        'dry_run': false,
      });
      await Future<void>.delayed(Duration.zero);
      gate.complete();
      expect((await first).runId, 'r1');
      expect((await second).runId, 'r1');
      await other;
      expect(keys, hasLength(2));
      expect(keys.toSet(), hasLength(2));
      // After the clear answer a new tap is a new intention.
      await api.call('apply_to_jobs', args);
      expect(keys, hasLength(3));
      expect(keys.toSet(), hasLength(3));
    });

    test('a double tap on something that fails tells both', () async {
      var n = 0;
      final api = _api((r) async {
        n++;
        await Future<void>.delayed(Duration.zero);
        return _json({'detail': 'No.'}, 422);
      });
      final both = await Future.wait([
        _error(() => api.reviewAction('skip', [1])),
        _error(() => api.reviewAction('skip', [1])),
      ]);
      expect(both.map((e) => e.message), ['No.', 'No.']);
      expect(n, 1);
    });

    test(
      'a lost answer keeps the id and is never repeated by itself',
      () async {
        final keys = <String?>[];
        var lose = true;
        final api = _api((r) async {
          keys.add(_key(r));
          if (lose) _lost();
          return _json({'done': [], 'skipped': []});
        });
        final e = await _error(() => api.reviewAction('retry', [1]));
        expect(e.maybeDone, isTrue);
        expect(keys, hasLength(1));
        lose = false;
        await api.reviewAction('retry', [1]);
        expect(keys[1], keys[0]);
        await api.reviewAction('retry', [1]);
        expect(keys[2], isNot(keys[0]));
      },
    );

    test('a request that never left gets a new id', () async {
      final keys = <String?>[];
      final api = _api((r) async {
        keys.add(_key(r));
        throw http.ClientException('Connection refused');
      });
      final e = await _error(() => api.reviewAction('retry', [1]));
      expect(e.maybeDone, isFalse);
      await _error(() => api.reviewAction('retry', [1]));
      expect(keys.toSet(), hasLength(2));
    });

    test(
      'a broken answer between phone and server says so, and keeps the id',
      () async {
        final keys = <String?>[];
        final replies = [
          http.Response('<html>Bad gateway</html>', 502),
          http.Response('Internal Server Error', 500),
          http.Response(
            jsonEncode({
              'detail':
                  'This is still being done. Its result appears in a moment.',
            }),
            503,
            headers: {'retry-after': '5'},
          ),
        ];
        final api = _api((r) async {
          keys.add(_key(r));
          return replies.removeAt(0);
        });
        for (var i = 0; i < 2; i++) {
          final e = await _error(() => api.reviewAction('retry', [1]));
          expect(e.maybeDone, isTrue);
          expect(e.message, contains('may or may not have been done'));
        }
        final busy = await _error(() => api.reviewAction('retry', [1]));
        expect(busy.maybeDone, isTrue);
        expect(busy.message, startsWith('This is still being done'));
        expect(keys.toSet(), hasLength(1));
      },
    );

    test('a server that says what went wrong is believed', () async {
      final api = _api(
        (r) async => _json({'detail': 'Could not write the text.'}, 502),
      );
      final e = await _error(() => api.generateMasterPrompt());
      expect(e.maybeDone, isFalse);
      expect(e.message, 'Could not write the text.');
    });

    test('reading again is no change', () async {
      final api = _api((r) async => http.Response('oops', 500));
      expect((await _error(api.review)).maybeDone, isFalse);
    });

    test('everything that changes something carries an id', () async {
      final without = <String>[];
      final api = _api((r) async {
        if (r.method != 'GET' && (_key(r)?.length ?? 0) != 32) {
          without.add('${r.method} ${r.url.path}');
        }
        return _json({'tool': 't', 'result': {}, 'saved': true});
      });
      await api.saveProfile('a: 1', version: 'v');
      await api.saveProfileJson({'a': 1});
      await api.patchProfile({'a': 1});
      await api.uploadResume([1, 2], 'a.pdf');
      await api.uploadDocument('degree', [1], 'b.pdf');
      await api.deleteDocument('degree');
      await api.uploadWhatsappNumbers([1], 'n.csv', company: 'Globex');
      await api.call('apply_to_jobs', {
        'job_ids': [1],
      });
      await api.setSecret('llm', 's');
      await api.linkGmail('me@example.com', 'app pass');
      await api.sendRecruiterReply(
        1,
        draft: 'x',
        attachResume: false,
        expectedRecipient: 'hr@example.com',
      );
      await api.undoAnswers([1]);
      await api.createAccountHere(3);
      expect(without, isEmpty);
    });
  });

  group('the app closed in the middle', () {
    test('the same tap after a restart is a repeat for the server', () async {
      final file = File('${dir.path}/deep/taps.json');
      final keys = <String?>[];
      final never = Completer<http.Response>();
      final before = _api((r) {
        keys.add(_key(r));
        return never.future; // Android ends the app here.
      }, taps: FileTapMemory(file));
      unawaited(
        before.call('apply_to_jobs', {
          'job_ids': [5],
        }),
      );
      await Future<void>.delayed(Duration.zero);
      expect(file.existsSync(), isTrue);

      final after = _api((r) async {
        keys.add(_key(r));
        return _json({'tool': 'apply_to_jobs', 'result': {}});
      }, taps: FileTapMemory(file));
      await after.call('apply_to_jobs', {
        'job_ids': [5],
      });
      expect(keys[1], keys[0]);
      expect(file.existsSync(), isFalse, reason: 'the answer is known now');
      await after.call('apply_to_jobs', {
        'job_ids': [5],
      });
      expect(keys[2], isNot(keys[0]));
    });

    test('nothing that was typed is written down', () async {
      final file = File('${dir.path}/taps.json');
      final api = _api((r) async => _lost(), taps: FileTapMemory(file));
      await _error(() => api.setSecret('llm_api_key', 'sk-secret'));
      await _error(() => api.linkGmail('me@example.com', 'app pass'));
      await _error(
        () => api.call('attention_resolve', {'id': 1, 'value': '123456'}),
      );
      expect(file.existsSync(), isFalse, reason: 'not even a mark of a code');
      await _error(
        () => api.saveReplyDraft(4, 'Dear Asha, thank you for writing.'),
      );
      final text = file.readAsStringSync();
      expect(text, isNot(contains('Asha')));
      expect(text, isNot(contains('replies')));
    });

    test('a broken or old file is no problem', () async {
      final file = File('${dir.path}/taps.json');
      for (final text in ['', '{', '[1]', '{"a": "b"}', '{"a": [1, 2]}']) {
        file.writeAsStringSync(text);
        final api = _api(
          (r) async => _json({'done': []}),
          taps: FileTapMemory(file),
        );
        await api.reviewAction('skip', [1]);
      }
      // An id from long ago is not the one of this tap.
      final notes = _Notes();
      final keys = <String?>[];
      Future<http.Response> lost(http.Request r) async {
        keys.add(_key(r));
        _lost();
      }

      await _error(() => _api(lost, taps: notes).reviewAction('skip', [1]));
      notes.kept = {
        for (final e in notes.kept.entries)
          e.key: (
            e.value.$1,
            DateTime.now().subtract(const Duration(minutes: 11)),
          ),
      };
      await _error(() => _api(lost, taps: notes).reviewAction('skip', [1]));
      expect(keys[1], isNot(keys[0]));
    });

    test('the mark of a text is the same after a restart', () {
      expect(digestOf('POST /x'), digestOf('POST /x'));
      expect(digestOf('POST /x'), isNot(digestOf('POST /y')));
      final marks = {for (var i = 0; i < 20000; i++) digestOf('job $i')};
      expect(marks, hasLength(20000));
    });
  });

  group('new calls', () {
    test(
      'an older server has no answer sources and no guided questions',
      () async {
        final api = _api((r) async => _json({'detail': 'Not Found'}, 404));
        expect(await api.answerSources(), isNull);
        expect(await api.guidedQuestions(), isNull);
        // Any other error is an error, not "the server cannot do it".
        final down = _api((r) async => _json({'detail': 'boom'}, 500));
        expect((await _error(down.guidedQuestions)).message, 'boom');
      },
    );

    test('answer sources ask for 1 to 30 days', () async {
      final days = <String?>[];
      final api = _api((r) async {
        days.add(r.url.queryParameters['days']);
        return _recorded('sources');
      });
      await api.answerSources(days: 7);
      await api.answerSources(days: 400);
      await api.answerSources(days: 0);
      expect(days, ['7', '30', '1']);
    });

    test(
      'guided answers: preview, save what was shown, and a change in between',
      () async {
        final sent = <Map<String, dynamic>>[];
        var changed = true;
        final api = _api((r) async {
          if (r.method == 'GET') return _recorded('guided');
          sent.add(jsonDecode(r.body) as Map<String, dynamic>);
          if (r.url.path.endsWith('/preview')) {
            return _recorded('guided_preview');
          }
          return _recorded(changed ? 'guided_wrong_review' : 'guided_save');
        });
        final preview = await api.previewGuidedAnswers({
          'willing_to_travel_percent': 3,
        });
        final e = await _error(() => api.saveGuidedAnswers(preview));
        expect(e.status, 409);
        expect(e.message, contains('Look at the changes again'));
        changed = false;
        final left = await api.saveGuidedAnswers(preview);
        expect(
          left.questions.map((q) => q.key),
          isNot(contains('willing_to_travel_percent')),
        );
        expect(sent.last, {
          'answers': {'willing_to_travel_percent': 3},
          'review': preview.review,
        });
      },
    );

    test('a value that does not fit comes with the sentence', () async {
      final api = _api((r) async => _recorded('guided_bad'));
      final e = await _error(() => api.previewGuidedAnswers({'city': 1}));
      expect(e.status, 422);
      expect(e.message, startsWith('Enter a short text for'));
      final long = _api((r) async => _recorded('too_long'));
      expect(
        (await _error(() => long.answerQuestion(5, 'x'))).message,
        startsWith('Your answer has 1001 characters'),
      );
    });

    test('a standing answer goes alone, and "ask me" is null', () async {
      final bodies = <String>[];
      final api = _api((r) async {
        bodies.add('${r.method} ${r.body}');
        return _recorded('patch_rules');
      });
      await api.saveStandingAnswer(
        StandingAnswer.salaryWithoutCurrency,
        StandingValue.yes,
      );
      await api.saveStandingAnswer(
        StandingAnswer.otherOffers,
        StandingValue.ask,
      );
      expect(bodies, [
        'PATCH {"answer_rules":{"salary_without_currency":true}}',
        'PATCH {"answer_rules":{"other_job_offers":null}}',
      ]);
    });

    test('undo asks the server and shows its reason', () async {
      final bodies = <Object?>[];
      final replies = ['undo', 'undo_again'];
      final api = _api((r) async {
        bodies.add(jsonDecode(r.body));
        return _recorded(replies.removeAt(0));
      });
      expect((await api.undoAnswers([1])).allDone, isTrue);
      expect((await api.undoAnswers([1])).why, contains('no answer of yours'));
      expect(bodies.first, {
        'action': 'undo',
        'job_ids': [1],
      });
    });

    test('one job by its id', () async {
      final api = _api((r) async => _recorded('job_marked'));
      expect((await api.job(1))!['title'], 'Data Engineer');
      expect(await api.job(99), isNull);
    });
  });

  group('the sign-in window', () {
    Future<RemoteViewFrame> frame(int status, Map<String, String> headers) =>
        _api((r) async => http.Response.bytes([1], status, headers: headers))
            .attentionViewFrame(3);

    test('offers an account only when the server does', () async {
      final offered = await frame(200, {
        'x-sign-in-options': 'create_account',
        'x-remote-features': 'seq,create_account',
      });
      expect(offered.canCreateAccount, isTrue);
      expect(offered.saysPage, isTrue);
      // The server can do it, but not on this page.
      final not = await frame(200, {'x-remote-features': 'seq,create_account'});
      expect(not.canCreateAccount, isFalse);
      expect((await frame(200, {})).canCreateAccount, isFalse);
    });

    test(
      'says that Google refuses, also when the picture did not change',
      () async {
        final same = await frame(304, {
          'x-page-note': 'google_sign_in_blocked',
        });
        expect(same.googleSignInBlocked, isTrue);
        expect((await frame(200, {})).googleSignInBlocked, isFalse);
        // Without a picture nothing is known: keep what was said before.
        expect((await frame(204, {})).saysPage, isFalse);
      },
    );

    test(
      'creating the account is one command, and its refusal has words',
      () async {
        final bodies = <String>[];
        var status = 200;
        final api = _api((r) async {
          bodies.add('${r.url.path} ${r.body}');
          return status == 200
              ? _json({'ok': true})
              : _json({'detail': 'This request is finished.'}, status);
        });
        await Future.wait([api.createAccountHere(3), api.createAccountHere(3)]);
        expect(bodies, [
          '/api/v1/attention/3/view/input {"type":"create_account"}',
        ]);
        status = 404;
        expect(
          (await _error(() => api.createAccountHere(3))).message,
          'This request is finished.',
        );
      },
    );
  });
}
