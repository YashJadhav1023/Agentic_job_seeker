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
      return http.Response('{}', 200, headers: {'content-type': 'application/json'});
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
          'today': <String, dynamic>{'applications': 0, 'emails_sent': 0, 'caps': <String, dynamic>{}},
          'autopilot': <String, dynamic>{'stopped': false, 'cooldowns': <String, dynamic>{}},
        },
      ),
      memoryVaultProvider.overrideWith((ref) async => const <Map<String, dynamic>>[]),
    ],
    child: MaterialApp(
      theme: AppTheme.lightTheme,
      home: const FeatureMenuScreen(),
    ),
  );
}

void main() {
  testWidgets('Menu shows learned layouts and status-only site logins', (tester) async {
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
        {'host': 'a.myworkdayjobs.com', 'status': 'confirmed', 'created': '2026-12-28T10:00:00Z', 'password': 'secret-pw-123'},
        {'host': 'dice.com', 'status': 'pending', 'created': '2026-12-28T11:00:00Z', 'email': 'hidden@example.invalid'},
      ],
    );
    await tester.pumpWidget(_wrap(client));
    await tester.pumpAndSettle();

    final listScroll = find.byWidgetPredicate(
      (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
    ).first;
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(find.byKey(const ValueKey('menu-layouts')), findsOneWidget);
    expect(find.text('Saved layouts'), findsOneWidget);
    expect(find.text('2 learned'), findsOneWidget);
    expect(find.text('workday · entry'), findsOneWidget);
    expect(find.text('3✓ / 0✗'), findsOneWidget);
    expect(find.text('careers.example.com · form'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      250,
      scrollable: listScroll,
    );
    expect(find.text('Saved site logins'), findsOneWidget);
    expect(find.text('2 sites'), findsOneWidget);
    expect(find.text('a.myworkdayjobs.com'), findsOneWidget);
    expect(find.text('Confirmed'), findsOneWidget);
    expect(find.text('dice.com'), findsOneWidget);
    expect(find.text('Pending'), findsOneWidget);
    expect(find.textContaining('secret-pw-123'), findsNothing);
    expect(find.textContaining('hidden@example.invalid'), findsNothing);
  });

  testWidgets('Menu shows empty states', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.6;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(_wrap(_mockClient(layouts: const [], accounts: const [])));
    await tester.pumpAndSettle();
    final listScroll = find.byWidgetPredicate(
      (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
    ).first;
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(find.text('0 learned'), findsOneWidget);
    expect(find.textContaining('No layouts learned yet'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      250,
      scrollable: listScroll,
    );
    expect(find.textContaining('No career-site accounts created yet'), findsOneWidget);
  });

  testWidgets('Menu shows retry rows on API error', (tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.6;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      _wrap(_mockClient(layouts: const [], accounts: const [], layoutsStatus: 500, accountsStatus: 500)),
    );
    await tester.pumpAndSettle();
    final listScroll = find.byWidgetPredicate(
      (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
    ).first;
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-layouts')),
      250,
      scrollable: listScroll,
    );
    expect(find.text('Saved layouts could not be loaded.'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('menu-site-accounts')),
      250,
      scrollable: listScroll,
    );
    expect(find.text('Saved site logins could not be loaded.'), findsOneWidget);
  });
}
