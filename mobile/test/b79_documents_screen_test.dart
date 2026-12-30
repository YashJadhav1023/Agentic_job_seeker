import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/documents_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets('DocumentsScreen groups auto, ask, and blocked KYC tiers', (
    tester,
  ) async {
    var deletes = 0;
    final client = testClient(
      handler: (req) async {
        if (req.method == 'DELETE') {
          deletes++;
          return http.Response('{"deleted":true}', 200);
        }
        if (req.method == 'GET' && req.url.path == '/api/v1/documents') {
          return http.Response(
            jsonEncode({
              'max_bytes': 5242880,
              'documents': [
                {
                  'doc_type': 'cover_letter',
                  'tier': 'auto',
                  'label': 'Cover letter',
                  'description': 'General cover letter.',
                  'allowed_exts': ['.pdf'],
                  'exists': true,
                  'filename': 'cover.pdf',
                  'size_bytes': 2048,
                },
                {
                  'doc_type': 'payslips',
                  'tier': 'ask',
                  'label': "Last 3 months' payslips",
                  'description': 'Always asks first.',
                  'allowed_exts': ['.pdf'],
                  'exists': false,
                },
                {
                  'doc_type': 'pan',
                  'tier': 'blocked',
                  'label': 'PAN Card',
                  'description': 'Manual only.',
                  'allowed_exts': [],
                  'exists': false,
                },
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('{}', 404);
      },
    );

    await tester.pumpWidget(testApp(const DocumentsScreen(), client: client));
    await tester.pumpAndSettle();

    expect(find.text('Attached when a form asks'), findsOneWidget);
    expect(find.text('Asks you first'), findsOneWidget);
    expect(find.text('Saved, 2 KB'), findsOneWidget);
    // Replace and Remove open with a tap on the saved file.
    final saved = find.byKey(const ValueKey('doc:cover_letter'));
    await tester.tap(saved);
    await tester.pumpAndSettle();
    expect(find.text('cover.pdf'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('doc-upload:cover_letter')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('doc-delete:cover_letter')),
      findsOneWidget,
    );
    await tester.tap(find.byTooltip('Close'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('doc-upload:payslips')), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('PAN Card'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Never stored here'), findsOneWidget);
    // KYC blocked types must NEVER expose an Upload button.
    expect(find.text('PAN Card'), findsOneWidget);
    expect(find.byKey(const ValueKey('doc-upload:pan')), findsNothing);

    // Removing a file asks first.
    final remove = find.byKey(const ValueKey('doc-delete:cover_letter'));
    await tester.scrollUntilVisible(
      saved,
      -200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(saved);
    await tester.pumpAndSettle();
    await tester.tap(remove);
    await tester.pumpAndSettle();
    expect(find.text('Remove Cover letter?'), findsOneWidget);
    expect(deletes, 0);
    await tester.tap(find.text('Keep it'));
    await tester.pumpAndSettle();
    expect(deletes, 0);
    await tester.tap(saved);
    await tester.pumpAndSettle();
    await tester.tap(remove);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Remove'));
    await tester.pumpAndSettle();
    expect(deletes, 1);
  });
}
