import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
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
          ToolRunScreen(name: 'autopilot_run', initial: initial),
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
      expect(
        tester.widget<SwitchListTile>(find.byType(SwitchListTile)).value,
        isTrue,
      );
      await tester.tap(find.text('Dry Run'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Run'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(requests, isEmpty);
      await tester.tap(find.text('Run'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Run live'));
      await tester.pumpAndSettle();
      expect(requests, [
        {'dry_run': false},
      ]);
      expect(find.textContaining('Live request blocked.'), findsOneWidget);
      expect(find.text('Follow live log'), findsNothing);
    });
  }
}
