import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient, sampleStatus;

const _applySpec = {
  'name': 'apply_jobs',
  'description': 'Search + auto-apply ... poll run_status.',
  'inputSchema': {
    'type': 'object',
    'properties': {
      'platform': {
        'type': 'string',
        'enum': ['naukri', 'indeed', 'linkedin'],
      },
      'dry_run': {'type': 'boolean'},
      'headless': {'type': 'boolean'},
    },
    'required': ['platform'],
  },
  'annotations': {'destructiveHint': true},
};

void main() {
  testWidgets(
    'Apply to Jobs is one screen: All runs every board, preview stays on',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final calls = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          const ToolRunScreen(name: 'apply_jobs', initial: {'dry_run': true}),
          client: testClient(
            handler: (request) async {
              if (request.method == 'GET' &&
                  request.url.path == '/api/v1/tools') {
                return http.Response(
                  jsonEncode({
                    'tools': [_applySpec],
                  }),
                  200,
                );
              }
              if (request.url.path == '/api/v1/tools/apply_jobs') {
                final body = jsonDecode(request.body) as Map<String, dynamic>;
                calls.add(body);
                return http.Response(
                  jsonEncode({
                    'tool': 'apply_jobs',
                    'is_error': false,
                    'result': {
                      'run_id': 'apply-${body['platform']}',
                      'dry_run': true,
                    },
                  }),
                  200,
                );
              }
              return http.Response('{}', 200);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Plain title and description, no raw tool name or server jargon.
      expect(find.text('Apply to jobs'), findsOneWidget);
      expect(find.textContaining('poll run_status'), findsNothing);
      // The board is chosen with chips, not a platform field.
      expect(find.byKey(const ValueKey('apply-board-bar')), findsOneWidget);
      expect(find.text('Platform *'), findsNothing);
      // Technical switches are tucked under Advanced options.
      expect(find.text('Headless'), findsNothing);
      expect(
        find.byKey(const ValueKey('tool-advanced-options')),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const ValueKey('apply-board:all')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start practice run'));
      await tester.pumpAndSettle();

      // Preview mode: no live confirmation, one request per board.
      expect(find.text('Run for real?'), findsNothing);
      expect(calls.map((c) => c['platform']), ['naukri', 'indeed', 'linkedin']);
      expect(calls.every((c) => c['dry_run'] == true), isTrue);
      expect(find.text('Naukri'), findsWidgets);
    },
  );

  testWidgets('Apply to Jobs refuses to run with no board selected', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    var posts = 0;
    await tester.pumpWidget(
      testApp(
        const ToolRunScreen(
          name: 'apply_jobs',
          initial: {'dry_run': true, 'platform': 'linkedin'},
        ),
        client: testClient(
          handler: (request) async {
            if (request.method == 'POST') posts++;
            return http.Response(
              jsonEncode({
                'tools': [_applySpec],
              }),
              200,
            );
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('apply-board:linkedin')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start practice run'));
    await tester.pumpAndSettle();
    expect(find.text('Choose at least one job board.'), findsOneWidget);
    expect(posts, 0);
  });

  test('Menu search points moved features at their single tab home', () {
    expect(tabHomesMatching('schedule').single.label, 'Runs > Schedule');
    expect(tabHomesMatching('alarm').single.route, '/runs?view=schedule');
    expect(tabHomesMatching('hr emails').single.label, 'Search > HR Emails');
    expect(tabHomesMatching('saved jobs').single.label, 'Jobs');
    expect(
      tabHomesMatching('run history').single.label,
      'Runs > Live Timeline',
    );
    expect(tabHomesMatching('ab'), isEmpty);
  });

  testWidgets('old Schedule links open Runs -> Schedule (one alarm screen)', (
    tester,
  ) async {
    final router = buildRouter(initialLocation: '/schedule');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(testClient()),
          runsProvider.overrideWith((ref) async => const []),
          alarmsProvider.overrideWith(
            (ref) async => {'alarms': const [], 'tasks': const {}},
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    expect(router.routerDelegate.currentConfiguration.uri.path, '/runs');
    expect(find.text('Alarms'), findsOneWidget);
    expect(find.text('New alarm'), findsOneWidget);
    // Only one New alarm action exists: no floating duplicate.
    expect(find.byType(FloatingActionButton), findsNothing);
  });

  testWidgets('system Back on a tab returns Home instead of leaving the app', (
    tester,
  ) async {
    final router = buildRouter(initialLocation: '/runs');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          statusProvider.overrideWith((ref) async => sampleStatus),
          runsProvider.overrideWith((ref) async => const []),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    expect(router.routerDelegate.currentConfiguration.uri.path, '/runs');
    final handled = await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(handled, isTrue);
    expect(router.routerDelegate.currentConfiguration.uri.path, '/');
  });

  testWidgets('system Back from Settings returns to the Menu tab', (
    tester,
  ) async {
    final router = buildRouter(initialLocation: '/settings');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [statusProvider.overrideWith((ref) async => sampleStatus)],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.widgetWithText(NrHeader, 'Settings'), findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(router.routerDelegate.currentConfiguration.uri.path, '/menu');
  });
}
