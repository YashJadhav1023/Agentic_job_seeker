import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/contacts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient, sampleJob;

http.Response response(String tool, dynamic result, {bool error = false}) =>
    http.Response(
      jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
      200,
    );

const contact = {
  'email': 'recruiter@example.invalid',
  'company': 'Fixture Company',
  'role': 'Recruiter',
  'city': 'Pune',
  'confidence': 'high',
};
const alarms = {
  'alarms': [],
  'tasks': {},
  'server_time': '2026-12-11T10:20:00',
};

void main() {
  testWidgets('contact API error is not an empty directory', (tester) async {
    await tester.pumpWidget(
      testApp(
        const ContactsScreen(),
        client: testClient(
          handler: (_) async => response('list_hr_contacts', {
            'error': 'Fixture contact lookup failed',
          }, error: true),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Fixture contact lookup failed'),
      findsOneWidget,
    );
    expect(find.text('No HR contacts yet'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('malformed contact response is not an empty directory', (
    tester,
  ) async {
    await tester.pumpWidget(
      testApp(
        const ContactsScreen(),
        client: testClient(
          handler: (_) async =>
              response('list_hr_contacts', {'unexpected': []}),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Connection error'), findsOneWidget);
    expect(find.text('No HR contacts yet'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'contact filter and clear search agree with the displayed field',
    (tester) async {
      await tester.pumpWidget(
        testApp(
          const ContactsScreen(),
          client: testClient(
            handler: (_) async => response('list_hr_contacts', {
              'contacts': [contact],
            }),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text(contact['email']!), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'unmatched');
      await tester.pumpAndSettle();
      expect(find.text('No contacts match'), findsOneWidget);
      await tester.tap(find.byTooltip('Clear contact search'));
      await tester.pumpAndSettle();
      expect(find.text(contact['email']!), findsOneWidget);
      expect(find.text('unmatched'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('schedule counts only accepted tasks and reports failures', (
    tester,
  ) async {
    final requests = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      testApp(
        const ScheduleScreen(),
        client: testClient(
          handler: (request) async {
            if (request.url.path.endsWith('/alarm_list')) {
              return response('alarm_list', alarms);
            }
            expect(request.url.path, endsWith('/alarm_run_now'));
            requests.add(jsonDecode(request.body) as Map<String, dynamic>);
            return response('alarm_run_now', {
              'started': [
                {'task': 'linkedin', 'run_id': 'fixture-1', 'queued': true},
                {'task': 'naukri', 'error': 'Session unavailable'},
              ],
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final runAll = find.byKey(const ValueKey('schedule:run-all'));
    await tester.ensureVisible(runAll);
    await tester.pumpAndSettle();
    await tester.tap(runAll);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('run-all:practice')));
    await tester.pumpAndSettle();
    expect(requests.single['dry_run'], true);
    expect(find.textContaining('Started 1 task(s)'), findsOneWidget);
    expect(find.textContaining('1 failed'), findsOneWidget);
    expect(find.textContaining('1 waiting in the queue'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('schedule and contact filters fit narrow accessible layout', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    for (final screen in const [ScheduleScreen(), ContactsScreen()]) {
      await tester.pumpWidget(
        testApp(
          screen,
          textScale: 1.8,
          client: testClient(
            handler: (r) async => r.url.path.endsWith('/alarm_list')
                ? response('alarm_list', alarms)
                : response('list_hr_contacts', {'contacts': []}),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        tester.takeException(),
        isNull,
        reason: screen.runtimeType.toString(),
      );
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets(
    'partial discovery preserves jobs and warns about unavailable boards',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (r) async {
              if (r.url.path.endsWith('/profile')) {
                return http.Response(
                  jsonEncode({
                    'profile': {
                      'search': {
                        'locations': ['Remote'],
                      },
                    },
                  }),
                  200,
                );
              }
              if (r.url.path.endsWith('/global_search')) {
                final args = jsonDecode(r.body) as Map;
                expect(args['auto_apply'], false);
                expect(args['dry_run'], true);
                return response('global_search', {'run_id': 'qa-search'});
              }
              if (r.url.path.endsWith('/search_results')) {
                return response('search_results', {
                  'jobs': [sampleJob],
                  'search_status': 'partial',
                  'provider_outcomes': [
                    {'site': 'linkedin', 'status': 'ok', 'count': 1},
                    {'site': 'naukri', 'status': 'failed', 'count': 0},
                  ],
                });
              }
              return http.Response(
                jsonEncode({
                  'run_id': 'qa-search',
                  'state': 'ok',
                  'running': false,
                  'queued': false,
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      final search = find.text('Find jobs');
      await tester.scrollUntilVisible(
        search,
        250,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.ensureVisible(search);
      await tester.pumpAndSettle();
      await tester.tap(search);
      await tester.pumpAndSettle();
      expect(find.text('1 job found'), findsOneWidget);
      expect(find.textContaining('Partial search results'), findsOneWidget);
      expect(find.textContaining('Naukri'), findsWidgets);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
