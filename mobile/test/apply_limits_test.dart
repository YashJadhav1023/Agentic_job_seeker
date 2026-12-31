import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'field_finder.dart';
import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

const _label = 'No limit on applications';

/// Opens the profile of a server with these limits; the list gets every save.
Future<List<Map<String, dynamic>>> _pump(
  WidgetTester tester,
  Map<String, dynamic> limits,
  Map<String, dynamic> perRun, {
  Map<String, dynamic> autopilot = const {},
  int status = 200,
  bool older = false,
}) async {
  tester.view.physicalSize = const Size(800, 1800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final writes = <Map<String, dynamic>>[];
  await tester.pumpWidget(
    testApp(
      const ProfileEditorScreen(initialSection: 'limits'),
      client: testClient(
        handler: (request) async {
          if (request.method == 'PATCH') {
            writes.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response(
              status == 200
                  ? '{"missing_profile_fields":[]}'
                  : '{"detail":"This limit is not accepted"}',
              status,
            );
          }
          if (request.url.path.contains('form-questions')) {
            return http.Response('{"questions":[]}', 200);
          }
          return http.Response(
            jsonEncode({
              'profile': {
                'applicant': {'name': 'Fixture candidate'},
                'safety': {'confirmed_by_user': true, 'dry_run_default': true},
                'autopilot': {'apply_limits': perRun, ...autopilot},
                'limits': limits,
              },
              'yaml': '',
              if (!older) 'version': '1',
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
      .widget<NrSwitchRow>(find.widgetWithText(NrSwitchRow, _label))
      .value;
  final number = fieldLabelled('Applications per day');
  final save = find.byKey(const ValueKey('save-profile'));

  testWidgets('turning limits off saves explicit nulls', (tester) async {
    final writes = await _pump(
      tester,
      {'max_applies_per_day_total': 12},
      {'linkedin': 5, 'naukri': 10},
    );
    expect(value(tester), isFalse);
    expect(find.text('Off. At most 12 applications a day.'), findsOneWidget);
    expect(number, findsOneWidget);
    await tester.tap(find.text(_label));
    await tester.pumpAndSettle();
    expect(find.text('Save your profile to turn this on.'), findsOneWidget);
    expect(number, findsNothing);
    expect(writes, isEmpty);
    await saveProfile(tester);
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
    expect(find.textContaining('No daily limit is set yet'), findsOneWidget);
    expect(save, findsNothing, reason: 'nothing was changed');
  });

  testWidgets('no daily limit but one per run is not shown as unlimited', (
    tester,
  ) async {
    await _pump(tester, {'max_applies_per_day_total': null}, {'linkedin': 5});
    expect(value(tester), isFalse);
    expect(find.textContaining('one for each run'), findsOneWidget);
    expect(find.textContaining('do not start'), findsNothing);
    await tapProfileText(tester, 'Scheduled runs send real applications');
    await tester.pumpAndSettle();
    expect(find.textContaining('with no daily limit'), findsOneWidget);
  });

  testWidgets('an older server needs a number: no switch that stops it all', (
    tester,
  ) async {
    final writes = await _pump(
      tester,
      {'max_applies_per_day_total': null},
      {},
      autopilot: {'career_apply_max_per_day': null},
      older: true,
    );
    expect(find.text(_label), findsNothing);
    expect(
      find.text('Real applications do not start without a number.'),
      findsOneWidget,
    );
    await tester.enterText(number, '30');
    await saveProfile(tester);
    expect(writes.single, {
      'limits': {'max_applies_per_day_total': 30},
      'autopilot': {'career_apply_max_per_day': 40},
    });
  });

  testWidgets('a first number also sets the one for company sites', (
    tester,
  ) async {
    final writes = await _pump(tester, {}, {});
    await tester.enterText(number, '20');
    await saveProfile(tester);
    expect(writes.single, {
      'limits': {'max_applies_per_day_total': 20},
      'autopilot': {'career_apply_max_per_day': 40},
    });
  });

  testWidgets('null limits show as unlimited and can be turned back on', (
    tester,
  ) async {
    final writes = await _pump(
      tester,
      {'max_applies_per_day_total': null},
      {},
      autopilot: {'career_apply_max_per_day': null},
    );
    expect(value(tester), isTrue);
    expect(number, findsNothing);
    await tester.tap(find.text(_label));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(number).controller!.text, '100');
    await saveProfile(tester);
    expect(writes.single['limits'], {'max_applies_per_day_total': 100});
    expect(writes.single['autopilot'], {'career_apply_max_per_day': 40});
  });

  testWidgets('switching back and forth leaves nothing to save', (
    tester,
  ) async {
    await _pump(tester, {'max_applies_per_day_total': null}, {});
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text(_label));
      await tester.pumpAndSettle();
    }
    expect(value(tester), isTrue);
    expect(save, findsNothing);
  });

  testWidgets('another number is saved, and only the number', (tester) async {
    final writes = await _pump(
      tester,
      {'max_applies_per_day_total': 12},
      {'linkedin': 5},
      autopilot: {'career_apply_max_per_day': 40},
    );
    await tester.enterText(number, '60');
    await tester.pumpAndSettle();
    expect(find.text('At most 40 of these on company sites.'), findsOneWidget);
    await saveProfile(tester);
    expect(writes.single, {
      'limits': {'max_applies_per_day_total': 60},
    });
  });

  testWidgets('no number and zero are not saved', (tester) async {
    final writes = await _pump(tester, {'max_applies_per_day_total': 12}, {});
    for (final wrong in ['', '0', '2.5', 'many']) {
      await tester.enterText(number, wrong);
      await saveProfile(tester);
      expect(
        find.text('Applications per day must be a whole number, 1 or more.'),
        findsWidgets,
        reason: '"$wrong"',
      );
    }
    expect(writes, isEmpty);
  });

  testWidgets('a refused save keeps the change and says that it failed', (
    tester,
  ) async {
    await _pump(tester, {'max_applies_per_day_total': 12}, {}, status: 422);
    await tester.tap(find.text(_label));
    await saveProfile(tester);
    expect(find.textContaining('Save failed'), findsOneWidget);
    expect(find.textContaining('This limit is not accepted'), findsOneWidget);
    expect(find.text('Save your profile to turn this on.'), findsOneWidget);
    expect(value(tester), isTrue);
  });

  testWidgets('sending for real says that there is no limit', (tester) async {
    await _pump(tester, {'max_applies_per_day_total': null}, {});
    await tapProfileText(tester, 'Scheduled runs send real applications');
    await tester.pumpAndSettle();
    expect(find.textContaining('with no daily limit'), findsOneWidget);
  });
}
