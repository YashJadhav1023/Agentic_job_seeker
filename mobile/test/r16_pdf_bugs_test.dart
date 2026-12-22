import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('jobNeedMessage hides misleading Why: sent on review cards', () {
    final text = jobNeedMessage(const {
      'id': 757,
      'title': 'DevOps Engineer (EDA)',
      'company': 'Agivant Technologies',
      'status': 'emailed',
      'reason': 'sent',
      'need': 'manual_review',
    });
    expect(text, isNot(contains('Why: sent')));
  });

  testWidgets('jobStageBadge flags Indeed job without apply_url as Needs employer link', (
    tester,
  ) async {
    late String badgeText;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) {
            final badge = jobStageBadge(context, const {
              'id': 806,
              'title': 'Junior DevOps Engineer (1-2 Years)',
              'company': 'Hipstersg India Private Limited',
              'status': 'scored',
              'apply_type': 'unknown',
              'url': 'https://in.indeed.com/viewjob?jk=50af1f8450e636f8',
              'apply_url': '',
            });
            badgeText = badge.$1;
            for (final extra in [
              {'url': 'https://example.org/apply?from=indeed.com'},
              {'url': 'https://indeed.com.example.org/job'},
              {'url': 'https://notindeed.com/job'},
              {'apply_url': 'https://example.org/apply'},
              {'apply_type': 'easy'},
            ]) {
              final other = jobStageBadge(context, {
                'status': 'scored',
                'url': 'https://in.indeed.com/viewjob',
                ...extra,
              });
              expect(other.$1, isNot('Needs employer link'));
            }
            return Text(badgeText);
          },
        ),
      ),
    );
    expect(badgeText, 'Needs employer link');
  });
}
