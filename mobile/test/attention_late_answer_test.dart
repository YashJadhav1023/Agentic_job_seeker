import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  for (final saved in [true, false]) {
    testWidgets('late attention answer saved=$saved shows matching message', (
      tester,
    ) async {
      final client = ApiClient(
        baseUrl: 'https://example.invalid',
        token: 'fixture',
        httpClient: MockClient(
          (request) async => http.Response(
            jsonEncode({
              'tool': 'attention_resolve',
              'is_error': false,
              'result': {'closed': false, 'saved_for_next_time': saved},
            }),
            200,
          ),
        ),
      );
      addTearDown(client.close);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            attentionProvider.overrideWith(
              (ref) async => [
                {
                  'id': 1,
                  'kind': saved ? 'question' : 'otp',
                  'site': 'Acme',
                  'needs_value': true,
                  'reason': 'Enter response',
                  'minutes_left': 0,
                },
              ],
            ),
          ],
          child: const MaterialApp(home: Scaffold(body: AttentionBanner())),
        ),
      );
      await tester.pump();
      await tester.enterText(find.byType(TextField), '30');
      await tester.tap(find.text('Send'));
      await tester.pumpAndSettle();
      expect(
        find.text(
          saved
              ? 'Too late for this form, but your answer was saved for next time.'
              : 'This request has expired, so NextRole moved on.',
        ),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    });
  }
}
