import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  Widget card(Map<String, dynamic> data) => MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(child: AutomationProgress(data)),
    ),
  );

  testWidgets('shows a target without inventing a baseline', (tester) async {
    await tester.pumpWidget(card({}));
    expect(find.text('98% target'), findsOneWidget);
    expect(find.textContaining('No completed live attempts'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNothing);
  });

  testWidgets(
    'counts confirmed jobs separately from model replies at phone width',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 600));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        card({
          'jobs': 20,
          'hands_free': 15,
          'blocked': 2,
          'review': 1,
          'unconfirmed': 1,
          'assisted': 1,
          'model_answered': 12,
          'model_unused': 6,
          'model_unknown': 2,
          'other_by_state': {'closed': 1},
        }),
      );
      expect(find.text('75.0%'), findsOneWidget);
      expect(find.text('98% target'), findsOneWidget);
      await tester.tap(find.text('What happened to the rest'));
      await tester.pumpAndSettle();
      Finder line(String label, String value) => find.ancestor(
        of: find.text(value),
        matching: find.ancestor(
          of: find.text(label),
          matching: find.byType(Row),
        ),
      );
      expect(line('Blocked', '2'), findsWidgets);
      expect(line('Needs review', '1'), findsWidgets);
      expect(line('Not confirmed', '1'), findsWidgets);
      expect(find.textContaining('12 of 20'), findsOneWidget);
      expect(find.textContaining('2 activity unknown'), findsOneWidget);
      expect(line('Job closed', '1'), findsWidgets);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('does not round up to the goal', (tester) async {
    await tester.pumpWidget(card({'jobs': 99, 'hands_free': 97}));
    expect(find.text('97.9%'), findsOneWidget);
    expect(find.text('98% target'), findsOneWidget);
  });
}
