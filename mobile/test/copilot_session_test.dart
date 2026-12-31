import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/copilot/copilot_session.dart';
import 'package:agentic_job_seeker/copilot/resume_file.dart';
import 'package:agentic_job_seeker/ui/screens/copilot_page.dart';
import 'package:agentic_job_seeker/ui/screens/copilot_screen.dart'
    show acceptsPdf;
import 'package:agentic_job_seeker/ui/widgets/copilot_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const posting = 'https://careers.example.com/jobs/42';
const ats = 'https://job-boards.greenhouse.io/example/jobs/42';
const pdf = '%PDF-1.7 sample';

const q1 = {
  'id': 'q1abcd',
  'label': 'Why do you want this job?',
  'kind': 'textarea',
  'options': <String>[],
  'multi': false,
  'required': true,
};
const q2 = {
  'id': 'q2abcd',
  'label': 'Work mode',
  'kind': 'select',
  'options': ['Remote', 'Office'],
  'multi': false,
  'required': true,
};

Map<String, dynamic> report({
  int filled = 0,
  List<Map> questions = const [],
  Map? resume,
  bool pending = false,
  int? missing,
}) => {
  'state': 'form',
  'upload': true,
  'filled': filled,
  'missing': missing ?? questions.length,
  'missingLabels': <String>[],
  'drafted': 0,
  'manual': <Map>[],
  'questions': questions,
  'resume': ?resume,
  'pending': pending,
};

/// Answers scripts by name, as the page would, and records every one.
class FakeBrowser implements CopilotBrowser {
  String url = posting;
  Map<String, dynamic> probe = {'state': 'form', 'upload': true};
  Map<String, dynamic> peek = {};
  final fills = <Map<String, dynamic>>[];
  final statuses = <Map<String, dynamic>>[];
  Map<String, dynamic> resume = {'status': 'attached', 'pending': false};
  final scripts = <String>[];
  final opened = <String>[];
  void Function()? afterProbe;

  bool ran(String start) => scripts.any((s) => s.startsWith(start));

  @override
  Future<String> currentUrl() async => url;

  @override
  Future<void> open(Uri target) async => opened.add('$target');

  @override
  Future<Object> run(String script) async {
    scripts.add(script);
    Object value;
    if (script == 'PROBE') {
      value = probe;
      afterProbe?.call();
    } else if (script == 'STATUS') {
      value = statuses.length > 1 ? statuses.removeAt(0) : statuses.first;
    } else if (script.startsWith('FILL')) {
      value = fills.length > 1 ? fills.removeAt(0) : fills.first;
    } else if (script.startsWith('(RESUME)')) {
      value = resume;
    } else if (script.contains('.peek')) {
      value = peek;
    } else {
      return '"true"';
    }
    return jsonEncode(jsonEncode(value)); // as Android returns it
  }
}

Map<String, dynamic> payload({bool resume = true, bool old = false}) => {
  'url': posting,
  'probe_js': 'PROBE',
  'js': 'FILL',
  if (!old) ...{
    'allowed_origins': [
      'https://careers.example.com',
      'https://job-boards.greenhouse.io',
    ],
    'status_js': 'STATUS',
    'resume_js': resume ? 'RESUME' : '',
    'resume': resume
        ? {'available': true, 'name': 'Sample_Resume.pdf'}
        : {
            'available': false,
            'reason': 'Upload your resume in Settings first.',
          },
  },
};

Future<void> until(bool Function() ready) async {
  for (var i = 0; i < 500 && !ready(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
}

void main() {
  late FakeBrowser page;
  late List<http.Request> requests;
  late http.Response Function(http.Request) reply;
  late Directory cache;
  final closed = <CopilotSession>{};

  setUp(() {
    page = FakeBrowser()..statuses.add({'state': 'none'});
    requests = [];
    cache = Directory.systemTemp.createTempSync('copilot_session_');
    reply = (r) => switch (r.url.path) {
      '/api/v1/resume/file' => http.Response.bytes(
        Uint8List.fromList(pdf.codeUnits),
        200,
      ),
      _ => http.Response(jsonEncode({'answers': [], 'js': ''}), 200),
    };
  });
  tearDown(() => cache.deleteSync(recursive: true));

  CopilotSession make([Map<String, dynamic>? data]) {
    final api = ApiClient(
      baseUrl: 'https://server.example',
      token: 't',
      httpClient: MockClient((r) async {
        requests.add(r);
        return reply(r);
      }),
    );
    final session = CopilotSession(
      jobId: 7,
      client: () => api,
      browser: page,
      resumeFile: CopilotResumeFile(api.resumeFile, cache: cache),
      pollEvery: const Duration(milliseconds: 1),
      watchEvery: const Duration(milliseconds: 20),
      stepDelay: const Duration(milliseconds: 1),
    )..start(data ?? payload());
    addTearDown(() => closed.add(session) ? session.dispose() : null);
    return session;
  }

  Future<CopilotSession> ready([Map<String, dynamic>? data]) async {
    final s = make(data)..pageStarted(page.url);
    await s.pageFinished(page.url);
    return s;
  }

  test('opening a page only looks; it changes nothing', () async {
    page.fills.add(report(filled: 9));
    final s = await ready();
    expect(page.scripts, ['PROBE']);
    expect(requests, isEmpty);
    expect(s.action, 'Autofill page');
  });

  test(
    'one tap fills, waits for late fields and attaches the resume',
    () async {
      page.fills.add(report(filled: 4, pending: true));
      page.statuses
        ..clear()
        ..addAll([
          report(filled: 6, pending: true),
          report(filled: 9, resume: {'status': 'needed'}),
          {
            ...report(filled: 9),
            'resume': {'status': 'uploaded', 'pending': false},
          },
        ]);
      page.resume = {'status': 'attaching', 'pending': true};
      final s = await ready();
      await s.act();
      expect(s.page!.filled, 9);
      expect(s.page!.resume!.attached, isTrue);
      expect(s.busy, isFalse);
      final sent = page.scripts.singleWhere((x) => x.startsWith('(RESUME)'));
      expect(sent, '(RESUME)("${base64Encode(pdf.codeUnits)}")');
      expect(requests.where((r) => r.url.path.endsWith('file')).length, 1);
      expect(cache.listSync(), isEmpty, reason: 'no file copy is needed here');
    },
  );

  test('no script reaches a page outside the list for this job', () async {
    page.fills.add(report(filled: 9));
    for (final url in [
      'https://evil.example/jobs/42',
      'http://careers.example.com/jobs/42',
      'https://careers.example.com:8443/jobs/42',
      'https://user@careers.example.com/jobs/42',
      'https://careers.example.com.evil.example/',
    ]) {
      page.url = url;
      final s = await ready();
      await s.act();
      expect(s.page!.state, 'foreign', reason: url);
      expect(await s.show('q1abcd'), isFalse);
      expect(await s.mayChooseFile(), isFalse);
      expect(page.scripts, isEmpty, reason: url);
    }
  });

  test('a page that moves between check and fill is not filled', () async {
    page.fills.add(report(filled: 9));
    final s = await ready();
    page.afterProbe = () => page.url = 'https://evil.example/';
    await s.act();
    expect(page.ran('FILL'), isFalse);
    expect(s.page, isNull);
  });

  test(
    'the resume is not sent when the page moves during the download',
    () async {
      page.fills.add(report(filled: 2, resume: {'status': 'needed'}));
      final old = reply;
      reply = (r) {
        if (r.url.path.endsWith('file')) page.url = 'https://evil.example/';
        return old(r);
      };
      page.probe = {'state': 'form', 'upload': false};
      final s = await ready();
      await s.act();
      expect(page.ran('(RESUME)'), isFalse);
      expect(s.page!.state, 'foreign');
    },
  );

  test('leaving the page drops a running fill', () async {
    page.fills.add(report(filled: 9, resume: {'status': 'needed'}));
    final s = await ready();
    final old = reply;
    reply = (r) {
      s.pageStarted('$posting/thanks');
      return old(r);
    };
    await s.act();
    expect(page.ran('(RESUME)'), isFalse);
    expect(s.page, isNull);
    expect(s.loading, isTrue);
    expect(s.busy, isFalse);
  });

  test(
    'the same job in its applicant system opens on tap and is filled',
    () async {
      page.probe = {'state': 'embedded', 'next': ats};
      page.fills.add(report(filled: 5));
      final s = await ready();
      expect(s.action, 'Open the form');
      await s.act();
      expect(page.opened, [ats]);
      page
        ..url = ats
        ..probe = {'state': 'form', 'upload': false};
      s.pageStarted(ats);
      await s.pageFinished(ats);
      await s.act();
      expect(s.page!.filled, 5);

      page.probe = {'state': 'embedded', 'next': 'https://evil.example/form'};
      s.pageStarted(ats);
      await s.pageFinished(ats);
      await s.act();
      expect(page.opened, [ats], reason: 'an unlisted site is never opened');
    },
  );

  test(
    'open questions go to the server once and its script fills them',
    () async {
      page.fills.addAll([
        report(filled: 3, questions: [q1, q2]),
        report(filled: 1, questions: [q1]),
      ]);
      reply = (_) =>
          http.Response(jsonEncode({'answers': [], 'js': 'FILL2'}), 200);
      page.probe = {'state': 'form', 'upload': false};
      final s = await ready();
      await s.act();
      expect(s.page!.filled, 4, reason: 'counts add up on one page');
      expect(s.page!.questions.single.id, 'q1abcd');
      final body = jsonDecode(requests.single.body) as Map;
      expect((body['questions'] as List).first, q1, reason: 'unchanged');
      requests.clear();
      expect(s.action, 'Fill what is left');
      await s.act();
      expect(requests, isEmpty, reason: 'the same question is not asked again');
    },
  );

  test('the server being away leaves the filled page usable', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(filled: 3, questions: [q1]));
    reply = (_) => throw const SocketException('offline');
    final s = await ready();
    await s.act();
    expect(s.page!.filled, 3);
    expect(s.notice, contains('could not be looked up'));
    expect(s.notice, isNot(contains('Socket')));
  });

  test('an answer is filled at once and can be kept', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.addAll([
      report(filled: 3, questions: [q2]),
      report(filled: 1),
    ]);
    final s = await ready();
    await s.act();
    reply = (_) =>
        http.Response(jsonEncode({'saved': true, 'js': 'FILL3'}), 200);
    final question = s.page!.questions.single;
    expect(await s.answer(question, 'Remote', save: true), isNull);
    expect(jsonDecode(requests.last.body), {
      'job_id': 7,
      'question': q2,
      'answer': 'Remote',
      'save': true,
    });
    expect(page.scripts.last, 'FILL3');
    expect(s.page!.filled, 4);
    expect(s.page!.questions, isEmpty);
  });

  test('an answer the page or the server refuses is explained', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(questions: [q1]));
    final s = await ready();
    await s.act();
    final question = s.page!.questions.single;
    reply = (_) =>
        http.Response(jsonEncode({'detail': 'Enter an answer'}), 422);
    expect(await s.answer(question, 'x', save: true), 'Enter an answer');
    reply = (_) => http.Response(
      jsonEncode({'saved': false, 'note': 'Too long to keep.', 'js': 'FILL'}),
      200,
    );
    expect(await s.answer(question, 'x', save: true), contains('did not take'));
    expect(s.notice, contains('Too long to keep.'));
    reply = (_) {
      s.pageStarted('$posting/2');
      return http.Response(jsonEncode({'saved': true, 'js': 'FILL'}), 200);
    };
    page.scripts.clear();
    expect(
      await s.answer(question, 'x', save: false),
      contains('page changed'),
    );
    expect(page.scripts, isEmpty);
  });

  test('a failed upload is retried alone, and only when it can help', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(filled: 3, resume: {'status': 'needed'}));
    page.resume = {
      'status': 'failed',
      'reason': 'page_error',
      'message': 'Upload failed',
    };
    final s = await ready();
    await s.act();
    expect(s.page!.resume!.explanation, 'The site said: “Upload failed”');
    expect(s.page!.resume!.canRetry, isTrue);
    page.scripts.clear();
    page.resume = {'status': 'uploaded'};
    await s.retryResume();
    expect(s.page!.resume!.attached, isTrue);
    expect(page.ran('FILL'), isFalse);
    expect(
      const CopilotResumeState('failed', reason: 'pdf_not_accepted').canRetry,
      isFalse,
    );
  });

  test('no saved resume is said in plain words', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(filled: 3, resume: {'status': 'needed'}));
    final s = await ready(payload(resume: false));
    await s.act();
    expect(
      s.page!.resume!.explanation,
      'Upload your resume in Settings first.',
    );
    expect(s.resumeMissing, isTrue);
    expect(page.ran('(RESUME)'), isFalse);
  });

  test('a page with only an upload attaches the resume on tap', () async {
    page.probe = {'state': 'upload'};
    page.statuses
      ..clear()
      ..add({
        'state': 'none',
        'resume': {'status': 'uploaded'},
      });
    page.resume = {'status': 'attaching', 'pending': true};
    final s = await ready();
    expect(s.action, 'Attach resume');
    await s.act();
    expect(s.page!.state, 'upload');
    expect(s.page!.resume!.attached, isTrue);
  });

  test('the next step of the same page offers autofill again', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(filled: 9));
    final s = await ready();
    page.statuses
      ..clear()
      ..add(report(filled: 9));
    page.peek = {'fresh': 5, 'left': [], 'resume': false};
    await s.act();
    await until(() => s.freshFields == 5);
    expect(s.freshFields, 5);
    expect(s.action, 'Autofill this step');
    expect(page.scripts.where((x) => x.startsWith('FILL')).length, 1);
    page.fills[0] = report(filled: 5);
    await s.act();
    expect(s.page!.filled, 5, reason: 'the count belongs to this step');
  });

  test('a changed address is a new step; a #section link is not', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(report(filled: 9));
    final s = await ready();
    await s.act();
    s.urlChanged('$posting#section-2');
    expect(s.page!.filled, 9);
    page.url = '$posting/step/2';
    s.urlChanged(page.url);
    await until(() => s.page != null && !s.busy);
    expect(s.page!.filled, isNull);
    expect(s.action, 'Autofill page');
  });

  test('questions answered on the page leave the list', () async {
    page.probe = {'state': 'form', 'upload': false};
    page.fills.add(
      report(filled: 1, questions: [q1, q2], resume: {'status': 'unclear'}),
    );
    final s = await ready();
    page.statuses
      ..clear()
      ..add(page.fills.first);
    page.peek = {
      'fresh': 0,
      'left': ['q2abcd'],
      'resume': true,
    };
    await s.act();
    await until(() => s.page!.questions.length == 1);
    expect(s.page!.questions.single.id, 'q2abcd');
    expect(s.page!.resume!.attached, isTrue);
  });

  test('an older server still fills and still guards the site', () async {
    page.fills.add({'state': 'form', 'filled': 3, 'missing': 1});
    final s = await ready(payload(old: true));
    await s.act();
    expect(s.page!.filled, 3);
    expect(s.page!.guidance, contains('1 required field is highlighted'));
    expect(requests, isEmpty);
    expect(page.scripts, ['PROBE', 'PROBE', 'FILL']);
    page.url = ats;
    s.pageStarted(ats);
    await s.pageFinished(ats);
    expect(s.page!.state, 'foreign');
  });

  test('only ids made by the page script are ever put in a script', () async {
    final s = await ready();
    page.scripts.clear();
    for (final id in ['', 'x', 'q1")+alert(1)+("', 'Q1ABCD', 'q1 abcd']) {
      expect(await s.show(id), isFalse);
      expect(CopilotQuestion.decode({'id': id, 'label': 'A'}), isNull);
    }
    expect(page.scripts, isEmpty);
    expect(await s.show('q1abcd'), isTrue);
    expect(await s.show('resume'), isTrue);
  });

  test('the saved resume is offered only where a PDF is taken', () {
    for (final ok in [
      <String>[],
      [''],
      ['.doc,.pdf'],
      ['application/pdf'],
      ['*/*'],
    ]) {
      expect(acceptsPdf(ok), isTrue, reason: '$ok');
    }
    expect(acceptsPdf(['image/*']), isFalse);
    expect(acceptsPdf(['.docx', 'application/msword']), isFalse);
  });

  group('panel', () {
    Future<CopilotSession> show(
      WidgetTester tester,
      Map<String, dynamic> result, {
      double scale = 1,
    }) async {
      page.probe = {'state': 'form', 'upload': false};
      page.fills.add(result);
      final s = make()..pageStarted(page.url);
      await tester.runAsync(() async {
        await s.pageFinished(page.url);
        await s.act();
      });
      await tester.pumpWidget(
        MaterialApp(
          home: MediaQuery(
            data: MediaQueryData(
              size: const Size(360, 740),
              textScaler: TextScaler.linear(scale),
            ),
            child: Scaffold(
              body: Column(
                children: [
                  CopilotPanel(session: s),
                  const Expanded(child: SizedBox()),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      return s;
    }

    testWidgets('lists results, what is needed and who submits', (
      tester,
    ) async {
      await show(tester, {
        ...report(
          filled: 9,
          questions: [q1, q2],
          resume: {'status': 'already_attached'},
        ),
        'manual': [
          {
            'id': 'q9abcd',
            'label': 'I agree to the terms',
            'reason': 'consent',
          },
        ],
      });
      expect(find.text('Filled 9 fields'), findsOneWidget);
      expect(find.text('Resume attached'), findsOneWidget);
      expect(find.text('2 answers needed'), findsOneWidget);
      expect(find.text('I agree to the terms'), findsOneWidget);
      expect(find.text('You submit'), findsOneWidget);
      await tester.ensureVisible(find.text('Work mode'));
      page.scripts.clear();
      await tester.tap(find.text('Work mode'));
      await tester.pumpAndSettle();
      expect(page.scripts.last, contains('show("q2abcd")'));
      expect(find.text('Filled 9 fields'), findsNothing, reason: 'folds away');
    });

    testWidgets('a choice is answered in place', (tester) async {
      final s = await show(tester, report(filled: 1, questions: [q2]));
      page.fills
        ..clear()
        ..add(report(filled: 1));
      reply = (_) =>
          http.Response(jsonEncode({'saved': true, 'js': 'FILL'}), 200);
      await tester.ensureVisible(find.text('Answer'));
      await tester.tap(find.text('Answer'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('copilot-answer-submit')));
      await tester.pumpAndSettle();
      expect(find.text('Choose an answer first.'), findsOneWidget);
      await tester.tap(find.text('Remote'));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('copilot-answer-submit')));
      await tester.pumpAndSettle();
      expect(jsonDecode(requests.last.body)['answer'], 'Remote');
      expect(find.text('Your answer'), findsNothing);
      expect(s.page!.filled, 2);
      // Nothing is left for the owner: the list folds away, one tap opens it.
      expect(find.text('Filled 2 fields'), findsNothing);
      await tester.tap(find.text('Everything we can fill is filled.'));
      await tester.pumpAndSettle();
      expect(find.text('Filled 2 fields'), findsOneWidget);
      closed.add(s);
      s.dispose(); // Stops its timer inside the test.
    });

    testWidgets('an earlier similar answer is offered, not assumed', (
      tester,
    ) async {
      reply = (_) => http.Response(
        jsonEncode({
          'answers': [
            {
              'id': 'q1abcd',
              'status': 'needs_user',
              'suggestion': {
                'question': 'Why us?',
                'answer': 'I like the work.',
              },
            },
          ],
          'js': '',
        }),
        200,
      );
      await show(tester, report(questions: [q1]));
      await tester.ensureVisible(find.text('Answer'));
      await tester.tap(find.text('Answer'));
      await tester.pumpAndSettle();
      final field = find.byKey(const ValueKey('copilot-answer-field'));
      expect(tester.widget<TextField>(field).controller!.text, isEmpty);
      await tester.tap(find.byKey(const ValueKey('copilot-answer-suggestion')));
      await tester.pump();
      expect(
        tester.widget<TextField>(field).controller!.text,
        'I like the work.',
      );
    });

    testWidgets('large text fits a small phone', (tester) async {
      await show(
        tester,
        report(
          filled: 1,
          questions: [q1, q2],
          resume: {'status': 'unclear', 'reason': 'several_file_fields'},
        ),
        scale: 2,
      );
      expect(tester.takeException(), isNull);
      expect(find.text('Resume not attached'), findsOneWidget);
      expect(find.textContaining('more than one place'), findsOneWidget);
    });

    testWidgets('the file sheet puts the saved resume first', (tester) async {
      CopilotFileChoice? choice;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () async => choice = await chooseCopilotFile(
                context,
                resumeName: 'Sample_Resume.pdf',
              ),
              child: const Text('open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();
      final saved = tester.getTopLeft(find.text('Use my saved resume')).dy;
      final other = tester.getTopLeft(find.text('Choose another file')).dy;
      expect(saved, lessThan(other));
      await tester.tap(find.text('Use my saved resume'));
      await tester.pumpAndSettle();
      expect(choice, CopilotFileChoice.saved);
    });
  });
}
