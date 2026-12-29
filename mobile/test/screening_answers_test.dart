import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets('screening answers load, reject invalid values and save edits', (
    tester,
  ) async {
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
              return http.Response('{"missing_profile_fields":[]}', 200);
            }
            if (request.url.path.contains('form-questions')) {
              return http.Response('{"questions":[]}', 200);
            }
            return http.Response(
              jsonEncode({
                'profile': {
                  'screening': {
                    'skill_years': {'SQL': 2},
                    'nationality': 'Example',
                    'willing_to_travel_percent': 25,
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
    await openProfileDetails(tester);
    final section = find.byKey(const ValueKey('screening-answers'));
    final scroll = find
        .descendant(
          of: find.byType(SingleChildScrollView).first,
          matching: find.byType(Scrollable),
        )
        .first;
    await tester.scrollUntilVisible(section, 300, scrollable: scroll);
    await tester.ensureVisible(find.text('Screening answers'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Screening answers'));
    await tester.pumpAndSettle();
    final travel = find.widgetWithText(TextField, 'Willing to travel (%)');
    await tester.ensureVisible(travel);
    expect(tester.widget<TextField>(travel).controller!.text, '25');
    await tester.enterText(travel, '101');
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    await tester.ensureVisible(travel);
    await tester.enterText(travel, '50');
    final nationality = find.widgetWithText(TextField, 'Nationality');
    await tester.ensureVisible(nationality);
    expect(tester.widget<TextField>(nationality).controller!.text, 'Example');
    await tester.enterText(nationality, 'Fixture');
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes.single, {
      'screening': {'willing_to_travel_percent': 50, 'nationality': 'Fixture'},
    });
    await tester.pumpWidget(const SizedBox());
  });
}
