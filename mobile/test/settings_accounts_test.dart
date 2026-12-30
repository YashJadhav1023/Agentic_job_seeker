import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

void main() {
  testWidgets('a linked site can be disconnected only after confirming', (
    t,
  ) async {
    final calls = <String>[];
    await t.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(
              handler: (r) async {
                if (r.url.path.contains('unlink_platform')) calls.add(r.body);
                return http.Response(
                  jsonEncode({
                    'tool': 'unlink_platform',
                    'is_error': false,
                    'result': {},
                  }),
                  200,
                );
              },
            ),
          ),
          statusProvider.overrideWith(
            (ref) async => {
              'login_sessions_saved': {'linkedin': true},
            },
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const SettingsScreen(),
        ),
      ),
    );
    await t.pumpAndSettle();

    Future<void> askToDisconnect() async {
      final row = find.byKey(const ValueKey('settings-linkedin'));
      await Scrollable.ensureVisible(t.element(row), alignment: .5);
      await t.pumpAndSettle();
      await t.tap(row);
      await t.pumpAndSettle();
      expect(find.text('Sign in again'), findsOneWidget);
      await t.tap(find.text('Disconnect'));
      await t.pumpAndSettle();
      expect(find.text('Disconnect LinkedIn?'), findsOneWidget);
    }

    await askToDisconnect();
    await t.tap(find.text('Cancel'));
    await t.pumpAndSettle();
    expect(calls, isEmpty);

    await askToDisconnect();
    await t.tap(find.widgetWithText(FilledButton, 'Disconnect'));
    await t.pumpAndSettle();
    expect(calls.single, contains('linkedin'));
    expect(find.text('LinkedIn disconnected'), findsOneWidget);
  });

  testWidgets('a failed status check never reads as linked or not linked', (
    t,
  ) async {
    await t.pumpWidget(
      ProviderScope(
        retry: (_, _) => null,
        overrides: [
          clientProvider.overrideWithValue(
            testClient(handler: (_) async => http.Response('{}', 500)),
          ),
          statusProvider.overrideWith((ref) async => throw StateError('down')),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const SettingsScreen(),
        ),
      ),
    );
    await t.pumpAndSettle();
    final row = find.byKey(const ValueKey('settings-linkedin'));
    await t.scrollUntilVisible(
      row,
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(
      find.descendant(of: row, matching: find.text('Not checked')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: row, matching: find.text('Linked')),
      findsNothing,
    );
  });
}
