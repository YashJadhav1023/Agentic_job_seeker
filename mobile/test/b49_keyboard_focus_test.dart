import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'ui_regression_test.dart' show sampleJob, sampleStatus;

/// Build 48 bug: tapping "Your answer" on a question card in Needs review
/// opened the keyboard and it closed again within half a second.
void main() {
  final question = <String, dynamic>{
    'id': 7,
    'kind': 'question',
    'site': '10decoders',
    'needs_value': true,
    'reason': 'Available To Join (in days) *',
    'minutes_left': null,
  };

  ApiClient client() => ApiClient(
    baseUrl: 'https://example.invalid',
    token: 'fixture',
    httpClient: MockClient(
      (request) async => http.Response(
        jsonEncode({'tool': 'x', 'is_error': false, 'result': {}}),
        200,
      ),
    ),
  );

  Widget app(Widget screen, ApiClient c) => ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(c),
      attentionProvider.overrideWith((ref) async => [question]),
      reviewProvider.overrideWith(
        (ref) async => {
          'items': [
            {
              'job_id': 1,
              'task_id': 11,
              'title': 'DevOps Engineer',
              'company': '10decoders',
              'platform': 'career',
              'need': 'question',
              'url': 'https://10decoders.example/jobs/1',
            },
          ],
          'counts': {'question': 1},
        },
      ),
    ],
    child: MaterialApp(theme: AppTheme.darkTheme, home: screen),
  );

  Future<void> openKeyboard(WidgetTester tester) async {
    // Typical phone: 1080x2340 at 2.625 dpr; keyboard ~ 300 logical px.
    tester.view.viewInsets = const FakeViewPadding(bottom: 300 * 2.625);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
  }

  testWidgets('Needs review answer field keeps focus when keyboard opens', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1080, 2340);
    tester.view.devicePixelRatio = 2.625;
    addTearDown(tester.view.reset);
    final c = client();
    addTearDown(c.close);
    await tester.pumpWidget(app(const JobsScreen(reviewOnly: true), c));
    await tester.pumpAndSettle();

    final field = find.byType(TextField).last;
    await tester.tap(field);
    await tester.pump();
    EditableTextState state() =>
        tester.state<EditableTextState>(find.byType(EditableText).last);
    expect(state().widget.focusNode.hasFocus, isTrue);

    await openKeyboard(tester);

    // The search field opens only from the header.
    expect(find.byType(EditableText), findsOneWidget);
    expect(
      state().widget.focusNode.hasFocus,
      isTrue,
      reason: 'answer field must keep focus after keyboard insets appear',
    );
    await tester.enterText(find.byType(TextField).last, '30');
    await tester.pump();
    expect(find.text('30'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('answer keeps focus and text when a newer request appears above it', (
    tester,
  ) async {
    final c = client();
    addTearDown(c.close);
    var items = [question];
    final container = ProviderContainer(
      overrides: [
        clientProvider.overrideWithValue(c),
        attentionProvider.overrideWith((ref) async => items),
      ],
    );
    addTearDown(container.dispose);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: const MaterialApp(
          home: Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byType(TextField));
    await tester.enterText(find.byType(TextField), '15');
    await tester.pump();
    // The server lists open requests newest first (ORDER BY id DESC), so a
    // request raised by another running task is inserted above this one.
    items = [
      {
        'id': 9,
        'kind': 'login',
        'site': 'naukri',
        'reason': 'Please sign in',
        'open_url': 'https://example.com/login',
      },
      question,
    ];
    container.invalidate(attentionProvider);
    await tester.pumpAndSettle();
    final field = tester.widget<TextField>(find.byType(TextField));
    expect(field.controller!.text, '15');
    expect(
      tester
          .state<EditableTextState>(find.byType(EditableText))
          .widget
          .focusNode
          .hasFocus,
      isTrue,
      reason: 'a new request above must not reset the open answer box',
    );
    await tester.pumpWidget(const SizedBox());
  });

  for (final location in ['/jobs?stage=review', '/', '/runs', '/jobs']) {
    testWidgets('app $location answer field keeps focus while keyboard animates', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(1080, 2340);
      tester.view.devicePixelRatio = 2.625;
      addTearDown(tester.view.reset);
      final c = client();
      addTearDown(c.close);
      final router = buildRouter(initialLocation: location);
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(c),
            statusProvider.overrideWith((ref) async => sampleStatus),
            attentionProvider.overrideWith((ref) async => [question]),
            queueProvider.overrideWith(
              (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
            ),
            runsProvider.overrideWith(
              (ref) async => [
                {
                  'run_id': 'apply-1',
                  'kind': 'apply',
                  'state': 'running',
                  'dry_run': true,
                  'started': '26 Dec, 15:20',
                },
              ],
            ),
            jobsProvider.overrideWith(
              (ref, filter) async => {
                'jobs': [sampleJob],
                'total': 1,
                'offset': 0,
                'limit': 30,
                'has_more': false,
              },
            ),
            reviewProvider.overrideWith(
              (ref) async => {
                'items': [
                  {
                    'job_id': 1,
                    'task_id': 11,
                    'title': 'DevOps Engineer',
                    'company': '10decoders',
                    'platform': 'career',
                    'need': 'question',
                    'url': 'https://10decoders.example/jobs/1',
                  },
                ],
                'counts': {'question': 1},
              },
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      final answer = find.descendant(
        of: find.byType(AttentionBanner),
        matching: find.byType(EditableText),
      );
      if (answer.evaluate().isEmpty) {
        markTestSkipped('no question card on $location');
        return;
      }
      await tester.ensureVisible(answer);
      await tester.pumpAndSettle();
      await tester.tap(answer);
      await tester.pump();
      bool focused() => answer.evaluate().isNotEmpty &&
          tester.state<EditableTextState>(answer).widget.focusNode.hasFocus;
      expect(focused(), isTrue);
      for (var i = 1; i <= 10; i++) {
        tester.view.viewInsets = FakeViewPadding(bottom: 42.0 * i * 2.625);
        await tester.pump(const Duration(milliseconds: 16));
      }
      await tester.pump(const Duration(milliseconds: 500));
      expect(
        focused(),
        isTrue,
        reason: 'answer field on $location lost focus when keyboard opened',
      );
      await tester.pumpWidget(const SizedBox());
    });
  }
}

