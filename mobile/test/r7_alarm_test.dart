import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const savedAlarm = <String, dynamic>{
  'id': 'al-fixture',
  'label': 'Fixture alarm',
  'time': '09:00',
  'days': ['thu'],
  'tasks': ['find_emails', 'send_emails', 'bulk_email'],
  'enabled': true,
  'dry_run': true,
  'auto_apply': false,
  'next': '2026-12-17T09:00',
  'last': null,
};
final originalAlarm = <String, dynamic>{
  ...savedAlarm,
  'id': 'al-original',
  'label': 'Original alarm',
  'enabled': false,
  'next': null,
};
const catalogue = {
  'find_emails': 'Find HR emails',
  'send_emails': 'Send emails to matched jobs',
  'bulk_email': 'Bulk email to HR contacts',
};

http.Response reply(
  String tool,
  Map<String, dynamic> result, {
  bool error = false,
}) => http.Response(
  jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
  200,
);

Future<void> openEditor(WidgetTester tester) async {
  await tester.pumpAndSettle();
  await tester.tap(find.text('New alarm'));
  await tester.pumpAndSettle();
  // All seven days are marked at first; leave only Thursday.
  for (final day in ['mon', 'tue', 'wed', 'fri', 'sat', 'sun']) {
    await tester.tap(find.byKey(ValueKey('alarm-day:$day')));
    await tester.pumpAndSettle();
  }
  await tester.ensureVisible(find.text('Save alarm'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'save uses the returned row, identifies it, and confirms success',
    (tester) async {
      final semantics = tester.ensureSemantics();
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final requests = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ScheduleScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.endsWith('/alarm_list')) {
                return reply('alarm_list', {
                  'alarms': [originalAlarm],
                  'tasks': catalogue,
                  'server_time': '2026-12-15T18:30',
                });
              }
              expect(request.url.path, endsWith('/alarm_set'));
              requests.add(jsonDecode(request.body) as Map<String, dynamic>);
              return reply('alarm_set', {
                'alarm': savedAlarm,
                'next': savedAlarm['next'],
              });
            },
          ),
        ),
      );
      await openEditor(tester);
      await tester.tap(find.text('Save alarm'));
      await tester.pumpAndSettle();
      // The disabled original alarm is an exact duplicate: warn, then save anyway.
      await tester.tap(find.text('Save anyway'));
      await tester.pumpAndSettle();
      expect(requests.single['days'], ['thu']);
      expect(requests.single['dry_run'], isTrue);
      expect(requests.single.containsKey('id'), isFalse);
      expect(find.textContaining('Saved'), findsOneWidget);
      final row = find.byKey(
        const ValueKey('alarm:Fixture alarm:09:00:al-fixture'),
      );
      await tester.scrollUntilVisible(row, 200);
      expect(
        find.descendant(of: row, matching: find.text('Fixture alarm')),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel('Alarm: Fixture alarm, 09:00, al-fixture'),
        findsOneWidget,
      );
      final original = find.byKey(
        const ValueKey('alarm:Original alarm:09:00:al-original'),
      );
      await tester.scrollUntilVisible(original, 200);
      expect(
        find.descendant(of: original, matching: find.text('Turned off')),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
      semantics.dispose();
    },
  );

  testWidgets('failed save keeps editor open and shows server error', (
    tester,
  ) async {
    await tester.pumpWidget(
      testApp(
        const ScheduleScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path.endsWith('/alarm_list')) {
              return reply('alarm_list', {'alarms': [], 'tasks': catalogue});
            }
            return reply('alarm_set', {'error': 'Fixture save rejected'});
          },
        ),
      ),
    );
    await openEditor(tester);
    await tester.tap(find.text('Save alarm'));
    await tester.pumpAndSettle();
    expect(find.text('Fixture save rejected'), findsOneWidget);
    expect(find.text('Save alarm'), findsOneWidget);
    expect(find.textContaining('Saved'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('missing saved alarm identity cannot be reported as saved', (
    tester,
  ) async {
    await tester.pumpWidget(
      testApp(
        const ScheduleScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path.endsWith('/alarm_list')) {
              return reply('alarm_list', {'alarms': [], 'tasks': catalogue});
            }
            return reply('alarm_set', {
              'alarm': {'time': '09:00'},
            });
          },
        ),
      ),
    );
    await openEditor(tester);
    await tester.tap(find.text('Save alarm'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Alarm save was not confirmed'), findsOneWidget);
    expect(find.text('Save alarm'), findsOneWidget);
    expect(find.textContaining('Saved'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}
