import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Future<List<Map<String, dynamic>>> _pumpCard(
  WidgetTester tester,
  Map<String, dynamic> row,
) async {
  final sent = <Map<String, dynamic>>[];
  final client = ApiClient(
    baseUrl: 'https://jobs.example.com',
    token: 'x' * 40,
    httpClient: MockClient((req) async {
      sent.add(jsonDecode(req.body) as Map<String, dynamic>);
      return http.Response(
        jsonEncode({
          'tool': 'attention_resolve',
          'is_error': false,
          'result': {'closed': true},
        }),
        200,
      );
    }),
  );
  addTearDown(client.close);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(client),
        attentionProvider.overrideWith((ref) async => [row]),
      ],
      child: const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
      ),
    ),
  );
  await tester.pump();
  return sent;
}

Map<String, dynamic> _captchaRow({int id = 42}) => {
  'id': id,
  'kind': 'question',
  'qtype': 'captcha',
  'site': 'Coditude',
  'job': 'Azure Cloud Engineer @ Coditude',
  'needs_value': true,
  'reason': 'Type the characters shown in the captcha image',
  'open_url': '',
  'minutes_left': 13,
};

void main() {
  testWidgets(
    'skip hides card, shows Skipped - Undo for 5s, and sends skip only after 5s',
    (tester) async {
      final sent = await _pumpCard(tester, _captchaRow(id: 42));
      expect(find.text('Type what the picture shows'), findsOneWidget);

      await tester.tap(find.text('Skip'));
      await tester.pump();

      expect(find.text('Type what the picture shows'), findsNothing);
      expect(
        find.text('Type the characters shown in the captcha image'),
        findsNothing,
      );
      expect(find.textContaining('Skipped'), findsOneWidget);
      expect(find.text('Undo'), findsOneWidget);
      expect(sent, isEmpty, reason: 'skip must not be sent immediately');

      await tester.pump(const Duration(seconds: 4));
      expect(sent, isEmpty, reason: 'skip must wait the full 5 seconds');

      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      expect(sent, [
        {'id': 42, 'status': 'skipped'},
      ]);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('Undo restores skipped card and sends nothing to server', (
    tester,
  ) async {
    final sent = await _pumpCard(tester, _captchaRow(id: 77));
    await tester.tap(find.text('Skip'));
    await tester.pump();

    expect(find.text('Type what the picture shows'), findsNothing);
    await tester.tap(find.text('Undo'));
    await tester.pump();

    expect(find.text('Type what the picture shows'), findsOneWidget);
    expect(find.text('Undo'), findsNothing);

    await tester.pump(const Duration(seconds: 6));
    expect(sent, isEmpty, reason: 'undone skip must send nothing');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'pending skip is still sent if the screen closes before 5 seconds',
    (tester) async {
      final sent = await _pumpCard(tester, _captchaRow(id: 88));
      await tester.tap(find.text('Skip'));
      await tester.pump();
      expect(sent, isEmpty);

      await tester.pump(const Duration(seconds: 2));
      expect(sent, isEmpty);

      await tester.pumpWidget(const SizedBox());
      await tester.pump();
      expect(sent, [
        {'id': 88, 'status': 'skipped'},
      ]);
    },
  );
}
