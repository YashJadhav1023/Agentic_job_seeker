import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets('saved questions show scope, edit, and confirm deletion', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final questions = <Map<String, dynamic>>[
      {
        'id': 7,
        'question': 'Would you work nights?',
        'answer': 'Yes',
        'company': 'Acme',
        'scope': 'acme',
      },
      {
        'id': 8,
        'question': 'Notice period?',
        'answer': '30',
        'company': 'Acme',
        'scope': '',
      },
    ];
    final writes = <http.Request>[];
    var allowDelete = false;
    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path == '/api/v1/form-questions/answer') {
              writes.add(request);
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              questions.firstWhere((q) => q['id'] == body['id'])['answer'] =
                  body['answer'];
              return http.Response('{"saved":true}', 200);
            }
            if (request.method == 'DELETE') {
              writes.add(request);
              if (allowDelete) questions.removeWhere((q) => q['id'] == 7);
              return http.Response(jsonEncode({'deleted': allowDelete}), 200);
            }
            if (request.url.path == '/api/v1/form-questions') {
              return http.Response(jsonEncode({'questions': questions}), 200);
            }
            return http.Response('{"profile":{},"yaml":""}', 200);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final section = find.text('Saved form answers');
    await tester.ensureVisible(section);
    await tester.tap(section);
    await tester.pumpAndSettle();

    // Saved questions are grouped by scope. Answers for every company are
    // open; one company's own answers open on tap.
    expect(find.text('All companies'), findsOneWidget);
    expect(find.text('Notice period?'), findsOneWidget);
    expect(find.text('Would you work nights?'), findsNothing);
    await tester.tap(find.text('Acme'));
    await tester.pumpAndSettle();
    expect(find.text('Would you work nights?'), findsOneWidget);
    final row = find.byKey(const ValueKey('saved-question-7'));
    final edit = find.descendant(of: row, matching: find.byTooltip('Edit'));
    await tester.ensureVisible(edit);
    await tester.pumpAndSettle();
    await tester.tap(edit);
    await tester.pumpAndSettle();
    final answer = find.descendant(
      of: find.byType(BottomSheet),
      matching: find.byType(TextField),
    );
    expect(find.text('Only for Acme'), findsOneWidget);
    expect(tester.widget<TextField>(answer).controller!.text, 'Yes');
    await tester.enterText(answer, 'No');
    await tester.tap(find.text('Save answer'));
    await tester.pumpAndSettle();
    expect(writes.single.method, 'POST');
    expect(jsonDecode(writes.single.body), {'id': 7, 'answer': 'No'});
    expect(find.descendant(of: row, matching: find.text('No')), findsOneWidget);

    final delete = find.descendant(
      of: row,
      matching: find.byTooltip('Delete'),
    );
    await tester.ensureVisible(delete);
    await tester.pumpAndSettle();
    await tester.tap(delete);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextButton, 'Cancel'));
    await tester.pumpAndSettle();
    expect(writes, hasLength(1));

    await tester.tap(delete);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Delete'));
    await tester.pumpAndSettle();
    expect(writes.last.method, 'DELETE');
    expect(writes.last.url.path, '/api/v1/form-questions/7');
    expect(find.text('Would you work nights?'), findsOneWidget);
    expect(find.textContaining('not deleted'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();

    allowDelete = true;
    await tester.ensureVisible(delete);
    await tester.pumpAndSettle();
    await tester.tap(delete);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Delete'));
    await tester.pumpAndSettle();
    expect(find.text('Would you work nights?'), findsNothing);
    expect(find.text('Notice period?'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const ValueKey('qa-filter-all')),
        matching: find.text('1'),
      ),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
