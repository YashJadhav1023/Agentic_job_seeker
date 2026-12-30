import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/models/tool_spec.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeBatchCClient extends ApiClient {
  _FakeBatchCClient() : super(baseUrl: 'http://localhost:8000', token: 't');

  @override
  Future<Map<String, dynamic>> run(String id, {int tail = 80}) async => {
    'id': id,
    'kind': 'global_search',
    'state': 'ok',
    'dry_run': true,
    'started': '2026-12-21T00:00:00Z',
    'finished': '2026-12-21T00:01:00Z',
    'log_tail': <String>[],
    'application_outcomes': <Map<String, dynamic>>[],
    'outcome_summary': {
      'found': 1,
      'good': 1,
      'job_ids': [42],
      'discovered_jobs': [
        {
          'id': 42,
          'title': 'Platform SRE',
          'company': 'Acme Cloud',
          'location': 'Pune',
          'source': 'linkedin',
          'score': 88,
          'status': 'scored',
        },
      ],
    },
  };
}

void main() {
  testWidgets(
    'Bug 11: RunDetailScreen displays discovered_jobs from outcome_summary',
    (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(_FakeBatchCClient()),
            profileProvider.overrideWith((ref) async => {'profile': {}}),
          ],
          child: const MaterialApp(home: RunDetailScreen(runId: 'gs-run-42')),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Discovered jobs (1)'), findsOneWidget);
      expect(find.text('Platform SRE'), findsOneWidget);
      expect(find.text('View jobs'), findsOneWidget);
    },
  );

  testWidgets(
    'Bug 12: ToolRunScreen shows Linked / Not linked badges for autopilot_run',
    (tester) async {
      final tool = ToolSpec.fromJson({
        'name': 'autopilot_run',
        'description': 'Run discovery and applying.',
        'category': 'apply',
        'inputSchema': {
          'type': 'object',
          'properties': {
            'dry_run': {'type': 'boolean', 'default': true},
          },
        },
      });
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            toolsProvider.overrideWith((ref) async => [tool]),
            accountsProvider.overrideWith(
              (ref) async => {
                'platforms': {'linkedin': true, 'naukri': false},
              },
            ),
          ],
          child: const MaterialApp(home: ToolRunScreen(name: 'autopilot_run')),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Linked accounts'), findsOneWidget);
      for (final (id, state) in [
        // The server only knows that a sign-in was saved.
        ('linkedin', 'Saved, not checked yet'),
        ('naukri', 'Not signed in'),
      ]) {
        expect(
          find.descendant(
            of: find.byKey(ValueKey('autopilot-account:$id')),
            matching: find.text(state),
          ),
          findsOneWidget,
        );
      }
    },
  );
}
