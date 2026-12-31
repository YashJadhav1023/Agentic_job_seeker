import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

const catalogue = {
  'find_emails': 'Find HR emails',
  'send_emails': 'Send emails to matched jobs',
  'bulk_email': 'Bulk email to HR contacts',
  'linkedin_apply': 'LinkedIn Easy Apply',
  'naukri_apply': 'Naukri apply',
  'scan_posts': 'Scan LinkedIn hiring posts',
  'global_search': 'Search all boards',
};

Map<String, dynamic> alarm(
  String id, {
  String time = '09:00',
  List<String> days = const [],
  List<String> tasks = const ['find_emails', 'global_search'],
  bool enabled = true,
  bool? dry = true,
}) => {
  'id': id,
  'label': 'Alarm $id',
  'time': time,
  'days': days,
  'tasks': tasks,
  'enabled': enabled,
  'dry_run': dry,
  'auto_apply': false,
  'next': null,
  'last': null,
};

http.Response reply(String tool, Map<String, dynamic> result) => http.Response(
  jsonEncode({'tool': tool, 'is_error': false, 'result': result}),
  200,
);

Future<List<Map<String, dynamic>>> pump(
  WidgetTester tester,
  List<Map<String, dynamic>> existing, {
  Size size = const Size(800, 1200),
  bool openNew = true,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final saves = <Map<String, dynamic>>[];
  await tester.pumpWidget(
    testApp(
      const ScheduleScreen(),
      client: testClient(
        handler: (request) async {
          if (request.url.path.endsWith('/alarm_list')) {
            return reply('alarm_list', {
              'alarms': existing,
              'tasks': catalogue,
              'server_time': '2026-12-15T18:30',
            });
          }
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          saves.add(body);
          return reply('alarm_set', {
            'alarm': {
              ...alarm('al-new', time: body['time'] as String),
              'days': body['days'],
              'tasks': body['tasks'],
              'label': body['label'] ?? 'New',
              'dry_run': body['dry_run'],
            },
          });
        },
      ),
    ),
  );
  await tester.pumpAndSettle();
  if (openNew) {
    await tester.tap(find.text('New alarm'));
    await tester.pumpAndSettle();
  }
  return saves;
}

Future<void> save(WidgetTester tester) async {
  await tester.ensureVisible(find.text('Save alarm'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Save alarm'));
  await tester.pumpAndSettle();
}

Future<void> preset(WidgetTester tester, String id) async {
  final chip = find.byKey(ValueKey('alarm-preset:$id'));
  await tester.ensureVisible(chip);
  await tester.pumpAndSettle();
  await tester.tap(chip);
  await tester.pumpAndSettle();
}

void main() {
  group('presets', () {
    final cases = {
      'discovery': ('Discovery-only', ['find_emails', 'global_search']),
      'apply_backlog': ('Apply-backlog', ['linkedin_apply', 'naukri_apply']),
      'hiring_posts_scan': ('Hiring-posts-scan', ['scan_posts']),
    };
    for (final e in cases.entries) {
      testWidgets('${e.value.$1} saves as preview only, no auto-apply', (
        tester,
      ) async {
        final saves = await pump(tester, []);
        await preset(tester, e.key);
        await save(tester);
        expect(saves, hasLength(1));
        expect(saves.single['tasks'], e.value.$2);
        expect(saves.single['dry_run'], isTrue);
        expect(saves.single['auto_apply'], isFalse);
        expect(saves.single['label'], e.value.$1);
        await tester.pumpWidget(const SizedBox());
      });
    }

    testWidgets('preset re-enables preview after it was switched off', (
      tester,
    ) async {
      final saves = await pump(tester, []);
      await tester.ensureVisible(find.text('Practice mode'));
      await tester.tap(find.text('Practice mode'));
      await tester.pumpAndSettle();
      await preset(tester, 'apply_backlog');
      expect(
        tester
            .widget<NrSwitchRow>(
              find.widgetWithText(NrSwitchRow, 'Practice mode'),
            )
            .value,
        isTrue,
      );
      await save(tester);
      expect(saves.single['dry_run'], isTrue);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('summary', () {
    test('describes recurrence, time, tasks and mode', () {
      expect(
        alarmSummary(
          alarm('a', time: '18:30', days: ['mon', 'fri']),
          catalogue,
        ),
        'Mon, Fri at 6:30 PM (server time): Find HR emails, Search all boards (practice mode, nothing is sent)',
      );
      expect(
        alarmSummary(alarm('a', dry: false, enabled: false), catalogue),
        'Every day at 9:00 AM (server time): Find HR emails, Search all boards (sends for real) [turned off]',
      );
      expect(
        alarmSummary(alarm('a', dry: null), catalogue),
        contains('follows your profile setting'),
      );
      expect(
        alarmSummary(alarm('a', tasks: []), catalogue),
        'Every day at 9:00 AM (server time): no tasks selected (practice mode, nothing is sent)',
      );
      expect(
        alarmSummary(
          alarm('a', days: ['sun', 'sat', 'fri', 'thu', 'wed', 'tue', 'mon']),
          catalogue,
        ),
        startsWith('Every day at'),
      );
    });

    test('alarmClock formats times and leaves invalid input alone', () {
      expect(alarmClock('00:00'), '12:00 AM');
      expect(alarmClock('00:30'), '12:30 AM');
      expect(alarmClock('12:00'), '12:00 PM');
      expect(alarmClock('12:30'), '12:30 PM');
      expect(alarmClock('23:59'), '11:59 PM');
      expect(alarmClock('09:99'), '09:99');
      expect(alarmClock('24:00'), '24:00');
    });

    testWidgets('alarm card and editor show the summary', (tester) async {
      await pump(tester, [
        alarm('al-1', days: ['thu']),
      ], openNew: false);
      expect(find.byKey(const ValueKey('alarm-summary:al-1')), findsOneWidget);
      await tester.tap(find.text('New alarm'));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('alarm-editor-summary')),
        findsOneWidget,
      );
      await preset(tester, 'hiring_posts_scan');
      expect(
        tester
            .widget<Text>(find.byKey(const ValueKey('alarm-editor-summary')))
            .data,
        contains('Scan LinkedIn hiring posts (practice mode'),
      );
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('conflicts', () {
    Map<String, dynamic> cand({
      String time = '09:00',
      List<String> days = const [],
      List<String> tasks = const ['find_emails', 'global_search'],
    }) => {'time': time, 'days': days, 'tasks': tasks};

    test('exact duplicate, enabled or disabled', () {
      for (final enabled in [true, false]) {
        final hits = alarmConflicts(cand(), [alarm('x', enabled: enabled)]);
        expect(hits, hasLength(1));
        expect(hits.single.exact, isTrue);
      }
    });

    test('same time and overlapping days with different tasks is overlap', () {
      final hits = alarmConflicts(
        cand(days: ['mon', 'tue'], tasks: ['scan_posts']),
        [
          alarm('x', days: ['tue', 'wed'], enabled: false),
        ],
      );
      expect(hits.single.exact, isFalse);
    });

    test(
      'nearby time with a shared task overlaps; far or disjoint does not',
      () {
        expect(alarmConflicts(cand(time: '09:20'), [alarm('x')]), hasLength(1));
        expect(
          alarmConflicts(cand(time: '09:20', tasks: ['scan_posts']), [
            alarm('x'),
          ]),
          isEmpty,
        );
        expect(alarmConflicts(cand(time: '10:00'), [alarm('x')]), isEmpty);
        expect(
          alarmConflicts(cand(days: ['sat']), [
            alarm('x', days: ['mon']),
          ]),
          isEmpty,
        );
      },
    );

    test('midnight and Sunday-to-Monday wrap-around overlaps', () {
      bool hit(Map<String, dynamic> c, Map<String, dynamic> e) =>
          alarmConflicts(c, [e]).isNotEmpty;
      expect(hit(cand(time: '23:50'), alarm('x', time: '00:10')), isTrue);
      expect(
        hit(
          cand(time: '23:50', days: ['mon']),
          alarm('x', time: '00:10', days: ['tue']),
        ),
        isTrue,
      );
      expect(
        hit(
          cand(time: '23:50', days: ['sun']),
          alarm('x', time: '00:10', days: ['mon']),
        ),
        isTrue,
      );
      expect(
        hit(
          cand(time: '23:50', days: ['mon']),
          alarm('x', time: '00:10', days: ['wed']),
        ),
        isFalse,
      );
    });

    test('30 minute boundary is inclusive', () {
      expect(alarmConflicts(cand(), [alarm('x', time: '09:30')]), hasLength(1));
      expect(alarmConflicts(cand(), [alarm('x', time: '09:31')]), isEmpty);
    });

    test('invalid times never conflict', () {
      expect(
        alarmConflicts(cand(time: '09:99'), [alarm('x', time: '09:99')]),
        isEmpty,
      );
    });

    test('editing skips the alarm itself', () {
      expect(alarmConflicts({...cand(), 'id': 'x'}, [alarm('x')]), isEmpty);
    });

    testWidgets('warning dialog: cancel saves nothing, save anyway saves', (
      tester,
    ) async {
      final saves = await pump(tester, [alarm('al-1', enabled: false)]);
      await preset(tester, 'discovery');
      await save(tester);
      expect(
        find.byKey(const ValueKey('alarm-conflict-dialog')),
        findsOneWidget,
      );
      expect(find.text('Duplicate alarm'), findsOneWidget);
      expect(find.textContaining('[turned off]'), findsWidgets);
      expect(find.text('Existing alarms are not changed.'), findsOneWidget);
      await tester.tap(
        find.descendant(
          of: find.byKey(const ValueKey('alarm-conflict-dialog')),
          matching: find.text('Cancel'),
        ),
      );
      await tester.pumpAndSettle();
      expect(saves, isEmpty);
      expect(find.text('Save alarm'), findsOneWidget);

      await save(tester);
      await tester.tap(find.text('Save anyway'));
      await tester.pumpAndSettle();
      expect(saves, hasLength(1));
      expect(saves.single.containsKey('id'), isFalse);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets(
      'editing an alarm without changes does not conflict with itself',
      (tester) async {
        final saves = await pump(tester, [alarm('al-1')], openNew: false);
        await tester.tap(find.byKey(const ValueKey('alarm-menu:al-1')));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Edit'));
        await tester.pumpAndSettle();
        expect(find.text('Edit alarm'), findsOneWidget);
        await save(tester);
        expect(
          find.byKey(const ValueKey('alarm-conflict-dialog')),
          findsNothing,
        );
        expect(saves, hasLength(1));
        expect(saves.single['id'], 'al-1');
        await tester.pumpWidget(const SizedBox());
      },
    );

    testWidgets('no warning when nothing overlaps', (tester) async {
      final saves = await pump(tester, [alarm('al-1', time: '15:00')]);
      await preset(tester, 'discovery');
      await save(tester);
      expect(find.byKey(const ValueKey('alarm-conflict-dialog')), findsNothing);
      expect(saves, hasLength(1));
      await tester.pumpWidget(const SizedBox());
    });
  });

  testWidgets('narrow screen: templates, summary and dialog do not overflow', (
    tester,
  ) async {
    final saves = await pump(tester, [
      alarm('al-1'),
    ], size: const Size(320, 640));
    await preset(tester, 'hiring_posts_scan');
    await preset(tester, 'apply_backlog');
    await preset(tester, 'discovery');
    await save(tester);
    expect(find.byKey(const ValueKey('alarm-conflict-dialog')), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(
      find.descendant(
        of: find.byKey(const ValueKey('alarm-conflict-dialog')),
        matching: find.text('Cancel'),
      ),
    );
    await tester.pumpAndSettle();
    expect(saves, isEmpty);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
