import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

ApiClient _mockClient({
  required List<Map<String, dynamic>> layouts,
  required List<Map<String, dynamic>> accounts,
  int layoutsStatus = 200,
  int accountsStatus = 200,
}) {
  return ApiClient(
    baseUrl: 'https://example.test',
    token: 'tok',
    httpClient: MockClient((req) async {
      final path = req.url.path;
      if (path == '/api/v1/form-layouts') {
        return http.Response(
          jsonEncode({'layouts': layouts}),
          layoutsStatus,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path == '/api/v1/site-accounts') {
        return http.Response(
          jsonEncode({'accounts': accounts}),
          accountsStatus,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path == '/api/v1/form-questions') {
        return http.Response(
          jsonEncode({'questions': const []}),
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (path == '/api/v1/status') {
        return http.Response(
          jsonEncode({'resume': const {}, 'safety': const {}}),
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      return http.Response(
        '{}',
        200,
        headers: {'content-type': 'application/json'},
      );
    }),
  );
}

Widget _wrap(ApiClient client) {
  return ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(client),
      statusProvider.overrideWith(
        (ref) async => const <String, dynamic>{
          'resume': <String, dynamic>{},
          'today': <String, dynamic>{
            'applications': 0,
            'emails_sent': 0,
            'caps': <String, dynamic>{},
          },
          'autopilot': <String, dynamic>{
            'stopped': false,
            'cooldowns': <String, dynamic>{},
          },
        },
      ),
      memoryVaultProvider.overrideWith(
        (ref) async => const <Map<String, dynamic>>[],
      ),
    ],
    child: MaterialApp(
      theme: AppTheme.lightTheme,
      home: const FeatureMenuScreen(),
    ),
  );
}

void main() {
  testWidgets('Menu shows learned layouts and status-only site logins', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.6;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final client = _mockClient(
      layouts: [
        {
          'id': 1,
          'ats': 'workday',
          'host': 'acme.wd5.myworkdayjobs.com',
          'step_kind': 'entry',
          'success_count': 3,
          'fail_count': 0,
          'last_status': 'form_opened',
        },
        {
          'id': 2,
          'ats': '',
          'host': 'careers.example.com',
          'step_kind': 'form',
          'success_count': 1,
          'fail_count': 0,
          'last_status': 'applied',
        },
      ],
      accounts: [
        {
          'host': 'a.myworkdayjobs.com',
          'status': 'confirmed',
          'created': '2026-12-28T10:00:00Z',
          'password': 'secret-pw-123',
        },
        {
          'host': 'dice.com',
          'status': 'pending',
          'created': '2026-12-28T11:00:00Z',
          'email': 'hidden@example.invalid',
        },
      ],
    );
    await tester.pumpWidget(_wrap(client));
    await tester.pumpAndSettle();

    final listScroll = find
        .byWidgetPredicate(
          (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
        )
        .first;
    final advanced = find.text('Advanced');
    await tester.scrollUntilVisible(advanced, 250, scrollable: listScroll);
    expect(find.byKey(const ValueKey('menu-layouts')), findsNothing);
    await tester.ensureVisible(advanced);
    await tester.pumpAndSettle();
    await tester.tap(advanced);
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(find.byKey(const ValueKey('menu-layouts')), findsOneWidget);
    expect(find.text('Form layouts learned'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const ValueKey('menu-layouts')),
        matching: find.text('2'),
      ),
      findsOneWidget,
    );
    expect(find.text('workday · entry'), findsOneWidget);
    expect(find.textContaining('Worked 3, failed 0'), findsOneWidget);
    expect(find.text('careers.example.com · form'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      -250,
      scrollable: listScroll,
    );
    // The row counts the logins; each one is listed on its own screen, which
    // site_logins_screen_test covers.
    expect(find.text('Site logins'), findsOneWidget);
    expect(find.textContaining('2 company sites'), findsOneWidget);
    expect(find.textContaining('secret-pw-123'), findsNothing);
    expect(find.textContaining('hidden@example.invalid'), findsNothing);
  });

  testWidgets('Menu shows empty states', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.6;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      _wrap(_mockClient(layouts: const [], accounts: const [])),
    );
    await tester.pumpAndSettle();
    final listScroll = find
        .byWidgetPredicate(
          (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
        )
        .first;
    final advanced = find.text('Advanced');
    await tester.scrollUntilVisible(advanced, 250, scrollable: listScroll);
    expect(find.byKey(const ValueKey('menu-layouts')), findsNothing);
    await tester.ensureVisible(advanced);
    await tester.pumpAndSettle();
    await tester.tap(advanced);
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(
      find.descendant(
        of: find.byKey(const ValueKey('menu-layouts')),
        matching: find.text('0'),
      ),
      findsOneWidget,
    );
    expect(find.textContaining('No layouts learned yet'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      -250,
      scrollable: listScroll,
    );
    expect(find.text('Site logins'), findsOneWidget);
    expect(find.textContaining('0 company sites'), findsOneWidget);
  });

  testWidgets('Menu shows retry rows on API error', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.6;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      _wrap(
        _mockClient(
          layouts: const [],
          accounts: const [],
          layoutsStatus: 500,
          accountsStatus: 500,
        ),
      ),
    );
    await tester.pumpAndSettle();
    final listScroll = find
        .byWidgetPredicate(
          (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
        )
        .first;
    final advanced = find.text('Advanced');
    await tester.scrollUntilVisible(advanced, 250, scrollable: listScroll);
    expect(find.byKey(const ValueKey('menu-layouts')), findsNothing);
    await tester.ensureVisible(advanced);
    await tester.pumpAndSettle();
    await tester.tap(advanced);
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(
      find.textContaining('Saved layouts could not be loaded.'),
      findsOneWidget,
    );
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      -250,
      scrollable: listScroll,
    );
    // The combined list reports an error once the automatic retries end.
    final failed = find.text('Could not load. Open to try again.');
    for (var i = 0; i < 120 && failed.evaluate().isEmpty; i++) {
      await tester.pump(const Duration(seconds: 1));
    }
    expect(failed, findsOneWidget);
  });
}
