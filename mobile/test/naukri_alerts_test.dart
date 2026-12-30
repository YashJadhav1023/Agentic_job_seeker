import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/naukri_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  const link = 'https://www.naukri.com/job-listings-cloud-engineer-12345';

  test('alert links are direct, deduplicated and stripped of tracking', () {
    expect(
      naukriAlertLinks(
        'Daily jobs\n<$link?recipient=private>\n'
        'https://naukri.com/job-listings-another-title-12345/ '
        '(https://www.naukri.com/job-listings-dev-ops-98765#apply).',
      ),
      {
        '12345': link,
        '98765': 'https://www.naukri.com/job-listings-dev-ops-98765',
      },
    );
  });

  test('untrusted hosts, redirects and malformed paths are ignored', () {
    for (final invalid in [
      'https://example.org/go?to=$link',
      'https://www.naukri.com/redirect?dest=$link',
      'https://www.naukri.com.evil.test/job-listings-title-1',
      'https://user@naukri.com/job-listings-title-1',
      'https://naukri.com@evil.test/job-listings-title-1',
      'https://naukri.com:8080/job-listings-title-1',
      'https://naukri.com/job-listings-test%2fother-2',
      'https://naukri.com/job-listings-abc',
      'http://www.naukri.com/job-listings-title-3',
      '$link/other',
    ]) {
      expect(naukriAlertLinks(invalid), isEmpty, reason: invalid);
    }
  });

  testWidgets('alerts preview and clear locally on a narrow phone', (
    tester,
  ) async {
    expect(
      featureGroups.values
          .expand((entries) => entries)
          .where((entry) => entry.route == '/naukri-alerts'),
      hasLength(1),
    );
    tester.view.physicalSize = const Size(320, 700);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      const MaterialApp(
        home: MediaQuery(
          data: MediaQueryData(textScaler: TextScaler.linear(1.25)),
          child: NaukriAlertsScreen(),
        ),
      ),
    );
    final input = find.byType(TextField);
    await tester.enterText(input, 'https://example.org/go?to=$link');
    await tester.pump();
    expect(find.textContaining('No direct listing'), findsOneWidget);
    expect(find.text('Open job'), findsNothing);
    await tester.enterText(input, '$link?tracking=one\n$link');
    await tester.pump();
    expect(find.text('cloud engineer'), findsOneWidget);
    expect(find.text('Open job'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.byTooltip('Clear links'));
    await tester.pump();
    expect(find.text('Open job'), findsNothing);
    expect(tester.widget<TextField>(input).controller!.text, isEmpty);
  });

  testWidgets('Gmail requires opt-in and never receives pasted text', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 700);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final calls = <String>[];
    final client = ApiClient(
      baseUrl: 'https://example.test',
      token: 'test',
      httpClient: MockClient((request) async {
        expect(request.headers['Authorization'], isNotEmpty);
        calls.add(request.method);
        expect(request.url.query, isEmpty);
        expect(request.body, isNot(contains('private')));
        if (request.method == 'POST') {
          expect(request.url.path, '/api/v1/naukri-alerts/sync');
          expect(request.body, isEmpty);
          return http.Response('{"status":"ok","saved":1,"links":1}', 200);
        }
        expect(request.url.path, '/api/v1/naukri-alerts');
        var enabled = false;
        if (request.method == 'PUT') {
          enabled = calls.length == 2;
          expect(jsonDecode(request.body), {'enabled': enabled});
        }
        return http.Response(
          jsonEncode({'enabled': enabled, 'configured': true}),
          200,
        );
      }),
    );
    addTearDown(client.close);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(home: NaukriAlertsScreen()),
      ),
    );
    await tester.enterText(find.byType(TextField), '$link?tracking=private');
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    Future<void> tap(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    await tap(find.text('Automatic alerts'));
    expect(calls, ['GET']);
    expect(find.text('Import now'), findsNothing);
    await tap(find.byType(NrSwitch));
    expect(calls, ['GET', 'PUT']);
    await tap(find.text('Import now'));
    expect(find.textContaining('Added 1 to Review'), findsOneWidget);
    await tap(find.byType(NrSwitch));
    expect(calls, ['GET', 'PUT', 'POST', 'PUT']);
    expect(find.text('Import now'), findsNothing);
    await tap(find.text('Done'));
    expect(find.text('cloud engineer'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Gmail setup is required and local paste stays available', (
    tester,
  ) async {
    final client = ApiClient(
      baseUrl: 'https://example.test',
      token: 'test',
      httpClient: MockClient((request) async {
        expect(request.method, 'GET');
        return http.Response('{"enabled":false,"configured":false}', 200);
      }),
    );
    addTearDown(client.close);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(home: NaukriAlertsScreen()),
      ),
    );
    await tester.tap(find.text('Automatic alerts'));
    await tester.pumpAndSettle();
    expect(tester.widget<NrSwitch>(find.byType(NrSwitch)).onChanged, isNull);
    expect(find.textContaining('Connect Gmail'), findsOneWidget);
    expect(find.text('Import now'), findsNothing);
    await tester.tap(find.text('Done'));
    await tester.pumpAndSettle();
    expect(find.byType(TextField), findsOneWidget);
  });
}
