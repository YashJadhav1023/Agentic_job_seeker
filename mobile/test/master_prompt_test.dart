import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const _draft = 'AWS: 1 year';
const _question = 'How many years of experience do you have in AWS?';

void main() {
  testWidgets('preview answers from the unsaved master prompt without saving', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(375, 812);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final requests = <http.Request>[];

    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            requests.add(request);
            final body = switch ('${request.method} ${request.url.path}') {
              'GET /api/v1/profile' => {
                'profile': {'applicant': {}},
                'yaml': '',
              },
              'GET /api/v1/form-questions' => {'questions': []},
              'GET /api/v1/master-prompt/additions' => {'additions': []},
              'POST /api/v1/qa/preview' => {
                'result': {
                  'status': 'answered',
                  'answer': '1',
                  'mode': 'direct',
                  'confidence': 1,
                  'source_quote': _draft,
                },
              },
              _ => null,
            };
            return http.Response(jsonEncode(body), body == null ? 404 : 200);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    final section = find.byKey(const ValueKey('master-profile-prompt'));
    final editor = find.widgetWithText(TextField, 'Master profile');
    final questionField = find.widgetWithText(TextField, 'Test a question');
    final preview = find.byKey(const ValueKey('preview-master-prompt'));
    expect(editor, findsNothing);
    // It comes before the detail pages and the raw file.
    for (final later in ['Your details', 'Advanced']) {
      expect(
        tester.getTopLeft(section).dy,
        lessThan(tester.getTopLeft(find.text(later)).dy),
      );
    }

    final header = find.descendant(
      of: section,
      matching: find.text('Master profile'),
    );
    await tester.ensureVisible(header);
    await tester.tap(header);
    await tester.pumpAndSettle();
    expect(editor, findsOneWidget);
    expect(questionField, findsOneWidget);
    expect(preview, findsOneWidget);

    await tester.enterText(editor, _draft);
    await tester.enterText(questionField, _question);
    await tester.ensureVisible(preview);
    await tester.pumpAndSettle();
    await tester.tap(preview);
    await tester.pumpAndSettle();

    // The preview POST is the only write: no PATCH, PUT or draft generation.
    final post = requests.where((r) => r.method != 'GET').single;
    expect('${post.method} ${post.url.path}', 'POST /api/v1/qa/preview');
    expect(jsonDecode(post.body), {
      'question': _question,
      'kind': 'textarea',
      'master_prompt': _draft,
    });

    expect(find.text('Answer'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const ValueKey('master-preview-result')),
        matching: find.text('1'),
      ),
      findsOneWidget,
    );
    expect(find.text('Based on $_draft'), findsOneWidget);
    await tester.enterText(editor, 'AWS: 2 years');
    await tester.pumpAndSettle();
    expect(find.text('Based on $_draft'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}
