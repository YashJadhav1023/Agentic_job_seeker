import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets(
    'blocked live run opens profile on root stack and returns to unchanged form',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final requests = <Map<String, dynamic>>[];
      var profileReads = 0;
      final router = buildRouter(initialLocation: '/tools/autopilot_run');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              testClient(
                handler: (request) async {
                  final path = request.url.path;
                  if (path.endsWith('/form-questions')) {
                    return http.Response('{"questions":[]}', 200);
                  }
                  if (path.endsWith('/profile') && request.method == 'GET') {
                    profileReads++;
                    return http.Response(
                      '{"profile":{"safety":{"confirmed_by_user":false}},"yaml":"safety: {}"}',
                      200,
                    );
                  }
                  if (path.endsWith('/tools') && request.method == 'GET') {
                    return http.Response(
                      jsonEncode({
                        'tools': [
                          {
                            'name': 'autopilot_run',
                            'description': 'Full autopilot',
                            'inputSchema': {
                              'type': 'object',
                              'properties': {
                                'dry_run': {'type': 'boolean'},
                                'max_discover': {
                                  'type': 'integer',
                                  'default': 50,
                                },
                              },
                            },
                            'annotations': {'destructiveHint': true},
                          },
                        ],
                      }),
                      200,
                    );
                  }
                  if (path.endsWith('/autopilot_run')) {
                    requests.add(
                      jsonDecode(request.body) as Map<String, dynamic>,
                    );
                    return http.Response(
                      '{"tool":"autopilot_run","is_error":true,"result":{"error":"confirmed_by_user is false","requested_dry_run":false}}',
                      200,
                    );
                  }
                  return http.Response('{}', 200);
                },
              ),
            ),
            statusProvider.overrideWith(
              // Allowed as far as the phone knows; the server says no.
              (ref) async => {'real_actions_allowed': true},
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('For real'));
      await tester.pumpAndSettle();
      final more = find.text('More options');
      await tester.ensureVisible(more);
      await tester.pumpAndSettle();
      await tester.tap(more);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextFormField), '37');
      await tester.ensureVisible(find.text('Start for real'));
      await tester.tap(find.text('Start for real'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Run live'));
      await tester.pumpAndSettle();
      final link = find.text('Review profile and enable live actions');
      await tester.ensureVisible(link);
      await tester.tap(link);
      await tester.pumpAndSettle();
      expect(find.text('Profile'), findsOneWidget);
      expect(find.text('Enable live emails and applications'), findsOneWidget);
      expect(profileReads, 1);
      expect(find.byType(NextRoleNavBar), findsNothing);
      expect(requests, [
        {'dry_run': false, 'max_discover': 37},
      ]);
      router.pop();
      await tester.pumpAndSettle();
      expect(find.text('Start applying'), findsOneWidget);
      expect(find.textContaining('Live request blocked.'), findsOneWidget);
      expect(find.text('Start for real'), findsOneWidget);
      expect(find.text('Start practice'), findsNothing);
      expect(
        tester
            .widget<TextFormField>(find.byType(TextFormField))
            .controller!
            .text,
        '37',
      );
      expect(requests, hasLength(1));
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  for (final initial in [
    <String, dynamic>{},
    {'dry_run': true},
  ]) {
    testWidgets('autopilot sends explicit false after consent ($initial)', (
      tester,
    ) async {
      final requests = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        testApp(
          // Allowed as far as the phone knows; the server says no.
          ProviderScope(
            overrides: [
              statusProvider.overrideWith(
                (ref) async => {'real_actions_allowed': true},
              ),
            ],
            child: ToolRunScreen(name: 'autopilot_run', initial: initial),
          ),
          client: testClient(
            handler: (request) async {
              if (request.method == 'GET') {
                return http.Response(
                  jsonEncode({
                    'tools': [
                      {
                        'name': 'autopilot_run',
                        'description': 'Full autopilot',
                        'inputSchema': {
                          'type': 'object',
                          'properties': {
                            'dry_run': {'type': 'boolean'},
                          },
                        },
                        'annotations': {'destructiveHint': true},
                      },
                    ],
                  }),
                  200,
                );
              }
              requests.add(jsonDecode(request.body) as Map<String, dynamic>);
              return http.Response(
                jsonEncode({
                  'tool': 'autopilot_run',
                  'is_error': true,
                  'result': {
                    'error':
                        'live autopilot blocked: confirmed_by_user is false',
                    'requested_dry_run': false,
                  },
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Start practice'), findsOneWidget);
      await tester.tap(find.text('For real'));
      await tester.pumpAndSettle();
      expect(find.text('Start practice'), findsNothing);
      await tester.tap(find.text('Start for real'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(requests, isEmpty);
      await tester.tap(find.text('Start for real'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Run live'));
      await tester.pumpAndSettle();
      expect(requests, [
        {'dry_run': false},
      ]);
      expect(find.textContaining('Live request blocked.'), findsOneWidget);
      expect(find.text('See progress'), findsNothing);
    });
  }
}
