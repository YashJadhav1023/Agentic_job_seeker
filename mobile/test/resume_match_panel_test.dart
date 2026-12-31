import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/resume_match_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  testWidgets(
    'resume match is fetched on demand and distinguishes skill gaps',
    (tester) async {
      var calls = 0;
      final client = ApiClient(
        baseUrl: 'https://example.test',
        token: 'test-token',
        httpClient: MockClient((request) async {
          calls++;
          expect(request.url.path, '/api/v1/tools/job_match');
          expect(jsonDecode(request.body), {'job_id': 8});
          return http.Response(
            jsonEncode({
              'tool': 'job_match',
              'is_error': false,
              'result': {
                'resume_readable': true,
                'skill_coverage_pct': 40,
                'matched_skills': ['Python'],
                'skills_not_found_in_resume': ['Terraform'],
                'evidence': [],
              },
            }),
            200,
          );
        }),
      );
      addTearDown(client.close);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(child: ResumeMatchPanel(jobId: 8)),
            ),
          ),
        ),
      );
      expect(calls, 0);
      await tester.tap(find.text('Compare with my resume'));
      await tester.pumpAndSettle();
      expect(calls, 1);
      expect(find.text('40% of recognized skills found'), findsOneWidget);
      expect(find.text('Python'), findsOneWidget);
      expect(find.text('Terraform'), findsOneWidget);
      expect(find.text('Not found in your resume text'), findsOneWidget);
    },
  );
}
