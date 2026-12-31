import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('FunnelCard renders stages, Copilot pill, and fit bands', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: FunnelCard({
              'stages': [
                {
                  'key': 'discovered',
                  'label': 'Jobs found',
                  'count': 100,
                  'pct': 100.0,
                },
                {
                  'key': 'confirmed',
                  'label': 'Confirmed',
                  'count': 20,
                  'pct': 20.0,
                },
              ],
              'by_portal': [
                {
                  'portal': 'smartrecruiters',
                  'label': 'SmartRecruiters',
                  'attempted': 9,
                  'applied': 0,
                  'unconfirmed': 8,
                  'blocked': 1,
                  'apply_pct': 0.0,
                  'copilot_recommended': true,
                },
                {
                  'portal': 'greenhouse',
                  'label': 'Greenhouse',
                  'attempted': 10,
                  'applied': 5,
                  'unconfirmed': 2,
                  'blocked': 0,
                  'apply_pct': 50.0,
                  'copilot_recommended': false,
                },
              ],
              'by_fit': [
                {
                  'band': 'strong',
                  'label': 'Strong (70+)',
                  'jobs': 40,
                  'attempted': 20,
                  'applied': 10,
                },
                {
                  'band': 'low',
                  'label': 'Low (<50)',
                  'jobs': 15,
                  'attempted': 5,
                  'applied': 0,
                },
              ],
            }),
          ),
        ),
      ),
    );

    expect(find.text('From found to reply'), findsOneWidget);
    expect(find.text('Jobs found'), findsOneWidget);
    expect(find.text('SmartRecruiters'), findsOneWidget);
    expect(find.text('Use Copilot'), findsOneWidget);
    expect(find.text('50.0%'), findsOneWidget);
    expect(find.textContaining('Strong (70+)'), findsOneWidget);
  });
}
