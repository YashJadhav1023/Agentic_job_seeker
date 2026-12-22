import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/conversion.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  testWidgets(
    'metrics are on demand, distinguish launches from owner confirmation and fit at 280 px',
    (t) async {
      final calls = <String>[];
      final client = ApiClient(
        baseUrl: 'https://example.test',
        token: 'fixture',
        httpClient: MockClient((r) async {
          calls.add(r.url.path);
          if (r.method == 'POST') {
            expect(jsonDecode(r.body), {'task_id': 44});
            return http.Response('{"ok":true}', 200);
          }
          return http.Response(
            jsonEncode({
              'platforms': [
                {
                  'source': 'naukri',
                  'jobs': 205,
                  'applied': 0,
                  'applied_pct': 0,
                },
                {
                  'source': 'linkedin',
                  'jobs': 4,
                  'applied': 1,
                  'applied_pct': 25.0,
                },
              ],
              'phone': {
                'offered': 12,
                'opened': 8,
                'confirmed': 3,
                'completion_pct': 25.0,
              },
            }),
            200,
          );
        }),
      );
      await t.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: SizedBox(width: 280, child: ConversionPanel()),
              ),
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(calls, isEmpty);
      await t.tap(find.text('Application results'));
      await t.pumpAndSettle();
      expect(calls, ['/api/v1/conversion']);
      expect(find.text('Naukri'), findsOneWidget);
      expect(find.textContaining('0 of 205'), findsOneWidget);
      expect(find.textContaining('3 of 12'), findsOneWidget);
      expect(find.textContaining('8 opened'), findsOneWidget);
      expect(find.text('LinkedIn'), findsOneWidget);
      expect(t.takeException(), isNull);
      await client.phoneHandoffOpened(44);
      expect(calls.last, '/api/v1/conversion/opened');
    },
  );

  testWidgets('empty report does not present a fabricated rate', (t) async {
    await t.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: ConversionResults({
            'platforms': [],
            'phone': {
              'offered': 0,
              'opened': 0,
              'confirmed': 0,
              'completion_pct': null,
            },
          }),
        ),
      ),
    );
    expect(find.textContaining('No phone handoffs'), findsOneWidget);
    expect(find.textContaining('%'), findsNothing);
  });
}
