import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('job card and job details show one experience line when stated', (
    tester,
  ) async {
    final job = <String, dynamic>{
      'id': 1,
      'title': 'DevOps Engineer',
      'company': 'Acme',
      'location': 'Pune',
      'source': 'linkedin',
      'score': 78,
      'status': 'scored',
      'matched': const ['Kubernetes'],
      'experience': const {
        'min_years': 3,
        'max_years': null,
        'label': '3+ years',
        'owner_years': 1,
        'text': 'Asks 3+ years - you have 1',
      },
    };

    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(body: JobCard(job: job)),
        ),
      ),
    );
    expect(find.textContaining('Asks 3+ years - you\u00a0have\u00a01'), findsOneWidget);

    await tester.tap(find.text('DevOps Engineer'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Asks 3+ years - you\u00a0have\u00a01'), findsNWidgets(2));
  });

  testWidgets('job card hides experience line when JD states no years', (
    tester,
  ) async {
    final job = <String, dynamic>{
      'id': 2,
      'title': 'Cloud Engineer',
      'company': 'Beta',
      'location': 'Pune',
      'source': 'linkedin',
      'score': 82,
      'status': 'scored',
      'matched': const ['Terraform'],
      'experience': const {
        'min_years': null,
        'max_years': null,
        'label': '',
        'owner_years': 1,
        'text': '',
      },
    };

    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(body: JobCard(job: job)),
        ),
      ),
    );
    expect(find.textContaining('Asks '), findsNothing);
    expect(find.textContaining('you have '), findsNothing);
  });
}
