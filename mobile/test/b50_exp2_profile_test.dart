import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

void _setPhoneSize(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<void> _expandRoleSection(WidgetTester tester) async {
  await openProfileDetails(tester);
  final header = find.text('Current Role & Experience');
  await tester.ensureVisible(header);
  await tester.tap(header);
  await tester.pumpAndSettle();
}

void main() {
  for (final bound in ['min_job_years', 'max_job_years']) {
    testWidgets('a saved $bound alone permits unrelated profile edits', (
      tester,
    ) async {
      _setPhoneSize(tester);
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                writes.add(jsonDecode(request.body) as Map<String, dynamic>);
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response('{"exists":false}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {'experience_years': '2'},
                    'search': {bound: 4},
                  },
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await openProfileDetails(tester);
      await tester.enterText(
        find.widgetWithText(TextField, 'Current CTC (INR)'),
        '500000',
      );
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes, [
        {
          'compensation': {'current_ctc_inr': 500000},
        },
      ]);
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets(
    'empty years field pre-fills from resume without auto-saving and saves on tap',
    (tester) async {
      _setPhoneSize(tester);
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                writes.add(jsonDecode(request.body) as Map<String, dynamic>);
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response(
                  jsonEncode({
                    'exists': true,
                    'experience': {
                      'work_years': 2,
                      'internship_years': 0.5,
                      'estimated_years': 2,
                      'internships': [
                        {'name': 'DevOps Intern', 'months': 6, 'years': 0.5},
                      ],
                      'summary':
                          'About 2 years of work experience (+ 0.5 years internship: DevOps Intern)',
                    },
                  }),
                  200,
                );
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {
                      'experience_years': '',
                      'resume_path': '/data/resume.pdf',
                    },
                    'search': {},
                  },
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await _expandRoleSection(tester);
      final expField = find.widgetWithText(TextField, 'Total Exp (Years)');
      expect(tester.widget<TextField>(expField).controller!.text, '2');
      expect(find.textContaining('Pre-filled from your resume'), findsOneWidget);
      expect(find.textContaining('DevOps Intern'), findsOneWidget);
      expect(writes, isEmpty);

      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.single['applicant'], {'experience_years': '2'});
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'filled years field shows resume estimate with Use this button and never overwrites until tapped',
    (tester) async {
      _setPhoneSize(tester);
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                writes.add(jsonDecode(request.body) as Map<String, dynamic>);
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response(
                  jsonEncode({
                    'exists': true,
                    'experience': {
                      'work_years': 3.5,
                      'internship_years': 0,
                      'estimated_years': 3.5,
                      'internships': [],
                    },
                  }),
                  200,
                );
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {
                      'experience_years': '1',
                      'resume_path': '/data/resume.pdf',
                    },
                    'search': {},
                  },
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await _expandRoleSection(tester);
      final expField = find.widgetWithText(TextField, 'Total Exp (Years)');
      expect(tester.widget<TextField>(expField).controller!.text, '1');
      expect(find.textContaining('Your resume shows about 3.5 years'), findsOneWidget);
      expect(find.text('Use this'), findsOneWidget);
      expect(writes, isEmpty);

      await tester.tap(find.text('Use this'));
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(expField).controller!.text, '3.5');
      expect(writes, isEmpty);

      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.single['applicant'], {'experience_years': '3.5'});
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'experience of jobs you want saves custom range and Auto mode accurately',
    (tester) async {
      _setPhoneSize(tester);
      final writes = <Map<String, dynamic>>[];
      var savedProfile = <String, dynamic>{
        'applicant': {'experience_years': '2.5'},
        'search': {},
      };
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                final patch = jsonDecode(request.body) as Map<String, dynamic>;
                writes.add(patch);
                if (patch['search'] is Map) {
                  savedProfile['search'] = Map<String, dynamic>.from(
                    savedProfile['search'] as Map,
                  )..addAll((patch['search'] as Map).cast<String, dynamic>());
                }
                return http.Response(
                  jsonEncode({
                    'missing_profile_fields': [],
                    'experience_recheck': {'restored': 2, 'skipped': 1},
                  }),
                  200,
                );
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response('{"exists":false}', 200);
              }
              return http.Response(
                jsonEncode({'profile': savedProfile, 'yaml': ''}),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await _expandRoleSection(tester);
      expect(find.text('Experience of jobs you want'), findsOneWidget);
      expect(find.text('Auto (from your years)'), findsOneWidget);

      await tester.tap(find.text('Pick a range'));
      await tester.pumpAndSettle();
      final maxField = find.widgetWithText(TextField, 'Max years');
      expect(tester.widget<TextField>(maxField).controller!.text, '4.5');
      await tester.enterText(find.widgetWithText(TextField, 'Min years'), '1');
      await tester.enterText(find.widgetWithText(TextField, 'Max years'), '5');
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.last['search'], {'min_job_years': 1, 'max_job_years': 5});
      expect(find.textContaining('2 brought back, 1 skipped'), findsOneWidget);

      await tester.tap(find.text('Auto (from your years)'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.last['search'], {
        'min_job_years': null,
        'max_job_years': null,
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('custom job years range rejects out-of-range or inverted values', (
    tester,
  ) async {
    _setPhoneSize(tester);
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      testApp(
        const ProfileEditorScreen(),
        client: testClient(
          handler: (request) async {
            if (request.method == 'PATCH') {
              writes.add(jsonDecode(request.body) as Map<String, dynamic>);
              return http.Response('{"missing_profile_fields":[]}', 200);
            }
            if (request.url.path.contains('form-questions')) {
              return http.Response('{"questions":[]}', 200);
            }
            if (request.url.path == '/api/v1/resume') {
              return http.Response('{"exists":false}', 200);
            }
            return http.Response(
              jsonEncode({
                'profile': {
                  'applicant': {'experience_years': '2'},
                  'search': {'min_job_years': 1, 'max_job_years': 4},
                },
                'yaml': '',
              }),
              200,
            );
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await _expandRoleSection(tester);
    await tester.enterText(find.widgetWithText(TextField, 'Min years'), '6');
    await tester.enterText(find.widgetWithText(TextField, 'Max years'), '3');
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    expect(
      find.textContaining('Min years cannot be greater than max years'),
      findsWidgets,
    );

    await tester.enterText(find.widgetWithText(TextField, 'Min years'), '0');
    await tester.enterText(find.widgetWithText(TextField, 'Max years'), '31');
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    expect(find.textContaining('between 0 and 30'), findsWidgets);
    await tester.enterText(find.widgetWithText(TextField, 'Min years'), '');
    await tester.enterText(find.widgetWithText(TextField, 'Max years'), '');
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    expect(find.textContaining('Enter a limit or choose Auto'), findsWidgets);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'legacy profile without min or max keys does not add them when saving unrelated field',
    (tester) async {
      _setPhoneSize(tester);
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'PATCH') {
                writes.add(jsonDecode(request.body) as Map<String, dynamic>);
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response('{"exists":false}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {'experience_years': '2'},
                    'search': {'experience_years_filter': '0-2'},
                  },
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await openProfileDetails(tester);
      await tester.enterText(
        find.widgetWithText(TextField, 'Current CTC (INR)'),
        '500000',
      );
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.single, {
        'compensation': {'current_ctc_inr': 500000},
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'legacy profile without min or max shows the current limit honestly, not Auto',
    (tester) async {
      _setPhoneSize(tester);
      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.url.path == '/api/v1/resume') {
                return http.Response('{"exists":false}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {'experience_years': '2'},
                    'search': {'experience_years_filter': '0-2'},
                  },
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await _expandRoleSection(tester);
      ChoiceChip chip(String label) => tester.widget<ChoiceChip>(
        find.widgetWithText(ChoiceChip, label),
      );
      expect(chip('Auto (from your years)').selected, isFalse);
      expect(chip('Pick a range').selected, isFalse);
      expect(
        find.text('Using your current limit. Pick one to change it.'),
        findsOneWidget,
      );
      expect(find.textContaining('your years + 2'), findsNothing);

      await tester.tap(find.text('Auto (from your years)'));
      await tester.pumpAndSettle();
      expect(chip('Auto (from your years)').selected, isTrue);
      expect(find.textContaining('your years + 2'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
