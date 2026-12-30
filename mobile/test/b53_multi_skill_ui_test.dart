import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/multi_item_input.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart' show NrChoiceGrid;
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'application_flow_test.dart' show confirmPreview;
import 'ui_regression_test.dart' show testClient;

const _longItem = 'Infrastructure automation and continuous delivery';

Future<List<Map<String, dynamic>>> _pump(
  WidgetTester tester,
  Widget home, {
  List<Map<String, dynamic>> pending = const [],
  List<Map<String, dynamic>> attention = const [],
}) async {
  tester.view.physicalSize = const Size(320, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);

  final answers = <Map<String, dynamic>>[];
  final client = testClient(
    handler: (request) async {
      switch (request.url.path) {
        case '/api/v1/form-questions/answer':
          answers.add(jsonDecode(request.body) as Map<String, dynamic>);
          return http.Response('{"saved":true}', 200);
        case '/api/v1/review/actions':
          return http.Response('{"done":[42],"skipped":[]}', 200);
        case '/api/v1/tools/attention_resolve':
          answers.add(jsonDecode(request.body) as Map<String, dynamic>);
          return http.Response(
            '{"tool":"attention_resolve","is_error":false,"result":{"closed":true}}',
            200,
          );
        default:
          fail('Unexpected request $request');
      }
    },
  );
  addTearDown(client.close);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(client),
        pendingQuestionsProvider.overrideWith((ref) async => pending),
        attentionProvider.overrideWith((ref) async => attention),
      ],
      child: MaterialApp(theme: AppTheme.lightTheme, home: home),
    ),
  );
  await tester.pumpAndSettle();
  return answers;
}

Widget _review(List<Map<String, dynamic>> questions, {bool retry = true}) =>
    Scaffold(
      body: SingleChildScrollView(
        child: ReviewWhatsNeededSection(
          job: {
            'id': 42,
            'need': 'answer',
            'title': 'Cloud Engineer',
            'location': 'Remote',
            'questions': questions,
            if (!retry) 'retry_blocked_reason': 'Retry unavailable',
          },
          onActionDone: () {},
        ),
      ),
    );

Future<void> _add(WidgetTester tester, String text) async {
  await tester.enterText(find.byType(TextField), text);
  await tester.tap(find.byTooltip('Add item'));
  await tester.pumpAndSettle();
  expect(find.widgetWithText(InputChip, text), findsOneWidget);
}

bool _isChosen(WidgetTester tester, String option) => tester
    .widget<NrChoiceGrid<String>>(
      find.ancestor(
        of: find.text(option),
        matching: find.byType(NrChoiceGrid<String>),
      ),
    )
    .selected
    .contains(option);

Future<void> _saveAndApply(WidgetTester tester) async {
  await tester.tap(find.text('Save and apply'));
  await tester.pumpAndSettle();
  await confirmPreview(tester);
}

void main() {
  test(
    'chip lists match metadata and specific skill, tag and keyword labels',
    () {
      expect(isChipListQuestion({'qtype': 'chip_list'}), isTrue);
      expect(isChipListQuestion({'multi': true, 'options': []}), isTrue);
      expect(isChipListQuestion({'multi': true}), isTrue);
      expect(
        isChipListQuestion({
          'multi': true,
          'options': ['A'],
        }),
        isFalse,
      );
      for (final label in [
        'Add a skill',
        'ADD NEW TAG',
        'Add keyword',
        'Skill * | Tools',
      ]) {
        expect(isChipListQuestion({'question': label}), isTrue, reason: label);
      }
      expect(isChipListQuestion({'question': 'Describe your skills'}), isFalse);
    },
  );

  test(
    'multi-item answers preserve spelling, order and commas inside JSON labels',
    () {
      expect(parseMultiItems(' [" AWS ", "aWs", "", "CI, CD"] '), [
        'AWS',
        'CI, CD',
      ]);
      expect(parseMultiItems('AWS; docker,aws\n Docker ; '), ['AWS', 'docker']);
      expect(encodeMultiItems([' '], pendingText: ' ;,\n'), '');
      expect(
        encodeMultiItems([
          ' AWS ',
          'CI, CD',
        ], pendingText: 'aws; Docker\nGCP, gcp'),
        '["AWS","CI, CD","Docker","GCP"]',
      );
    },
  );

  testWidgets('Review adds and removes skills and saves the last typed skill', (
    tester,
  ) async {
    final answers = await _pump(
      tester,
      _review([
        {
          'id': 1,
          'question': 'Skills * | Add new skill',
          'multi': true,
          'options': [],
        },
      ]),
    );
    expect(find.text('Add a skill or item'), findsOneWidget);
    await _add(tester, 'AWS');
    await _add(tester, 'Docker');
    await tester.tap(find.byTooltip('Remove Docker'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(InputChip, 'Docker'), findsNothing);
    await _add(tester, 'Kubernetes');
    await tester.enterText(find.byType(TextField), 'Terraform');
    await _saveAndApply(tester);
    expect(answers, [
      {'id': 1, 'answer': '["AWS","Kubernetes","Terraform"]'},
    ]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Review saves two checked options in form order', (tester) async {
    final answers = await _pump(
      tester,
      _review([
        {
          'id': 2,
          'question': 'Which clouds have you used?',
          'qtype': 'checkbox_group',
          'multi': true,
          'options': ['AWS', 'Azure', 'GCP'],
        },
      ]),
    );
    final grid = tester.widget<NrChoiceGrid<String>>(
      find.byType(NrChoiceGrid<String>),
    );
    expect(grid.multi, isTrue);
    expect(grid.choices.map((c) => c.label), ['AWS', 'Azure', 'GCP']);
    expect(_isChosen(tester, 'GCP'), isFalse);
    await tester.tap(find.text('GCP'));
    await tester.pumpAndSettle();
    expect(_isChosen(tester, 'GCP'), isTrue);
    await tester.tap(find.text('AWS'));
    await tester.pumpAndSettle();
    await _saveAndApply(tester);
    expect(answers, [
      {'id': 2, 'answer': '["AWS","GCP"]'},
    ]);
  });

  testWidgets('Review restores saved chips and saves edits without retrying', (
    tester,
  ) async {
    final answers = await _pump(
      tester,
      _review([
        {'id': 3, 'question': 'Add new tag', 'answer': '["AWS","Docker"]'},
        {
          'id': 4,
          'question': 'Locations',
          'qtype': 'checkbox_group',
          'options': ['Remote', 'London, UK'],
          'answer': '["Remote","London, UK"]',
        },
      ], retry: false),
    );
    expect(find.byType(InputChip), findsNWidgets(2));
    expect(_isChosen(tester, 'Remote'), isTrue);
    await tester.tap(
      find.descendant(
        of: find.byType(NrChoiceGrid<String>),
        matching: find.text('Remote'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'AWS; GCP');
    await tester.tap(find.text('Save answers'));
    await tester.pumpAndSettle();
    expect(answers, [
      {'id': 3, 'answer': '["AWS","Docker","GCP"]'},
      {'id': 4, 'answer': '["London, UK"]'},
    ]);
  });

  testWidgets('Review keeps drafts when a multi-select question arrives', (
    tester,
  ) async {
    final refreshed = ValueNotifier(false);
    addTearDown(refreshed.dispose);
    final answers = await _pump(
      tester,
      ValueListenableBuilder(
        valueListenable: refreshed,
        builder: (_, updated, _) => _review([
          {'id': 7, 'question': 'Skills | Tools'},
          if (updated)
            {
              'id': 8,
              'question': 'Platforms',
              'multi': true,
              'options': ['Linux', 'Windows'],
            },
        ], retry: false),
      ),
    );
    await _add(tester, 'Dart');
    await tester.enterText(find.byType(TextField), 'Flutter');
    refreshed.value = true;
    await tester.pumpAndSettle();
    await tester.tap(find.text('Linux'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save answers'));
    await tester.pumpAndSettle();
    expect(answers, [
      {'id': 7, 'answer': '["Dart","Flutter"]'},
      {'id': 8, 'answer': '["Linux"]'},
    ]);
  });

  testWidgets('Pending chip_list handles Done and pending text at 320px', (
    tester,
  ) async {
    final answers = await _pump(
      tester,
      const PendingQuestionsScreen(),
      pending: [
        {
          'id': 5,
          'question': 'Areas of expertise',
          'qtype': 'chip_list',
          'options': [],
        },
      ],
    );
    expect(find.byType(MultiItemChipField), findsOneWidget);
    await tester.enterText(find.byType(TextField), '$_longItem\nDart; dart');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.byType(InputChip), findsNWidgets(2));
    expect(answers, isEmpty);
    await tester.enterText(find.byType(TextField), 'Flutter');
    await tester.pump();
    await tester.tap(find.text('Save answer'));
    await tester.pumpAndSettle();
    expect(answers, [
      {
        'id': 5,
        'answer': jsonEncode([_longItem, 'Dart', 'Flutter']),
      },
    ]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Attention chip_list sends chips and pending text at 320px', (
    tester,
  ) async {
    final answers = await _pump(
      tester,
      const Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
      attention: [
        {
          'id': 6,
          'kind': 'question',
          'site': 'Example',
          'needs_value': true,
          'reason': 'Areas of expertise',
          'qtype': 'chip_list',
        },
      ],
    );
    expect(find.byType(MultiItemChipField), findsOneWidget);
    await _add(tester, _longItem);
    await tester.enterText(find.byType(TextField), 'AWS, Docker');
    await tester.tap(find.text('Send'));
    await tester.pumpAndSettle();
    expect(answers, [
      {
        'id': 6,
        'value': jsonEncode([_longItem, 'AWS', 'Docker']),
      },
    ]);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
