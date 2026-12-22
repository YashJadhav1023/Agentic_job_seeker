import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const posting = 'https://www.naukri.com/job-listings-devops-acme-pune-123';
const reviewJob = <String, dynamic>{
  'job_id': 42,
  'title': 'DevOps Engineer',
  'company': 'Acme',
  'platform': 'naukri',
  'need': 'company_site',
  'url': posting,
  'handoff_url': posting,
  'apply_url': 'https://unverified.invalid/job',
  'reason': 'Naukri refused the server browser. Nothing was sent.',
};

void main() {
  test('does not send a phone handoff back to the blocked server', () {
    expect(canRetryReviewSelection([reviewJob]), isFalse);
    expect(canApplyToJob(reviewJob), isFalse);
    expect(jobNeedMessage(reviewJob), contains('Naukri'));
    expect(jobNeedMessage(reviewJob), isNot(contains('company site')));
    expect(canRetryReviewSelection([{...reviewJob, 'platform': 'career'}]), isTrue);
  });

  testWidgets('open the exact posting, keep it pending, then confirm explicitly', (tester) async {
    final calls = <Map<String, dynamic>>[];
    final opened = <String>[];
    final messenger = tester.binding.defaultBinaryMessenger;
    const channel = MethodChannel('plugins.flutter.io/url_launcher');
    messenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'launch');
      opened.add(call.arguments['url'] as String);
      expect(call.arguments['useWebView'], false);
      return true;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    final client = testClient(handler: (request) async {
      if (request.method == 'POST') {
        expect(request.url.path, '/api/v1/review/actions');
        calls.add(jsonDecode(request.body) as Map<String, dynamic>);
        return http.Response('{"done":[42],"skipped":[]}', 200);
      }
      return http.Response(jsonEncode({'items': [reviewJob], 'counts': {'company_site': 1}}), 200);
    });
    await tester.pumpWidget(testApp(const JobsScreen(reviewOnly: true), client: client));
    await tester.pumpAndSettle();
    expect(find.text('Apply on Naukri (1)'), findsOneWidget);
    await tester.tap(find.text('DevOps Engineer'));
    await tester.pumpAndSettle();
    expect(find.text('Retry'), findsNothing);
    expect(find.text('Apply myself'), findsNothing);
    await tester.tap(find.text('Open in Naukri'));
    await tester.pumpAndSettle();
    expect(opened, [posting]);
    expect(calls, isEmpty);
    await tester.tap(find.text('Not yet'));
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    await tester.tap(find.text('Open in Naukri'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yes, mark applied'));
    await tester.pumpAndSettle();
    expect(calls, [
      {'action': 'mark_applied', 'job_ids': [42]},
    ]);
  });

  testWidgets('failed launch keeps the job open and offers a copyable link', (tester) async {
    const channel = MethodChannel('plugins.flutter.io/url_launcher');
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(channel, (call) async => false);
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await tester.pumpWidget(testApp(Scaffold(
      body: SingleChildScrollView(
        child: ReviewWhatsNeededSection(job: reviewJob, onActionDone: () => fail('Should stay open')),
      ),
    )));
    await tester.tap(find.text('Open in Naukri'));
    await tester.pumpAndSettle();
    expect(find.text('Yes, mark applied'), findsNothing);
    expect(find.text('Copy link'), findsOneWidget);
    expect(find.text('Open in Naukri'), findsOneWidget);
  });

  testWidgets('uncertain, non-job and spoofed links never get the phone shortcut', (tester) async {
    for (final job in [
      {...reviewJob, 'need': 'check_sent'},
      {...reviewJob, 'platform': 'linkedin'},
      {...reviewJob, 'url': 'https://www.naukri.com/nlogin/login'},
      {...reviewJob, 'url': 'https://naukri.com.invalid/job-listings-test-123'},
      {...reviewJob, 'url': 'https://boss@www.naukri.com/job-listings-test-123'},
      {...reviewJob, 'handoff_url': '$posting-456'},
    ]) {
      await tester.pumpWidget(testApp(Scaffold(
        body: SingleChildScrollView(child: ReviewWhatsNeededSection(job: job, onActionDone: () {})),
      )));
      expect(find.text('Open in Naukri'), findsNothing);
    }
  });

  testWidgets('old pre-submit Naukri refusals work directly from Failed', (tester) async {
    await tester.pumpWidget(testApp(Scaffold(
      body: Builder(builder: (context) => TextButton(
        onPressed: () => showJobDetails(context, {
          'id': 42,
          'title': 'DevOps Engineer',
          'company': 'Acme',
          'url': posting,
          'application_method': 'naukri',
          'application_state': 'retryable',
          'application_outcome': {
            'status': 'error',
            'submission_attempted': false,
            'reason_code': 'access_denied',
          },
        }),
        child: const Text('Details'),
      )),
    )));
    await tester.tap(find.text('Details'));
    await tester.pumpAndSettle();
    expect(find.text('Open in Naukri'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);
    expect(find.text('Open original posting'), findsNothing);
  });
}
