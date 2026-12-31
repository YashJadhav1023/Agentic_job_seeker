import 'dart:convert';

import 'package:agentic_job_seeker/models/profile_patch.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/recruiter_inbox_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;
import 'field_finder.dart';

void main() {
  testWidgets('failed profile read shows retry and cannot save empty profile', (
    tester,
  ) async {
    var attempts = 0;
    var writes = 0;
    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            if (request.method == 'PATCH') writes++;
            if (request.url.path.contains('form-questions')) {
              return http.Response('{"questions":[]}', 200);
            }
            attempts++;
            if (attempts == 1) {
              return http.Response('{"error":"Unavailable"}', 503);
            }
            return http.Response(
              '{"profile":{"safety":{"confirmed_by_user":false}},"yaml":""}',
              200,
            );
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Try again'), findsOneWidget);
    expect(find.text('Enable live emails and applications'), findsNothing);
    expect(find.text('Save profile'), findsNothing);
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Enable live emails and applications'), findsOneWidget);
    expect(find.text('Try again'), findsNothing);
    // Nothing to save until something is changed.
    expect(find.text('Save profile'), findsNothing);
    expect(writes, 0);
    await tester.pumpWidget(const SizedBox());
  });

  test(
    'optional numeric facts preserve unknown values and reject invalid numbers',
    () {
      expect(optionalProfileInteger('', 'Salary'), isNull);
      expect(optionalProfileInteger('₹ 6,00,000', 'Salary'), 600000);
      for (final value in ['unknown', '-1', '1.5']) {
        expect(
          () => optionalProfileInteger(value, 'Salary'),
          throwsFormatException,
        );
      }
      for (final value in ['NaN', 'Infinity', '-1']) {
        expect(
          () => optionalProfileNumber(value, 'Experience'),
          throwsFormatException,
        );
      }
      expect(
        changedProfileFields(
          {
            'compensation': {
              'notice_period_days': 30,
              'expected_ctc_inr': null,
            },
            'search': {
              'skills': ['Dart'],
            },
          },
          {
            'compensation': {
              'notice_period_days': null,
              'expected_ctc_inr': null,
            },
            'search': {
              'skills': ['Dart'],
            },
          },
        ),
        {
          'compensation': {'notice_period_days': null},
        },
      );
    },
  );

  testWidgets(
    'profile leaves unknown facts blank and saves only valid changed fields',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1100);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                writes.add(jsonDecode(request.body) as Map<String, dynamic>);
                return http.Response(
                  jsonEncode({'missing_profile_fields': []}),
                  200,
                );
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {'name': 'Fixture candidate'},
                  },
                  'yaml': 'applicant: {}',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await openProfileDetails(tester);
      final salary = fieldLabelled('Current CTC (INR)');
      final notice = fieldLabelled('Notice period (days)');
      expect(tester.widget<TextField>(salary).controller!.text, isEmpty);
      expect(tester.widget<TextField>(notice).controller!.text, isEmpty);
      await tester.enterText(salary, 'not a salary');
      await saveProfile(tester);
      expect(writes, isEmpty);
      expect(
        find.textContaining('Current CTC must be a whole number'),
        findsWidgets,
      );
      await tester.enterText(salary, '600000');
      await saveProfile(tester);
      expect(writes.single, {
        'compensation': {'current_ctc_inr': 600000},
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('resume suggestions remain a preview until reviewed and saved', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final tools = <Map<String, dynamic>>[];
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path.endsWith('/resume_to_profile')) {
              tools.add(jsonDecode(request.body) as Map<String, dynamic>);
              return http.Response(
                jsonEncode({
                  'tool': 'resume_to_profile',
                  'is_error': false,
                  'result': {
                    'applied': false,
                    'suggestion': {
                      'applicant': {'headline': 'Mobile developer'},
                      'search': {
                        'skills': ['Dart'],
                      },
                    },
                  },
                }),
                200,
              );
            }
            if (request.method == 'PATCH') {
              writes.add(jsonDecode(request.body) as Map<String, dynamic>);
              return http.Response('{"missing_profile_fields":[]}', 200);
            }
            if (request.url.path.contains('form-questions')) {
              return http.Response('{"questions":[]}', 200);
            }
            return http.Response('{"profile":{},"yaml":""}', 200);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Review suggestions from resume'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Review suggestions from resume'));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Mobile developer'), findsOneWidget);
    expect(find.text('Dart'), findsOneWidget);
    expect(tools.single['apply'], isFalse);
    expect(writes, isEmpty);
    await tester.tap(find.text('Use in empty fields'));
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    await saveProfile(tester);
    expect(writes.single['applicant'], {'headline': 'Mobile developer'});
    expect(writes.single.containsKey('compensation'), isFalse);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'recruiter send requires confirmation and posts the reviewed body and attachment choice',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1100);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final sent = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          const Scaffold(
            body: RecruiterReplySheet(
              reply: {
                'id': 9,
                'status': 'pending_review',
                'subject': 'Interview availability',
                'from_email': 'recruiter@example.invalid',
                'body': 'When are you available?',
                'draft_reply':
                    'Thank you. I am available on Thursday afternoon.',
              },
            ),
          ),
          client: testClient(
            handler: (request) async {
              sent.add(request);
              return http.Response('{"ok":true}', 200);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Attach my current resume'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Attach my current resume'));
      await tester.ensureVisible(find.text('Review and send'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Review and send'));
      await tester.pump(const Duration(milliseconds: 400));
      expect(sent, isEmpty);
      expect(find.text('To: recruiter@example.invalid'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('No attachment'),
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Confirm send'));
      await tester.pumpAndSettle();
      expect(sent.single.url.path, '/api/v1/emails/replies/9/send');
      expect(jsonDecode(sent.single.body), {
        'draft': 'Thank you. I am available on Thursday afternoon.',
        'attach_resume': false,
        'expected_recipient': 'recruiter@example.invalid',
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'sent, sending and uncertain recruiter replies cannot be resent',
    (tester) async {
      for (final state in ['sent', 'sending', 'send_uncertain']) {
        await tester.pumpWidget(
          testApp(
            Scaffold(
              body: RecruiterReplySheet(
                reply: {
                  'id': 9,
                  'status': state,
                  'subject': 'Example message',
                  'from_email': 'recruiter@example.invalid',
                  'draft_reply': 'Fixture draft',
                },
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.text('Review and send'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(
          tester
              .widget<NrButton>(
                find.widgetWithText(NrButton, 'Review and send'),
              )
              .onPressed,
          isNull,
        );
        await tester.pumpWidget(const SizedBox());
      }
    },
  );
}
