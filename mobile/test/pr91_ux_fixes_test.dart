import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart'
    show groupedSkipReasons;
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'ui_regression_test.dart' show testApp, testClient;

Future<List<Map<String, dynamic>>> _pump(
  WidgetTester tester,
  Map<String, dynamic> row,
) async {
  final sent = <Map<String, dynamic>>[];
  final client = ApiClient(
    baseUrl: 'https://jobs.example.com',
    token: 'x' * 40,
    httpClient: MockClient((req) async {
      sent.add({...jsonDecode(req.body) as Map<String, dynamic>});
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
  await tester.binding.setSurfaceSize(const Size(320, 700));
  addTearDown(() => tester.binding.setSurfaceSize(null));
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

Map<String, dynamic> _row({Map<String, dynamic> extra = const {}}) => {
  'id': 5,
  'kind': 'question',
  'site': 'Acme',
  'job': 'SRE @ Acme',
  'needs_value': true,
  'reason': 'Willing to relocate?',
  'open_url': '',
  'minutes_left': 10,
  ...extra,
};

void main() {
  testWidgets(
    'attention row shows location, posting link and choices at 320px',
    (tester) async {
      final sent = await _pump(
        tester,
        _row(
          extra: {
            'location': 'San Jose, Costa Rica',
            'url': 'https://example.com/job/5',
            'expect': jsonEncode({
              'choices': ['Yes', 'No'],
            }),
          },
        ),
      );
      expect(find.text('San Jose, Costa Rica'), findsOneWidget);
      expect(find.text('Open posting'), findsOneWidget);
      final grid = tester.widget<NrChoiceGrid<String>>(
        find.byType(NrChoiceGrid<String>),
      );
      expect(grid.choices, hasLength(2));
      await tester.tap(find.text('No'));
      await tester.pump();
      expect(find.widgetWithText(TextField, 'No'), findsOneWidget);
      await tester.tap(find.text('Send'));
      await tester.pump();
      expect(sent.single['value'], 'No');
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('invalid url hides Open posting; plain row has no chips', (
    tester,
  ) async {
    await _pump(tester, _row(extra: {'url': 'not a url'}));
    expect(find.text('Open posting'), findsNothing);
    expect(find.byType(NrChoiceGrid<String>), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'non-question attention rows label link Open page; OTP is single-line',
    (tester) async {
      await _pump(
        tester,
        _row(extra: {'kind': 'otp', 'url': 'https://example.com/verify'}),
      );
      expect(find.text('Open page'), findsOneWidget);
      expect(find.text('Open posting'), findsNothing);
      expect(tester.widget<TextField>(find.byType(TextField)).maxLines, 1);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('answers longer than 200 chars are accepted up to 1000', (
    tester,
  ) async {
    final sent = await _pump(tester, _row());
    await tester.enterText(find.byType(TextField), 'a' * 1200);
    await tester.tap(find.text('Send'));
    await tester.pump();
    expect((sent.single['value'] as String).length, 1000);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });

  test('groupedSkipReasons groups and counts reasons', () {
    final skipped = [
      for (var i = 0; i < 12; i++)
        {'job_id': i, 'reason': 'This board needs its employer link.'},
      for (var i = 20; i < 23; i++)
        {'job_id': i, 'reason': 'Another copy of this posting is queued.'},
    ];
    expect(groupedSkipReasons(skipped), [
      '12 · This board needs its employer link.',
      '3 · Another copy of this posting is queued.',
    ]);
  });

  testWidgets('review search matches location', (tester) async {
    final client = testClient(
      handler: (request) async {
        if (request.url.path == '/api/v1/review') {
          Map<String, dynamic> item(int id, String title, String loc) => {
            'job_id': id,
            'task_id': id + 100,
            'title': title,
            'company': 'Co',
            'platform': 'career',
            'location': loc,
            'url': 'https://example.com/job/$id',
            'apply_url': null,
            'need': 'error',
            'reason': 'Timed out.',
            'detail': 'x',
            'questions': <Map<String, dynamic>>[],
            'screenshot': null,
            'updated_at': '2026-12-16T09:45:00+05:30',
          };
          return http.Response(
            jsonEncode({
              'counts': {'error': 2},
              'items': [
                item(1, 'Alpha Role', 'San Jose, Costa Rica'),
                item(2, 'Beta Role', 'Pune'),
              ],
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      },
    );
    await tester.pumpWidget(
      testApp(const JobsScreen(reviewOnly: true), client: client),
    );
    await tester.pumpAndSettle();
    expect(find.text('Alpha Role'), findsOneWidget);
    expect(find.text('Beta Role'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('jobs-search')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'costa rica');
    await tester.pumpAndSettle();
    expect(find.text('Alpha Role'), findsOneWidget);
    expect(find.text('Beta Role'), findsNothing);
  });
}
