import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const indeedPosting = 'https://in.indeed.com/viewjob?jk=abc123def456';
const indeedReviewJob = <String, dynamic>{
  'job_id': 77,
  'task_id': 707,
  'title': 'Platform Engineer',
  'company': 'Acme',
  'platform': 'indeed',
  'need': 'company_site',
  'url': indeedPosting,
  'handoff_url': indeedPosting,
  'apply_url': 'https://unverified.invalid/job',
  'reason': 'Indeed blocks server-side applications. Open the posting on your phone. Nothing was sent.',
};

void main() {
  test('does not send an Indeed phone handoff back to the blocked server', () {
    expect(indeedPhoneUrl(indeedReviewJob), indeedPosting);
    expect(phoneHandoffUrl(indeedReviewJob), indeedPosting);
    expect(canRetryReviewSelection([indeedReviewJob]), isFalse);
    expect(canApplyToJob(indeedReviewJob), isFalse);
    expect(jobNeedMessage(indeedReviewJob), contains('Indeed'));
    expect(jobNeedMessage(indeedReviewJob), isNot(contains('company site')));
    expect(canRetryReviewSelection([{...indeedReviewJob, 'platform': 'career'}]), isTrue);
  });

  testWidgets('open the exact Indeed posting, keep pending, then confirm explicitly', (tester) async {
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
      if (request.method == 'POST' && request.url.path == '/api/v1/review/actions') {
        calls.add(jsonDecode(request.body) as Map<String, dynamic>);
        return http.Response('{"done":[77],"skipped":[]}', 200);
      }
      if (request.method == 'POST' && request.url.path == '/api/v1/conversion/opened') {
        return http.Response('{"ok":true}', 200);
      }
      return http.Response(jsonEncode({'items': [indeedReviewJob], 'counts': {'company_site': 1}}), 200);
    });
    await tester.pumpWidget(testApp(const JobsScreen(reviewOnly: true), client: client));
    await tester.pumpAndSettle();
    expect(find.text('Apply on Indeed (1)'), findsOneWidget);
    await tester.tap(find.text('Platform Engineer'));
    await tester.pumpAndSettle();
    expect(find.text('Retry'), findsNothing);
    expect(find.text('Apply myself'), findsNothing);
    await tester.tap(find.text('Open in Indeed'));
    await tester.pumpAndSettle();
    expect(opened, [indeedPosting]);
    expect(calls, isEmpty);
    await tester.tap(find.text('Not yet'));
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    await tester.tap(find.text('Open in Indeed'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yes, mark applied'));
    await tester.pumpAndSettle();
    expect(calls, [
      {'action': 'mark_applied', 'job_ids': [77]},
    ]);
  });

  testWidgets('failed launch keeps Indeed job open with copy link', (tester) async {
    const channel = MethodChannel('plugins.flutter.io/url_launcher');
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(channel, (call) async => false);
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await tester.pumpWidget(testApp(Scaffold(
      body: SingleChildScrollView(
        child: ReviewWhatsNeededSection(
          job: indeedReviewJob,
          onActionDone: () => fail('Should stay open'),
        ),
      ),
    )));
    await tester.tap(find.text('Open in Indeed'));
    await tester.pumpAndSettle();
    expect(find.text('Yes, mark applied'), findsNothing);
    expect(find.text('Copy link'), findsOneWidget);
    expect(find.text('Open in Indeed'), findsOneWidget);
  });

  testWidgets('spoofed, non-viewjob, and uncertain Indeed links never get phone shortcut', (tester) async {
    for (final job in [
      {...indeedReviewJob, 'need': 'check_sent'},
      {...indeedReviewJob, 'platform': 'linkedin'},
      {...indeedReviewJob, 'url': 'https://in.indeed.com/jobs?q=devops'},
      {...indeedReviewJob, 'url': 'https://in.indeed.com/rc/clk?jk=abc123def456'},
      {...indeedReviewJob, 'url': 'https://indeed.com.invalid/viewjob?jk=abc123def456'},
      {...indeedReviewJob, 'url': 'https://boss@in.indeed.com/viewjob?jk=abc123def456'},
      {...indeedReviewJob, 'url': 'https://in.indeed.com/viewjob?jk=short'},
      {...indeedReviewJob, 'handoff_url': 'https://in.indeed.com/viewjob?jk=other999999'},
      {...indeedReviewJob, 'handoff_url': ''},
      {...indeedReviewJob, 'url': 'https://@in.indeed.com/viewjob?jk=abc123def456', 'handoff_url': 'https://@in.indeed.com/viewjob?jk=abc123def456'},
      {...indeedReviewJob, 'url': 'https://in.indeed.com/viewjob//?jk=abc123def456', 'handoff_url': 'https://in.indeed.com/viewjob//?jk=abc123def456'},
    ]) {
      await tester.pumpWidget(testApp(Scaffold(
        body: SingleChildScrollView(child: ReviewWhatsNeededSection(job: job, onActionDone: () {})),
      )));
      expect(find.text('Open in Indeed'), findsNothing);
    }
  });

  testWidgets('groups Naukri, Indeed and company site separately with accurate count', (tester) async {
    tester.view.physicalSize = const Size(800, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    const naukriPosting = 'https://www.naukri.com/job-listings-sre-acme-123';
    final items = [
      {
        ...indeedReviewJob,
        'job_id': 1,
      },
      {
        'job_id': 2,
        'title': 'SRE Naukri',
        'company': 'Acme',
        'platform': 'naukri',
        'need': 'company_site',
        'url': naukriPosting,
        'handoff_url': naukriPosting,
      },
      {
        'job_id': 3,
        'title': 'Cloud Company',
        'company': 'Beta',
        'platform': 'career',
        'need': 'company_site',
        'url': 'https://beta.example/jobs/1',
      },
    ];
    final client = testClient(
      handler: (_) async => http.Response(
        jsonEncode({'items': items, 'counts': {'company_site': 3}}),
        200,
      ),
    );
    await tester.pumpWidget(testApp(const JobsScreen(reviewOnly: true), client: client));
    await tester.pumpAndSettle();
    expect(find.text('Apply on Naukri (1)'), findsOneWidget);
    expect(find.text('Apply on Indeed (1)'), findsOneWidget);
    expect(find.text('Apply on company site (1)'), findsOneWidget);
  });

  testWidgets('renders cleanly at 320px in light and dark theme', (tester) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
      await tester.pumpWidget(testApp(
        Theme(
          data: theme,
          child: Scaffold(
            body: SingleChildScrollView(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: ReviewWhatsNeededSection(
                  job: indeedReviewJob,
                  onActionDone: () {},
                ),
              ),
            ),
          ),
        ),
      ));
      await tester.pumpAndSettle();
      expect(find.text('Open in Indeed'), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });
}
