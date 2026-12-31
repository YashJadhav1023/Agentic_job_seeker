import 'dart:convert';
import 'dart:typed_data';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

// 1x1 valid transparent PNG
final _samplePng = Uint8List.fromList(
  base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  ),
);

void main() {
  testWidgets(
    'captcha question fetches image with bearer token, renders it above box, and sends typed text',
    (tester) async {
      final requests = <http.Request>[];
      final sent = <Map<String, dynamic>>[];
      const token = 'secret-test-token-12345678901234567890';
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: token,
        httpClient: MockClient((req) async {
          requests.add(req);
          if (req.url.path == '/api/v1/attention/42/image') {
            return http.Response.bytes(
              _samplePng,
              200,
              headers: {'content-type': 'image/png'},
            );
          }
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
            attentionProvider.overrideWith(
              (ref) async => [
                {
                  'id': 42,
                  'kind': 'question',
                  'qtype': 'captcha',
                  'has_image': true,
                  'image_url': '/api/v1/attention/42/image',
                  'site': 'Coditude',
                  'job': 'Azure Cloud Engineer @ Coditude',
                  'needs_value': true,
                  'reason': 'Type the characters shown in the captcha image',
                  'open_url': '',
                  'minutes_left': 13,
                },
              ],
            ),
          ],
          child: const MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(child: AttentionBanner()),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final imgReq = requests.singleWhere(
        (r) => r.url.path == '/api/v1/attention/42/image',
      );
      expect(imgReq.headers['Authorization'], 'Bearer $token');

      final imageFinder = find.byType(Image);
      final fieldFinder = find.byType(TextField);
      expect(imageFinder, findsOneWidget);
      expect(fieldFinder, findsOneWidget);
      expect(
        tester.getTopLeft(imageFinder).dy < tester.getTopLeft(fieldFinder).dy,
        isTrue,
        reason: 'captcha image must appear above the text box',
      );
      expect(find.text('Type what the picture shows'), findsOneWidget);

      await tester.enterText(fieldFinder, 'K7M2P');
      await tester.tap(find.text('Send'));
      await tester.pump();
      expect(sent, [
        {'id': 42, 'value': 'K7M2P'},
      ]);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'checkbox group in attention banner allows picking multiple options and sends JSON array',
    (tester) async {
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

      const opt1 = r'$16,000 to $25,000 per year';
      const opt2 = r'$26,000 to $35,000 per year';
      const opt3 = r'$36,000 to $45,000 per year';

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            attentionProvider.overrideWith(
              (ref) async => [
                {
                  'id': 55,
                  'kind': 'question',
                  'qtype': 'checkbox_group',
                  'site': 'Coditude',
                  'job': 'Azure Cloud Engineer @ Coditude',
                  'needs_value': true,
                  'reason': 'What is your desired annual compensation range? (US Dollars) *',
                  'expect': jsonEncode({
                    'choices': [opt1, opt2, opt3],
                    'multi': true,
                  }),
                  'open_url': '',
                  'minutes_left': 12,
                },
              ],
            ),
          ],
          child: const MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(child: AttentionBanner()),
            ),
          ),
        ),
      );
      await tester.pump();

      final grid = tester.widget<NrChoiceGrid<String>>(
        find.byType(NrChoiceGrid<String>),
      );
      expect(grid.choices, hasLength(3));
      expect(find.text('Select one or more'), findsOneWidget);

      await tester.tap(find.text(opt1));
      await tester.pump();
      await tester.tap(find.text(opt3));
      await tester.pump();
      await tester.tap(find.text('Send'));
      await tester.pump();

      expect(sent, hasLength(1));
      expect(jsonDecode(sent.single['value'] as String), [opt1, opt3]);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'pending questions screen supports multi-select checkbox group and saves JSON array',
    (tester) async {
      final saved = <Map<String, dynamic>>[];
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'x' * 40,
        httpClient: MockClient((req) async {
          saved.add(jsonDecode(req.body) as Map<String, dynamic>);
          return http.Response(jsonEncode({'saved': true}), 200);
        }),
      );
      addTearDown(client.close);

      const opt1 = 'Azure';
      const opt2 = 'AWS';
      const opt3 = 'GCP';

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            attentionProvider.overrideWith((ref) async => const []),
            pendingQuestionsProvider.overrideWith(
              (ref) async => [
                {
                  'id': 9,
                  'question': 'Which clouds have you used?',
                  'options': [opt1, opt2, opt3],
                  'multi': true,
                  'company': 'Coditude',
                  'scope': 'coditude',
                  'seen': 1,
                },
              ],
            ),
          ],
          child: const MaterialApp(home: PendingQuestionsScreen()),
        ),
      );
      await tester.pumpAndSettle();

      for (final option in [opt1, opt2, opt3]) {
        expect(
          find.byKey(ValueKey('pending-option-9-$option')),
          findsOneWidget,
        );
      }
      await tester.tap(find.byKey(const ValueKey('pending-option-9-$opt1')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('pending-option-9-$opt3')));
      await tester.pump();
      await tester.tap(find.text('Save answer'));
      await tester.pump();

      expect(saved, hasLength(1));
      expect(saved.single['id'], 9);
      expect(jsonDecode(saved.single['answer'] as String), [opt1, opt3]);
    },
  );
}
