import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart'
    show whatsappProvider;
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  testWidgets(
    'Landscape NavigationRail exposes Menu without overflow or clipping',
    (tester) async {
      tester.view.physicalSize = const Size(915, 412);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final router = buildRouter(initialLocation: '/menu');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(child: JobSeekerApp(router: router)),
      );
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      final rail = find.byType(NavigationRail);
      expect(rail, findsOneWidget);
      expect(find.byType(SingleChildScrollView), findsWidgets);
      await tester.ensureVisible(
        find.descendant(of: rail, matching: find.text('More')),
      );
      await tester.pumpAndSettle();
      expect(
        tester
            .getBottomRight(
              find.descendant(of: rail, matching: find.text('More')),
            )
            .dy,
        lessThanOrEqualTo(412),
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('HR Emails buttons have separate semantic nodes', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final handle = tester.ensureSemantics();
    try {
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'x' * 40,
        httpClient: MockClient((req) async {
          if (req.url.path == '/api/v1/tools/list_hr_contacts') {
            return http.Response(
              jsonEncode({
                'tool': 'list_hr_contacts',
                'is_error': false,
                'result': {'contacts': []},
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        }),
      );

      final router = GoRouter(
        initialLocation: '/search?mode=hr',
        routes: [
          GoRoute(
            path: '/search',
            builder: (_, _) => const GlobalSearchScreen(initialMode: 'hr'),
          ),
          GoRoute(
            path: '/tools/:name',
            builder: (_, _) => const Scaffold(body: Text('tool')),
          ),
          GoRoute(
            path: '/contacts',
            builder: (_, _) => const Scaffold(body: Text('contacts')),
          ),
        ],
      );
      addTearDown(router.dispose);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            whatsappProvider.overrideWith(
              (_) async => {'status': 'unconfigured'},
            ),
          ],
          child: MaterialApp.router(
            theme: AppTheme.lightTheme,
            routerConfig: router,
          ),
        ),
      );
      await tester.pumpAndSettle();

      final findRect = tester.getRect(
        find.byKey(const ValueKey('search-hr:find')),
      );
      final more = find.descendant(
        of: find.byKey(const ValueKey('search-hr:more')),
        matching: find.byType(IconButton),
      );
      final sendRect = tester.getRect(more);
      expect(findRect.overlaps(sendRect), isFalse);
      final findNode = tester.getSemantics(
        find.byKey(const ValueKey('search-hr:find')),
      );
      final sendNode = tester.getSemantics(more);
      expect(findNode.id, isNot(sendNode.id));
      expect(findNode.label, contains('Find HR emails'));
      Rect globalRect(dynamic node) {
        var r = node.rect as Rect;
        dynamic cur = node;
        while (cur != null) {
          if (cur.transform != null) {
            r = MatrixUtils.transformRect(cur.transform!, r);
          }
          cur = cur.parent;
        }
        return r;
      }

      expect(globalRect(sendNode).overlaps(globalRect(findNode)), isFalse);
      // Sending is one tap further, in the menu of the header.
      await tester.tap(more);
      await tester.pumpAndSettle();
      expect(
        tester.getSemantics(find.byKey(const ValueKey('search-hr:send'))).label,
        contains('Send HR emails'),
      );
      await tester.pumpWidget(const SizedBox());
    } finally {
      handle.dispose();
    }
  });

  testWidgets(
    'Schedule alarm switch exposes readable label and deduplicates mode text',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final handle = tester.ensureSemantics();
      try {
        final client = ApiClient(
          baseUrl: 'https://jobs.example.com',
          token: 'x' * 40,
          httpClient: MockClient((_) async => http.Response('{}', 200)),
        );

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(client),
              statusProvider.overrideWith(
                (_) async => {
                  'dry_run_default': false,
                  'real_actions_allowed': true,
                  'autopilot': {'stopped': false},
                  'scheduler': {
                    'thread_running': true,
                    'autopilot': {
                      'every_hours': 2,
                      'next_at': '2026-12-28T23:29:00+05:30',
                    },
                  },
                  'today': {
                    'applications': 5,
                    'emails_sent': 9,
                    'caps': {'applications': 100, 'emails': 100},
                  },
                },
              ),
              alarmsProvider.overrideWith(
                (_) async => {
                  'tasks': {'autopilot': 'Full autopilot'},
                  'alarms': [
                    {
                      'id': 'al-1',
                      'label': 'Morning run',
                      'time': '09:00',
                      'days': <String>[],
                      'tasks': ['autopilot'],
                      'enabled': true,
                    },
                  ],
                },
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const ScheduleScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // The mode is said once, in the header field.
        expect(find.textContaining('Sends for real'), findsOneWidget);
        final sw = tester.getSemantics(find.byType(NrSwitch).first);
        expect(sw.label, contains('Morning run'));
        expect(sw.label, contains('9:00 AM'));
        await tester.pumpWidget(const SizedBox());
      } finally {
        handle.dispose();
      }
    },
  );
}
