import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'application_flow_test.dart' show confirmPreview;
import 'ui_regression_test.dart' show testApp, testClient;

Map<String, dynamic> _reviewResponse({List<Map<String, dynamic>>? items}) {
  final list =
      items ??
      [
        {
          'job_id': 452,
          'task_id': 544,
          'title': 'Site Reliability Engineer',
          'company': 'Example Co',
          'platform': 'career',
          'url': 'https://example.com/job/452',
          'apply_url': 'https://example.com/apply/452',
          'need': 'answer',
          'reason': 'The bot needs 2 answers to finish this form.',
          'detail': 'required Greenhouse fields not answerable: Notice period',
          'questions': [
            {
              'id': 31,
              'question': 'Notice period (days)',
              'options': <String>[],
              'answer': null,
            },
            {
              'id': 32,
              'question': 'Work authorization',
              'options': ['Yes', 'No'],
              'answer': null,
            },
          ],
          'screenshot': null,
          'updated_at': '2026-12-16T09:45:00+05:30',
        },
        {
          'job_id': 461,
          'task_id': 550,
          'title': 'Platform Engineer',
          'company': 'Cloud Labs',
          'platform': 'linkedin',
          'url': 'https://example.com/job/461',
          'apply_url': null,
          'need': 'check_sent',
          'reason': 'The site did not confirm if your application was sent.',
          'detail': 'submit button clicked, confirmation banner not detected',
          'questions': <Map<String, dynamic>>[],
          'screenshot': null,
          'updated_at': '2026-12-16T09:40:00+05:30',
        },
        {
          'job_id': 462,
          'task_id': 551,
          'title': 'Backend Engineer',
          'company': 'Acme Corp',
          'platform': 'career',
          'url': 'https://example.com/job/462',
          'apply_url': 'https://example.com/apply/462',
          'need': 'company_site',
          'reason': 'This role requires applying on the company site.',
          'detail': 'external ATS redirect',
          'questions': <Map<String, dynamic>>[],
          'screenshot': null,
          'updated_at': '2026-12-16T09:35:00+05:30',
        },
        {
          'job_id': 463,
          'task_id': 552,
          'title': 'Security Engineer',
          'company': 'Shield Inc',
          'platform': 'indeed',
          'url': 'https://example.com/job/463',
          'apply_url': null,
          'need': 'human_check',
          'reason': 'A CAPTCHA check blocked the bot.',
          'detail': 'turnstile challenge',
          'questions': <Map<String, dynamic>>[],
          'screenshot': null,
          'updated_at': '2026-12-16T09:30:00+05:30',
        },
        {
          'job_id': 464,
          'task_id': 553,
          'title': 'DevOps Engineer',
          'company': 'Pipe Co',
          'platform': 'naukri',
          'url': 'https://example.com/job/464',
          'apply_url': null,
          'need': 'sign_in',
          'reason': 'Your Naukri session needs sign-in.',
          'detail': 'login_required',
          'questions': <Map<String, dynamic>>[],
          'screenshot': null,
          'updated_at': '2026-12-16T09:25:00+05:30',
        },
        {
          'job_id': 465,
          'task_id': 554,
          'title': 'Systems Engineer',
          'company': 'Core Ltd',
          'platform': 'career',
          'url': 'https://example.com/job/465',
          'apply_url': null,
          'need': 'error',
          'reason': 'The page timed out before loading.',
          'detail': 'TimeoutError 30000ms',
          'questions': <Map<String, dynamic>>[],
          'screenshot': null,
          'updated_at': '2026-12-16T09:20:00+05:30',
        },
      ];

  final counts = <String, int>{
    'answer': 0,
    'check_sent': 0,
    'company_site': 0,
    'human_check': 0,
    'sign_in': 0,
    'error': 0,
  };
  for (final item in list) {
    final need = item['need'] as String;
    counts[need] = (counts[need] ?? 0) + 1;
  }
  return {'counts': counts, 'items': list};
}

void main() {
  test(
    'ApiClient.review and reviewAction build the expected requests',
    () async {
      final requests = <http.Request>[];
      final client = testClient(
        handler: (request) async {
          requests.add(request);
          if (request.url.path == '/api/v1/review') {
            return http.Response(jsonEncode(_reviewResponse()), 200);
          }
          if (request.url.path == '/api/v1/review/actions') {
            return http.Response(
              jsonEncode({
                'done': [452],
                'skipped': [
                  {'job_id': 461, 'reason': 'already applied'},
                ],
                'run_id': 'applications-selected-1',
              }),
              200,
            );
          }
          return http.Response('{}', 404);
        },
      );

      final review = await client.review();
      expect(review['items'], hasLength(6));
      expect(requests.last.method, 'GET');
      expect(requests.last.url.path, '/api/v1/review');
      expect(requests.last.headers['Authorization'], 'Bearer test-token');

      final retryRes = await client.reviewAction('retry', [
        452,
        461,
      ], dryRun: true);
      expect(retryRes['done'], [452]);
      expect(requests.last.method, 'POST');
      expect(requests.last.url.path, '/api/v1/review/actions');
      expect(requests.last.headers['Authorization'], 'Bearer test-token');
      expect(jsonDecode(requests.last.body), {
        'action': 'retry',
        'job_ids': [452, 461],
        'dry_run': true,
      });

      await client.reviewAction('mark_applied', [452]);
      expect(jsonDecode(requests.last.body), {
        'action': 'mark_applied',
        'job_ids': [452],
      });
    },
  );

  testWidgets(
    'needs-review screen groups jobs under need headers with counts',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/review') {
            return http.Response(jsonEncode(_reviewResponse()), 200);
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        testApp(const JobsScreen(reviewOnly: true), client: client),
      );
      await tester.pumpAndSettle();

      final headers = find.byWidgetPredicate(
        (w) => '${w.key}'.contains('review-group-toggle:'),
      );
      expect(
        find.descendant(
          of: headers,
          matching: find.textContaining('Answer questions'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: headers,
          matching: find.textContaining('Check if it was sent'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: headers,
          matching: find.textContaining('Apply on company site'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: headers,
          matching: find.textContaining('Human check'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(of: headers, matching: find.textContaining('Sign in')),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: headers,
          matching: find.textContaining('Something went wrong'),
        ),
        findsOneWidget,
      );

      expect(find.text('Site Reliability Engineer'), findsOneWidget);
      expect(find.text('Platform Engineer'), findsOneWidget);
      // Every row has its box once he starts to select.
      expect(find.byType(NrCheck), findsNothing);
      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      expect(find.byType(NrCheck), findsNWidgets(6));
    },
  );

  testWidgets(
    'selection bar shows only valid actions and calls reviewAction with right ids',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var reviewFetches = 0;
      final actionBodies = <Map<String, dynamic>>[];
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/review') {
            reviewFetches++;
            return http.Response(
              jsonEncode(
                _reviewResponse(
                  items: (_reviewResponse()['items'] as List)
                      .take(2)
                      .cast<Map<String, dynamic>>()
                      .toList(),
                ),
              ),
              200,
            );
          }
          if (request.url.path == '/api/v1/review/actions') {
            actionBodies.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response(
              jsonEncode({
                'done': [461],
                'skipped': [
                  {'job_id': 999, 'reason': 'already applied'},
                ],
                'run_id': null,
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
      expect(reviewFetches, 1);

      // Select answer job (452).
      await tester.longPress(find.text('Site Reliability Engineer'));
      await tester.pumpAndSettle();

      expect(find.text('1 selected'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
      expect(find.text('Mark applied'), findsOneWidget);
      expect(find.text('Skip'), findsOneWidget);
      expect(find.text('Not sent'), findsNothing);

      // Also select check_sent job (461) -> Retry and Not sent both hidden.
      await tester.tap(find.text('Platform Engineer'));
      await tester.pumpAndSettle();

      expect(find.text('2 selected'), findsOneWidget);
      expect(find.text('Retry'), findsNothing);
      expect(find.text('Not sent'), findsNothing);
      expect(find.text('Mark applied'), findsOneWidget);
      expect(find.text('Skip'), findsOneWidget);

      // Unselect answer job (452) -> only check_sent (461) remains: Not sent shown, Retry hidden.
      await tester.tap(find.text('Site Reliability Engineer'));
      await tester.pumpAndSettle();

      expect(find.text('1 selected'), findsOneWidget);
      expect(find.text('Not sent'), findsOneWidget);
      expect(find.text('Retry'), findsNothing);

      await tester.tap(find.text('Not sent'));
      await tester.pumpAndSettle();
      expect(actionBodies, isEmpty);
      expect(find.textContaining('duplicate protection'), findsOneWidget);
      await tester.tap(find.text('Still unsure'));
      await tester.pumpAndSettle();
      expect(actionBodies, isEmpty);
      await tester.tap(find.text('Not sent'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Confirm not sent'));
      await tester.pumpAndSettle();

      expect(actionBodies.single, {
        'action': 'not_applied',
        'job_ids': [461],
        'task_ids': {'461': 550},
      });
      expect(
        find.textContaining('1 done, 1 skipped: already applied'),
        findsOneWidget,
      );
      expect(reviewFetches, 2);

      // Select answer job (452) and tap Retry -> asks Preview or Live, then calls retry.
      await tester.longPress(find.text('Site Reliability Engineer'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      await confirmPreview(tester);

      expect(actionBodies.last, {
        'action': 'retry',
        'job_ids': [452],
        'dry_run': true,
      });
    },
  );

  testWidgets(
    'job sheet shows what is needed, questions, actions, and Save and retry saves answers then retries',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final calls = <String>[];
      final answerPayloads = <Map<String, dynamic>>[];
      final actionPayloads = <Map<String, dynamic>>[];

      final client = testClient(
        handler: (request) async {
          calls.add('${request.method} ${request.url.path}');
          if (request.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode(
                _reviewResponse(
                  items: [
                    (_reviewResponse()['items'] as List).first
                        as Map<String, dynamic>,
                  ],
                ),
              ),
              200,
            );
          }
          if (request.url.path == '/api/v1/form-questions/answer') {
            answerPayloads.add(
              jsonDecode(request.body) as Map<String, dynamic>,
            );
            return http.Response(jsonEncode({'saved': true}), 200);
          }
          if (request.url.path == '/api/v1/review/actions') {
            actionPayloads.add(
              jsonDecode(request.body) as Map<String, dynamic>,
            );
            return http.Response(
              jsonEncode({
                'done': [452],
                'skipped': <Map<String, dynamic>>[],
                'run_id': 'applications-selected-2',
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

      await tester.tap(find.text('Site Reliability Engineer'));
      await tester.pumpAndSettle();

      expect(
        find.textContaining('2 questions. We never guess your answers.'),
        findsOneWidget,
      );
      // That line already says how many answers the form needs.
      expect(
        find.descendant(
          of: find.byType(BottomSheet),
          matching: find.text('The bot needs 2 answers to finish this form.'),
        ),
        findsNothing,
      );
      expect(find.text('Notice period (days)'), findsOneWidget);
      expect(find.text('Work authorization'), findsOneWidget);
      expect(find.widgetWithText(NrChoiceGrid<String>, 'Yes'), findsOneWidget);
      expect(find.widgetWithText(NrChoiceGrid<String>, 'No'), findsOneWidget);
      expect(
        find.textContaining(
          'Each answer will be saved only for its matching company, country, or general field.',
        ),
        findsOneWidget,
      );
      expect(find.text('Save and apply'), findsOneWidget);
      expect(find.text('Apply myself'), findsNothing);
      expect(find.text('Mark applied'), findsNothing);
      expect(find.text('Skip this job'), findsOneWidget);
      expect(find.text('Details'), findsOneWidget);

      // Expand Details to verify detail text is shown.
      await tester.ensureVisible(find.text('Details'));
      await tester.tap(find.text('Details'));
      await tester.pumpAndSettle();
      expect(
        find.text('required Greenhouse fields not answerable: Notice period'),
        findsOneWidget,
      );

      // Fill text answer and select choice chip.
      final textField = find.byKey(const ValueKey('review-question-answer-31'));
      await tester.ensureVisible(textField);
      await tester.enterText(textField, '30');

      await tester.ensureVisible(
        find.descendant(
          of: find.byType(NrChoiceGrid<String>),
          matching: find.text('Yes'),
        ),
      );
      await tester.tap(
        find.descendant(
          of: find.byType(NrChoiceGrid<String>),
          matching: find.text('Yes'),
        ),
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Save and apply'));
      await tester.tap(find.text('Save and apply'));
      await tester.pumpAndSettle();
      // Like the list's Retry, the sheet asks Preview or Live before anything is saved or sent.
      await confirmPreview(tester);

      expect(answerPayloads, [
        {'id': 31, 'answer': '30'},
        {'id': 32, 'answer': 'Yes'},
      ]);
      expect(actionPayloads.single, {
        'action': 'retry',
        'job_ids': [452],
        'dry_run': true,
      });
      final answerIdx = calls.indexOf('POST /api/v1/form-questions/answer');
      final actionIdx = calls.indexOf('POST /api/v1/review/actions');
      expect(answerIdx, lessThan(actionIdx));
    },
  );

  testWidgets(
    'screenshot attaches Authorization header only for same-origin URLs',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      Future<void> pumpSheetWithScreenshot(String screenshot) async {
        final item = Map<String, dynamic>.from(
          (_reviewResponse()['items'] as List).first as Map<String, dynamic>,
        );
        item['screenshot'] = screenshot;
        final client = testClient(
          handler: (request) async {
            if (request.url.path == '/api/v1/review') {
              return http.Response(
                jsonEncode(_reviewResponse(items: [item])),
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
        await tester.tap(find.text('Site Reliability Engineer'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Details'));
        await tester.tap(find.text('Details'));
        await tester.pumpAndSettle();
      }

      // External URL: must NOT include Authorization header
      await pumpSheetWithScreenshot('https://evil.example.com/shot.png');
      final externalImage = tester.widget<Image>(find.byType(Image).first);
      expect(externalImage.image, isA<NetworkImage>());
      final externalProvider = externalImage.image as NetworkImage;
      expect(externalProvider.url, 'https://evil.example.com/shot.png');
      expect(
        externalProvider.headers?.containsKey('Authorization') ?? false,
        isFalse,
      );

      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      // Relative path: resolves against client.baseUrl and MUST include Authorization header
      await pumpSheetWithScreenshot('/api/v1/screenshots/452.png');
      final localImage = tester.widget<Image>(find.byType(Image).first);
      expect(localImage.image, isA<NetworkImage>());
      final localProvider = localImage.image as NetworkImage;
      expect(
        localProvider.url,
        'https://example.invalid/api/v1/screenshots/452.png',
      );
      expect(localProvider.headers?['Authorization'], 'Bearer test-token');
    },
  );

  testWidgets(
    'N14: filtering out a selected review item reconciles selection so Skip sends only visible id',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final actionBodies = <Map<String, dynamic>>[];
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/review') {
            return http.Response(jsonEncode(_reviewResponse()), 200);
          }
          if (request.url.path == '/api/v1/review/actions') {
            actionBodies.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response(
              jsonEncode({
                'done': [462],
                'skipped': [],
                'run_id': null,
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

      await tester.tap(find.byKey(const ValueKey('jobs-search')));
      await tester.pumpAndSettle();
      // Select first review item (452: Site Reliability Engineer at Example Co).
      await tester.longPress(find.text('Site Reliability Engineer'));
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);

      // Filter so 452 is hidden and 462 (Backend Engineer at Acme Corp) stays visible.
      final filterField = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.hintText == 'Search these jobs',
      );
      await tester.enterText(filterField, 'Acme');
      await tester.pumpAndSettle();

      expect(find.text('Site Reliability Engineer'), findsNothing);
      expect(find.text('Backend Engineer'), findsOneWidget);
      expect(find.textContaining('selected'), findsNothing);

      // Select visible item 462 and tap Skip.
      await tester.longPress(find.text('Backend Engineer'));
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);

      await tester.tap(find.text('Skip'));
      await tester.pumpAndSettle();

      expect(actionBodies.single, {
        'action': 'skip',
        'job_ids': [462],
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'long free-text questions render full wrapped text above input and empty-question detail is visible without expanding',
    (tester) async {
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      const longQ =
          'During this application process I agree to use only my own work and honest experience without assistance.';
      const timeoutDetail =
          'The form waited for your answer to "Device Type*" past the 360 s job limit. Answer it in the app, then retry this posting.';
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode(
                _reviewResponse(
                  items: [
                    {
                      'job_id': 701,
                      'task_id': 901,
                      'title': 'Cloud Engineer',
                      'company': 'Canonical',
                      'platform': 'career',
                      'url': 'https://example.com/701',
                      'apply_url': 'https://example.com/701',
                      'need': 'answer',
                      'reason': 'The bot needs 1 answer to finish this form.',
                      'detail':
                          'required Greenhouse fields not answerable: $longQ',
                      'questions': [
                        {
                          'id': 5,
                          'question': longQ,
                          'options': <String>[],
                          'answer': null,
                        },
                      ],
                      'screenshot': null,
                      'updated_at': '2026-12-18T18:00:00+05:30',
                    },
                    {
                      'job_id': 702,
                      'task_id': 902,
                      'title': 'SRE',
                      'company': 'NTT DATA',
                      'platform': 'career',
                      'url': 'https://example.com/702',
                      'apply_url': null,
                      'need': 'answer',
                      'reason':
                          'The bot needs your answers to finish this form.',
                      'detail': timeoutDetail,
                      'can_reopen_form': true,
                      'questions': <Map<String, dynamic>>[],
                      'screenshot': null,
                      'updated_at': '2026-12-18T17:55:00+05:30',
                    },
                  ],
                ),
              ),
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

      // Open job 701: full question must be a Text widget above the TextField (not labelText).
      expect(find.text('Answer questions (1)'), findsOneWidget);
      expect(find.text('Apply on company site (1)'), findsOneWidget);
      await tester.tap(find.text('Cloud Engineer'));
      await tester.pumpAndSettle();
      // The row behind shows the same question on one line; this is the sheet's.
      expect(
        find.descendant(
          of: find.byType(BottomSheet),
          matching: find.text(longQ),
        ),
        findsOneWidget,
      );
      final tf = tester.widget<TextField>(
        find.byKey(const ValueKey('review-question-answer-5')),
      );
      expect(tf.decoration?.labelText, isNull);

      // Dismiss and open job 702: detail text must be visible without tapping Details.
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();
      await tester.tap(find.text('SRE'));
      await tester.pumpAndSettle();
      expect(find.text(timeoutDetail), findsOneWidget);
      expect(find.text('Reopen form'), findsOneWidget);
      await tester.ensureVisible(find.text('Reopen form'));
      await tester.tap(find.text('Reopen form'));
      await tester.pumpAndSettle();
      expect(find.text('Apply to this job'), findsOneWidget);
    },
  );

  testWidgets(
    'tapping a Needs an answer job in JobsScreen shows Review questions directly',
    (tester) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      const qText =
          'When are you available to start working on a full-time basis?*';
      final client = testClient(
        handler: (request) async {
          if (request.url.path == '/api/v1/tools/list_jobs') {
            return http.Response(
              jsonEncode({
                'tool': 'list_jobs',
                'is_error': false,
                'result': {
                  'jobs': [
                    {
                      'id': 543,
                      'title': 'Devops Engineer (Azure)',
                      'company': 'Particle41',
                      'location': 'Argentina - Remote',
                      'status': 'requires_input',
                      'application_state': 'requires_input',
                      'source': 'careerops',
                      'url': 'https://example.com/543',
                    },
                  ],
                  'total': 1,
                  'has_more': false,
                },
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/review') {
            return http.Response(
              jsonEncode(
                _reviewResponse(
                  items: [
                    {
                      'job_id': 543,
                      'task_id': 885,
                      'title': 'Devops Engineer (Azure)',
                      'company': 'Particle41',
                      'platform': 'career',
                      'url': 'https://example.com/543',
                      'apply_url': 'https://example.com/543',
                      'need': 'answer',
                      'reason':
                          'Check your saved answer for this form, then retry.',
                      'detail': 'required Greenhouse fields not answerable: When are you available to start working on a full-time basis',
                      'questions': [
                        {
                          'id': 58,
                          'question': qText,
                          'options': <String>[],
                          'answer': '15 days notice period',
                        },
                      ],
                      'screenshot': null,
                      'updated_at': '2026-12-18T18:00:00+05:30',
                    },
                  ],
                ),
              ),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await tester.pumpWidget(
        testApp(
          const JobsScreen(),
          client: client,
          jobs: (_) async => {
            'jobs': [
              {
                'id': 543,
                'title': 'Devops Engineer (Azure)',
                'company': 'Particle41',
                'location': 'Argentina - Remote',
                'status': 'requires_input',
                'application_state': 'requires_input',
                'source': 'careerops',
                'url': 'https://example.com/543',
              },
            ],
            'total': 1,
            'has_more': false,
          },
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Devops Engineer (Azure)'));
      await tester.pumpAndSettle();

      expect(
        find.textContaining(
          RegExp(r'^\d+ questions?\. We never guess your answers\.$'),
        ),
        findsOneWidget,
      );
      // The row behind shows the same question on one line; this is the sheet's.
      expect(
        find.descendant(
          of: find.byType(BottomSheet),
          matching: find.text(qText),
        ),
        findsOneWidget,
      );
      expect(find.text('15 days notice period'), findsOneWidget);
      expect(find.text('Save and apply'), findsOneWidget);
    },
  );
}
