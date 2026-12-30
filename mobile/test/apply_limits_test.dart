import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const _label = 'No limit on applications';

Future<List<Map<String, dynamic>>> _pump(
  WidgetTester tester,
  Map<String, dynamic> limits,
  Map<String, dynamic> perRun,
) async {
  tester.view.physicalSize = const Size(800, 1400);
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
                'applicant': {'name': 'Fixture candidate'},
                'safety': {'confirmed_by_user': true, 'dry_run_default': true},
                'autopilot': {'apply_limits': perRun},
                'limits': limits,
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
  return writes;
}

void main() {
  bool value(WidgetTester tester) => tester
      .widget<SwitchListTile>(find.widgetWithText(SwitchListTile, _label))
      .value;

  testWidgets('turning limits off saves explicit nulls', (tester) async {
    final writes = await _pump(
      tester,
      {'max_applies_per_day_total': 12},
      {'linkedin': 5, 'naukri': 10},
    );
    expect(value(tester), isFalse);
    await tester.tap(find.text(_label));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Profile').last);
    await tester.pumpAndSettle();
    expect(writes.single['limits'], {'max_applies_per_day_total': null});
    expect(writes.single['autopilot'], {
      'apply_limits': {'linkedin': null, 'naukri': null},
      'career_apply_max_per_day': null,
    });
  });

  testWidgets('a missing daily limit is not shown as unlimited', (
    tester,
  ) async {
    await _pump(tester, {}, {});
    expect(value(tester), isFalse);
  });

  testWidgets('null limits show as unlimited and can be turned back on', (
    tester,
  ) async {
    final writes = await _pump(tester, {
      'max_applies_per_day_total': null,
    }, {});
    expect(value(tester), isTrue);
    await tester.tap(find.text(_label));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Profile').last);
    await tester.pumpAndSettle();
    expect(writes.single['limits'], {'max_applies_per_day_total': 100});
  });
}
