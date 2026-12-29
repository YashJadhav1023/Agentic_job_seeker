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
    final client = testClient(
      handler: (req) async {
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

    await tester.pumpWidget(
      testApp(const DocumentsScreen(), client: client),
    );
    await tester.pumpAndSettle();

    expect(find.text('Auto-attach when asked'), findsOneWidget);
    expect(find.text('Ask me before attaching'), findsOneWidget);
    expect(find.text('Manual only (never stored here)'), findsOneWidget);
    expect(find.text('Saved: cover.pdf (2 KB)'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('doc-upload:cover_letter')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('doc-delete:cover_letter')), findsOneWidget);
    expect(find.byKey(const ValueKey('doc-upload:payslips')), findsOneWidget);
    // KYC blocked types must NEVER expose an Upload button.
    expect(find.byKey(const ValueKey('doc-upload:pan')), findsNothing);
  });
}
