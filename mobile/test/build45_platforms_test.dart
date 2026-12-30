import 'dart:async';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/models/tool_spec.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _RecordingClient extends ApiClient {
  _RecordingClient() : super(baseUrl: 'http://localhost:8000', token: 't');

  final List<(String, Map<String, dynamic>)> calls = [];

  @override
  Future<ToolResult> call(
    String tool, [
    Map<String, dynamic> args = const {},
  ]) async {
    if (tool == 'hub_status') {
      return ToolResult(
        tool: tool,
        isError: false,
        result: {
          'autopilot': {'stopped': false},
        },
      );
    }
    calls.add((tool, Map<String, dynamic>.from(args)));
    return ToolResult(
      tool: tool,
      isError: false,
      result: {'dry_run': args['dry_run'] == true},
    );
  }
}

ToolSpec _autopilotTool() => ToolSpec.fromJson({
  'name': 'autopilot_run',
  'description': 'Run discovery and applying.',
  'category': 'apply',
  'annotations': {'destructiveHint': true},
  'inputSchema': {
    'type': 'object',
    'properties': {
      'platforms': {
        'type': 'array',
        'items': {
          'type': 'string',
          'enum': ['linkedin', 'naukri', 'indeed'],
        },
      },
      'dry_run': {'type': 'boolean', 'default': true},
    },
  },
});

FilterChip _chip(WidgetTester tester, String label) =>
    tester.widget<FilterChip>(
      find.ancestor(of: find.text(label), matching: find.byType(FilterChip)),
    );

void main() {
  testWidgets(
    'Linked accounts chips come from response keys in LinkedIn, Naukri, Indeed, then new-key order',
    (tester) async {
      final client = _RecordingClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith(
              (ref) async => {
                'platforms': {
                  'foundit': true,
                  'indeed': false,
                  'naukri': true,
                  'linkedin': false,
                },
              },
            ),
          ],
          child: const MaterialApp(home: ToolRunScreen(name: 'autopilot_run')),
        ),
      );
      await tester.pumpAndSettle();

      final rows = tester.widgetList<NrListRow>(
        find.byWidgetPredicate((w) {
          final key = w.key;
          return key is ValueKey<String> &&
              key.value.startsWith('autopilot-account:');
        }),
      );
      expect(
        [
          for (final row in rows)
            '${row.title}: ${(row.trailing! as LinkState).linked ? 'Linked' : 'Not linked'}',
        ],
        [
          'LinkedIn: Not linked',
          'Naukri: Linked',
          'Indeed: Not linked',
          'Foundit: Linked',
        ],
      );
    },
  );

  testWidgets(
    'Platforms chips show boardLabel names and preselect linked accounts after async load',
    (tester) async {
      final client = _RecordingClient();
      final completer = Completer<Map<String, dynamic>>();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith((ref) => completer.future),
          ],
          child: const MaterialApp(home: ToolRunScreen(name: 'autopilot_run')),
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(find.text('linkedin'), findsNothing);
      expect(find.text('naukri'), findsNothing);
      expect(find.text('indeed'), findsNothing);
      expect(_chip(tester, 'LinkedIn').selected, isFalse);
      expect(_chip(tester, 'Naukri').selected, isFalse);
      expect(_chip(tester, 'Indeed').selected, isFalse);

      completer.complete({
        'platforms': {
          'linkedin': true,
          'naukri': false,
          'indeed': true,
          'foundit': true,
        },
      });
      await tester.pumpAndSettle();

      expect(_chip(tester, 'LinkedIn').selected, isTrue);
      expect(_chip(tester, 'Naukri').selected, isFalse);
      expect(_chip(tester, 'Indeed').selected, isTrue);

      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(client.calls, hasLength(1));
      expect(client.calls.first.$1, 'autopilot_run');
      expect(client.calls.first.$2['platforms'], ['linkedin', 'indeed']);
    },
  );

  testWidgets(
    'Preselected platforms send exact edited ids when owner toggles chips',
    (tester) async {
      final client = _RecordingClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith(
              (ref) async => {
                'platforms': {
                  'linkedin': true,
                  'naukri': true,
                  'indeed': false,
                },
              },
            ),
          ],
          child: const MaterialApp(home: ToolRunScreen(name: 'autopilot_run')),
        ),
      );
      await tester.pumpAndSettle();

      expect(_chip(tester, 'LinkedIn').selected, isTrue);
      expect(_chip(tester, 'Naukri').selected, isTrue);
      expect(_chip(tester, 'Indeed').selected, isFalse);

      await tester.tap(find.widgetWithText(FilterChip, 'Naukri'));
      await tester.tap(find.widgetWithText(FilterChip, 'Indeed'));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(client.calls, hasLength(1));
      expect(client.calls.first.$2['platforms'], ['linkedin', 'indeed']);
    },
  );

  testWidgets(
    'Initial platforms are preserved and not overwritten by linked accounts',
    (tester) async {
      final client = _RecordingClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith(
              (ref) async => {
                'platforms': {
                  'linkedin': true,
                  'naukri': false,
                  'indeed': true,
                },
              },
            ),
          ],
          child: const MaterialApp(
            home: ToolRunScreen(
              name: 'autopilot_run',
              initial: {
                'platforms': ['naukri'],
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(_chip(tester, 'LinkedIn').selected, isFalse);
      expect(_chip(tester, 'Naukri').selected, isTrue);
      expect(_chip(tester, 'Indeed').selected, isFalse);

      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(client.calls.first.$2['platforms'], ['naukri']);
    },
  );

  testWidgets(
    'Owner chip tap before accounts load prevents automatic preselection overwrite',
    (tester) async {
      final client = _RecordingClient();
      final completer = Completer<Map<String, dynamic>>();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith((ref) => completer.future),
          ],
          child: const MaterialApp(home: ToolRunScreen(name: 'autopilot_run')),
        ),
      );
      await tester.pump();
      await tester.pump();

      await tester.tap(find.widgetWithText(FilterChip, 'Naukri'));
      await tester.pump();

      completer.complete({
        'platforms': {'linkedin': true, 'naukri': false, 'indeed': true},
      });
      await tester.pumpAndSettle();

      expect(_chip(tester, 'LinkedIn').selected, isFalse);
      expect(_chip(tester, 'Naukri').selected, isTrue);
      expect(_chip(tester, 'Indeed').selected, isFalse);

      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(client.calls.first.$2['platforms'], ['naukri']);
    },
  );

  testWidgets(
    'Live Not linked yet warning includes linkedin/naukri only, not indeed',
    (tester) async {
      final client = _RecordingClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(client),
            toolsProvider.overrideWith((ref) async => [_autopilotTool()]),
            accountsProvider.overrideWith(
              (ref) async => {
                'platforms': {
                  'linkedin': true,
                  'naukri': false,
                  'indeed': false,
                },
              },
            ),
          ],
          child: const MaterialApp(
            home: ToolRunScreen(
              name: 'autopilot_run',
              initial: {
                'platforms': ['linkedin', 'indeed'],
                'dry_run': false,
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(find.text('Run for real?'), findsOneWidget);
      expect(find.textContaining('Not linked yet'), findsNothing);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();

      await tester.tap(find.widgetWithText(FilterChip, 'Naukri'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('tool-run')));
      await tester.pumpAndSettle();

      expect(find.textContaining('Not linked yet: Naukri.'), findsOneWidget);
      expect(find.textContaining('Indeed'), findsWidgets);
      final dialogText = tester
          .widget<Text>(find.textContaining('Not linked yet:'))
          .data!;
      expect(dialogText, isNot(contains('Indeed')));
    },
  );
}
