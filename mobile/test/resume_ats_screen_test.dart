import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/resume_ats_screen.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets(
    'ATS checks whole resume without keywords and shows score, breakdown, fixes, and roles',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      var calls = 0;
      await tester.pumpWidget(
        testApp(
          const ResumeAtsScreen(),
          client: testClient(
            handler: (request) async {
              calls++;
              expect(request.url.path, '/api/v1/resume/ats');
              expect(request.body, isNot(contains('filename=')));
              return http.Response(
                jsonEncode({
                  'source': 'saved',
                  'readable': true,
                  'score': 78,
                  'pages': 1,
                  'words': 420,
                  'chars': 2600,
                  'keyword_coverage_pct': null,
                  'breakdown': [
                    {
                      'key': 'contact',
                      'part': 'Contact details',
                      'points': 7,
                      'max': 10,
                      'reason': 'Missing LinkedIn or GitHub link.',
                    },
                    {
                      'key': 'metrics',
                      'part': 'Numbers and results',
                      'points': 4,
                      'max': 10,
                      'reason': 'Found numbers in only 1 line.',
                    },
                  ],
                  'fixes': [
                    'Add numbers or results to at least 3 bullet points.',
                    'Add your LinkedIn or GitHub link near the top.',
                  ],
                  'roles': [
                    {
                      'title': 'DevOps Engineer',
                      'why': 'Matches Docker, Kubernetes, Terraform in your resume.',
                      'evidence': ['Docker', 'Kubernetes', 'Terraform'],
                    },
                    {
                      'title': 'Cloud Engineer',
                      'why': 'Matches AWS, Terraform in your resume.',
                      'evidence': ['AWS', 'Terraform'],
                    },
                  ],
                  'roles_source': 'ollama',
                  'note':
                      "This is a whole-resume ATS readiness check using extractable PDF text, not an employer's ATS score or hiring decision.",
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Resume ATS score'), findsOneWidget);
      expect(find.text('Job keywords'), findsOneWidget);
      expect(find.textContaining('Optional.'), findsOneWidget);
      expect(
        find.text("This is not an employer's ATS score or hiring decision."),
        findsOneWidget,
      );
      expect(find.text('Use saved resume'), findsOneWidget);
      expect(find.text('Upload a PDF'), findsOneWidget);
      expect(find.text('resume path'), findsNothing);
      expect(find.text('expected pages'), findsNothing);
      // Keywords are optional: tapping Check resume with an empty box submits.
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(calls, 1);
      expect(find.text('78 / 100'), findsOneWidget);
      expect(find.text('Score breakdown'), findsOneWidget);
      expect(find.text('Contact details'), findsOneWidget);
      expect(find.text('7 / 10'), findsOneWidget);
      expect(find.text('Top fixes'), findsOneWidget);
      expect(
        find.text('Add numbers or results to at least 3 bullet points.'),
        findsOneWidget,
      );
      expect(find.text('Suggested roles'), findsOneWidget);
      expect(find.text('DevOps Engineer'), findsOneWidget);
      expect(
        find.text('Matches Docker, Kubernetes, Terraform in your resume.'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'ATS shows whole-resume score alongside optional keyword match',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      var calls = 0;
      await tester.pumpWidget(
        testApp(
          const ResumeAtsScreen(),
          client: testClient(
            handler: (request) async {
              calls++;
              expect(request.url.path, '/api/v1/resume/ats');
              expect(request.body, contains('devops'));
              return http.Response(
                jsonEncode({
                  'source': 'saved',
                  'readable': true,
                  'score': 48,
                  'pages': 1,
                  'words': 120,
                  'chars': 700,
                  'keyword_coverage_pct': 100,
                  'matched_keywords': ['devops'],
                  'missing_keywords': [],
                  'breakdown': [],
                  'fixes': ['Add clear section headings.'],
                  'roles': [],
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'devops');
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(calls, 1);
      expect(find.text('48 / 100'), findsOneWidget);
      expect(find.text('100% keyword match'), findsOneWidget);
    },
  );

  testWidgets(
    'inline ATS checks a temporary PDF and clears the score when source changes',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final requests = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          Scaffold(
            body: ListView(
              children: [
                ResumeAtsPanel(
                  savedResumeAvailable: true,
                  showDetails: false,
                  pickPdf: () async => (
                    name: 'temporary.pdf',
                    bytes: utf8.encode('%PDF-1.4 test fixture'),
                  ),
                ),
              ],
            ),
          ),
          client: testClient(
            handler: (request) async {
              requests.add(request);
              expect(request.url.path, '/api/v1/resume/ats');
              return http.Response(
                jsonEncode({
                  'readable': true,
                  'score': 82,
                  'keyword_coverage_pct': 100,
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Resume ATS score'), findsOneWidget);
      await tester.tap(find.text('Upload a PDF'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'AWS');
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(requests.single.body, contains('temporary.pdf'));
      expect(find.text('82 / 100'), findsOneWidget);
      expect(find.text('100% keyword match'), findsOneWidget);
      await tester.tap(find.text('Use saved resume'));
      await tester.pumpAndSettle();
      expect(find.text('82 / 100'), findsNothing);
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(requests.length, 2);
      expect(requests.last.body, isNot(contains('filename=')));
      expect(find.text('82 / 100'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Docker');
      await tester.pumpAndSettle();
      expect(find.text('82 / 100'), findsNothing);
    },
  );

  testWidgets(
    'profile requires explicit confirmation and save before enabling live actions',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1200);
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
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': {
                    'applicant': {'name': 'Example Candidate'},
                    'safety': {
                      'confirmed_by_user': writes.isNotEmpty,
                      'dry_run_default': true,
                    },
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
      final toggle = find.widgetWithText(
        NrSwitchRow,
        'Enable live emails and applications',
      );
      expect(tester.widget<NrSwitchRow>(toggle).value, false);
      await tester.ensureVisible(toggle);
      await tester.pumpAndSettle();
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(tester.widget<NrSwitchRow>(toggle).value, false);
      await tester.ensureVisible(toggle);
      await tester.pumpAndSettle();
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('I confirm'));
      await tester.pumpAndSettle();
      expect(writes, isEmpty);
      await saveProfile(tester);
      expect(writes.single, {
        'safety': {'confirmed_by_user': true},
      });
    },
  );
}
