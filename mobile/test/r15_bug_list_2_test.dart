import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('Submission unconfirmed sheet shows Check email button', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: ReviewWhatsNeededSection(
                job: const {
                  'id': 42,
                  'title': 'Ingénieur DevOps Orléans',
                  'company': 'Neosoft',
                  'need': 'check_sent',
                  'reason': 'The application took too long and timed out before finishing.',
                  'apply_url': 'https://example.com/job/42',
                },
                onActionDone: () {},
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Not sent'), findsOneWidget);
    expect(find.text('Check email'), findsOneWidget);
  });
}
