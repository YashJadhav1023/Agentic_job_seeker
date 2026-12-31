// Second look at the break points of flow_breaks_test.dart: the app with the
// server that counts versions and lists live questions. Synthetic data only.
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

http.Response _json(Object v, [int code = 200]) => http.Response(
  jsonEncode(v),
  code,
  headers: {'content-type': 'application/json'},
);

void _size(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 1100);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  testWidgets('a raw file whose reply was lost is not called unsaved', (
    tester,
  ) async {
    _size(tester);
    var yaml = 'search: {}';
    var lose = true;
    final api = testClient(
      handler: (r) async {
        if (r.url.path.contains('form-questions')) {
          return _json({'questions': []});
        }
        if (r.method != 'GET') {
          yaml = r.body; // Saved, but the first reply never arrives.
          if (lose) {
            lose = false;
            throw http.ClientException('Connection closed before full header');
          }
          return _json({'missing_profile_fields': []});
        }
        return _json({'profile': {}, 'yaml': yaml, 'version': '${yaml.length}'});
      },
    );
    await tester.pumpWidget(testApp(const ProfileEditorScreen(), client: api));
    await tester.pumpAndSettle();
    await openProfileDetails(tester, 'Advanced');
    await tester.enterText(
      find.widgetWithText(TextField, yaml),
      'search: {a: 1}',
    );
    await tester.tap(find.text('Save raw file'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save raw file'));
    await tester.pumpAndSettle();
    expect(find.textContaining('It changed on your server'), findsNothing);
    expect(yaml, 'search: {a: 1}');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a refused old version is explained and the next save works', (
    tester,
  ) async {
    _size(tester);
    final versions = <String?>[];
    var now = 1;
    final api = testClient(
      handler: (r) async {
        if (r.url.path.contains('form-questions')) {
          return _json({'questions': []});
        }
        if (r.method != 'GET') {
          versions.add(r.headers['If-Match']);
          if (versions.length == 1) {
            now = 2; // Another screen saved between the read and this save.
            return _json({'detail': 'The profile was changed meanwhile.'}, 409);
          }
          return _json({'missing_profile_fields': []});
        }
        return _json({
          'profile': {
            'screening': {
              'skill_years': {'Docker': 3},
            },
          },
          'yaml': '',
          'version': '$now',
        });
      },
    );
    await tester.pumpWidget(testApp(const ProfileEditorScreen(), client: api));
    await tester.pumpAndSettle();
    await openProfileDetails(tester, 'Screening answers');
    final years = find.widgetWithText(TextField, '3');
    await tester.ensureVisible(years);
    await tester.enterText(years, '5');
    await saveProfile(tester);
    expect(find.textContaining('changed meanwhile'), findsWidgets);
    await saveProfile(tester);
    expect(versions, ['1', '2']);
    await tester.pumpWidget(const SizedBox());
  });

  for (final reachable in [true, false]) {
    testWidgets(
      'a live question from both lists is shown once, requests ${reachable ? 'loaded' : 'not loaded'}',
      (tester) async {
        final api = testClient(
          handler: (r) async => _json({
            'questions': [
              {
                'id': -9,
                'live': true,
                'attention_id': 9,
                'question': 'Beta asks: Which cloud regions?',
                'original_question': 'Which cloud regions?',
                'options': <String>[],
                'answer': null,
                'company': 'Beta',
                'scope': '',
              },
            ],
          }),
        );
        await tester.pumpWidget(
          ProviderScope(
            retry: (_, _) => null,
            overrides: [
              clientProvider.overrideWithValue(api),
              attentionProvider.overrideWith(
                (ref) async => reachable
                    ? [
                        {
                          'id': 9,
                          'kind': 'question',
                          'site': 'Beta',
                          'job': 'Engineer @ Beta',
                          'needs_value': true,
                          'reason': 'Beta asks: Which cloud regions?',
                          'expect': <String, dynamic>{},
                          'open_url': '',
                          'minutes_left': 5,
                        },
                      ]
                    : throw ApiException('Cannot reach server.'),
              ),
            ],
            child: const MaterialApp(home: PendingQuestionsScreen()),
          ),
        );
        await tester.pump();
        await tester.pump();
        expect(find.textContaining('Which cloud regions?'), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      },
    );
  }
}
