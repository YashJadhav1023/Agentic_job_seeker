import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/resume_ats_screen.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets(
    'ATS uses saved resume with keywords and displays missing skills',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1200);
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
              expect(request.body, contains('Python, AWS'));
              expect(request.body, isNot(contains('filename=')));
              return http.Response(
                jsonEncode({
                  'source': 'saved',
                  'readable': true,
                  'pages': 2,
                  'chars': 900,
                  'keyword_coverage_pct': 50,
                  'matched_keywords': ['Python'],
                  'missing_keywords': ['AWS'],
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Use saved resume'), findsOneWidget);
      expect(find.text('Upload a PDF'), findsOneWidget);
      expect(find.text('resume path'), findsNothing);
      expect(find.text('expected pages'), findsNothing);
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(calls, 0);
      expect(find.text('Enter at least one job keyword.'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Python, AWS');
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(calls, 1);
      expect(find.text('50% keyword match'), findsOneWidget);
      expect(find.text('Missing keywords'), findsOneWidget);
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
                jsonEncode({'readable': true, 'keyword_coverage_pct': 100}),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Resume ATS keyword match'), findsOneWidget);
      await tester.tap(find.text('Upload a PDF'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'AWS');
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(requests.single.body, contains('temporary.pdf'));
      expect(find.text('100% keyword match'), findsOneWidget);
      await tester.tap(find.text('Use saved resume'));
      await tester.pumpAndSettle();
      expect(find.text('100% keyword match'), findsNothing);
      await tester.tap(find.text('Check resume'));
      await tester.pumpAndSettle();
      expect(requests.length, 2);
      expect(requests.last.body, isNot(contains('filename=')));
      expect(find.text('100% keyword match'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Docker');
      await tester.pumpAndSettle();
      expect(find.text('100% keyword match'), findsNothing);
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
        SwitchListTile,
        'Enable live emails and applications',
      );
      expect(tester.widget<SwitchListTile>(toggle).value, false);
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(tester.widget<SwitchListTile>(toggle).value, false);
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('I confirm'));
      await tester.pumpAndSettle();
      expect(writes, isEmpty);
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.single, {
        'safety': {'confirmed_by_user': true},
      });
    },
  );
}
