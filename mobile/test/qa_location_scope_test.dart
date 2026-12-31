import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

Map<String, dynamic> _q(String scope, {String company = ''}) => {
  'id': 1,
  'question': 'Do you need a work permit?',
  'scope': scope,
  'company': company,
};

Map<String, dynamic> _job({
  String location = 'San Jose, Costa Rica',
  String scope = 'veeam software@costa rica',
}) => {
  'need': 'answer',
  'company': 'Veeam Software',
  'location': location,
  'apply_url': 'https://example.com/apply/1',
  'questions': [_q(scope)],
};

void _narrow(WidgetTester tester) {
  tester.view.physicalSize = const Size(320, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<void> _pumpSection(WidgetTester tester, Map<String, dynamic> job) async {
  _narrow(tester);
  await tester.pumpWidget(
    testApp(
      Scaffold(
        body: SingleChildScrollView(
          child: ReviewWhatsNeededSection(job: job, onActionDone: () {}),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  test('questionScopeLabel', () {
    expect(
      questionScopeLabel(_q('veeam software@costa rica')),
      'Veeam Software · Costa Rica',
    );
    expect(
      questionScopeLabel(_q('veeam software@india', company: 'Veeam Software')),
      'Veeam Software · India',
    );
    expect(
      questionScopeLabel(_q('veeam software@__unknown_location__')),
      'Veeam Software · Location unknown',
    );
    expect(questionScopeLabel(_q('__unknown_company__')), 'Company unknown');
    expect(questionScopeLabel(_q('acme', company: 'Acme Corp')), 'Acme Corp');
    expect(questionScopeLabel(_q('acme')), 'acme');
    expect(questionScopeLabel(_q('')), 'All companies');
  });

  test('answerScopeSummary', () {
    final job = {'company': 'Veeam Software'};
    expect(
      answerScopeSummary([_q('veeam software@costa rica')], job),
      'Will be saved only for Veeam Software · Costa Rica.',
    );
    expect(
      answerScopeSummary([_q('veeam software@__unknown_location__')], job),
      'Will be saved for Veeam Software only — location unknown, so this answer will not be reused on other countries.',
    );
    expect(
      answerScopeSummary([
        _q(''),
        _q('veeam software@__unknown_location__'),
      ], job),
      'Each answer will be saved only for its matching company, country, or general field.',
    );
    expect(
      answerScopeSummary([_q('veeam software')], job),
      'Will be saved only for Veeam Software (not shared with other companies).',
    );
    expect(
      answerScopeSummary([_q(''), _q('')], job),
      'Will be saved for every later form that asks the same thing.',
    );
    expect(
      answerScopeSummary([_q(''), _q('veeam software@india')], job),
      'Each answer will be saved only for its matching company, country, or general field.',
    );
    expect(
      answerScopeSummary([
        {'id': 1},
      ], job),
      'Each answer will be saved only for its matching company, country, or general field.',
    );
  });

  testWidgets(
    'answer sheet shows location and exact scope (one company link button)',
    (tester) async {
      _narrow(tester);
      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: Builder(
              builder: (context) => TextButton(
                onPressed: () => showJobDetails(context, _job()),
                child: const Text('Open sheet'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open sheet'));
      await tester.pumpAndSettle();
      // The sheet names company and place once, at its top.
      expect(find.text('Veeam Software, San Jose, Costa Rica'), findsOneWidget);
      expect(find.text('Open posting'), findsNothing);
      expect(
        find.textContaining('Will be saved only for Veeam Software · Costa Rica.'),
        findsOneWidget,
      );
      expect(find.textContaining('for every later form'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('answer sheet flags a missing location', (tester) async {
    await _pumpSection(tester, _job(location: ''));
    expect(
      find.text('Location not listed — open company site to confirm'),
      findsOneWidget,
    );
    expect(find.text('Open posting'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('answer sheet hides Open posting for malformed url', (
    tester,
  ) async {
    final bad = _job(location: '');
    bad['apply_url'] = 'https://bad url';
    await _pumpSection(tester, bad);
    expect(
      find.text('Location not listed — verify before answering'),
      findsOneWidget,
    );
    expect(find.text('Open posting'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('pending question card shows scope and location at 320px', (
    tester,
  ) async {
    _narrow(tester);
    final client = testClient(
      handler: (request) async {
        if (request.url.path == '/api/v1/form-questions') {
          return http.Response(
            jsonEncode({
              'questions': [
                {
                  'id': 1,
                  'question': 'Do you need a work permit?',
                  'scope': 'veeam software@costa rica',
                  'company': 'Veeam Software',
                  'location': 'San Jose, Costa Rica',
                  'seen': 1,
                },
              ],
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );
    await tester.pumpWidget(
      testApp(const PendingQuestionsScreen(), client: client),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('Veeam Software · Costa Rica, San Jose, Costa Rica'),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
  });
}
