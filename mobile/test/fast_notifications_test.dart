import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/device_registration_scope.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _SyncFcm extends NoopFcmClient {
  _SyncFcm();
  final controller = StreamController<Map<String, dynamic>>.broadcast();

  @override
  Future<String?> getToken() async => 'device-fixture';

  @override
  Stream<Map<String, dynamic>> get onForegroundMessageData => controller.stream;
}

Widget _phoneAlerts({required int devices, bool fcmConfigured = true}) =>
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(
          ApiClient(
            baseUrl: 'https://example.invalid',
            token: 'test-token',
            httpClient: MockClient((r) async {
              switch (r.url.path) {
                case '/api/v1/notifications/status':
                  return http.Response(
                    jsonEncode({
                      'ntfy': {'configured': true},
                      'telegram': {'configured': false},
                      'fcm': {'configured': fcmConfigured, 'devices': devices},
                    }),
                    200,
                  );
                case '/api/v1/notifications/test':
                  return http.Response(
                    jsonEncode({
                      'sent': true,
                      'channels': {
                        'ntfy': true,
                        'telegram': false,
                        'fcm': true,
                      },
                    }),
                    200,
                  );
              }
              return http.Response('{}', 404);
            }),
          ),
        ),
      ],
      child: MaterialApp(
        theme: AppTheme.darkTheme,
        home: PhoneAlertsScreen(openUrl: (_) async => false),
      ),
    );

Finder _channel(String id, String text) => find.descendant(
  of: find.byKey(ValueKey('alert-channel:$id')),
  matching: find.text(text),
);

void main() {
  group('reviewLocationFromAlertData', () {
    final cases = <Map<String, dynamic>, String>{
      {'kind': 'form_question', 'job_id': '5'}: '/questions',
      {'kind': 'question'}: '/questions',
      {'kind': 'question', 'job_id': '7'}: '/jobs?stage=review&job_id=7',
      {'kind': 'login', 'attention_id': '12'}: '/attention/12/view',
      {'kind': 'human_check', 'attention_id': '15'}: '/attention/15/view',
      {'kind': 'CAPTCHA', 'attention_id': 3}: '/attention/3/view',
      // The page with exactly that code, not a Home that may show another one first.
      {'kind': 'otp', 'attention_id': '9'}: '/questions?attention_id=9',
      {'kind': 'otp'}: '/',
      {'kind': 'login', 'attention_id': '0'}: '/jobs?stage=review',
      {'kind': 'login', 'attention_id': '-2'}: '/jobs?stage=review',
      {'kind': 'login'}: '/jobs?stage=review',
      {'kind': 'site_login'}: '/tools/login_platform',
      {'kind': 'email_reply'}: '/inbox',
      {'kind': 'reply'}: '/inbox',
      {'kind': 'job_match'}: '/jobs?stage=ready',
      {'kind': 'whatsapp_reply'}: '/whatsapp',
      {'kind': 'key_alert'}: '/settings',
      {'job_id': '0'}: '/jobs?stage=review',
      {'job_id': '-5'}: '/jobs?stage=review',
      {'job_id': '42'}: '/jobs?stage=review&job_id=42',
      <String, dynamic>{}: '/jobs?stage=review',
    };
    cases.forEach((data, route) {
      test('$data -> $route', () {
        expect(reviewLocationFromAlertData(data), route);
      });
    });
  });

  test(
    'FcmController syncs on foreground push and stops after dispose',
    () async {
      final fcm = _SyncFcm();
      final seen = <Map<String, dynamic>>[];
      final c = FcmController(
        fcm: fcm,
        onOpenRoute: (_) {},
        permissionAlreadyPrompted: true,
        onSyncMessage: seen.add,
      );
      await c.start();
      fcm.controller.add({'kind': 'question'});
      await Future<void>.delayed(Duration.zero);
      expect(seen, [
        {'kind': 'question'},
      ]);
      expect(fcm.controller.hasListener, isTrue);

      c.dispose();
      await Future<void>.delayed(Duration.zero);
      expect(fcm.controller.hasListener, isFalse);
      fcm.controller.add({'kind': 'other'});
      await Future<void>.delayed(Duration.zero);
      expect(seen.length, 1);
      await fcm.controller.close();
    },
  );

  testWidgets('server count does not hide a failed device registration', (
    t,
  ) async {
    final fcm = _SyncFcm();
    final registration = FcmController(fcm: fcm, onOpenRoute: (_) {});
    var attempts = 0;
    await registration.setClient(
      ApiClient(
        baseUrl: 'https://example.invalid',
        token: 'fixture',
        httpClient: MockClient((_) async {
          attempts++;
          return http.Response('{"saved":true}', attempts == 1 ? 401 : 200);
        }),
      ),
    );
    await t.pumpWidget(
      DeviceRegistrationScope(
        controller: registration,
        child: _phoneAlerts(devices: 2),
      ),
    );
    await t.pumpAndSettle();
    expect(find.textContaining('Connected, 2 devices'), findsOneWidget);
    expect(find.textContaining('Server rejected registration'), findsOneWidget);
    await t.tap(find.text('Retry registration'));
    await t.pumpAndSettle();
    expect(
      find.text(
        'This device token is registered with the server. Allow notifications in Android settings and send a test alert to confirm delivery.',
      ),
      findsOneWidget,
    );
    expect(find.text('Retry registration'), findsNothing);
    await t.pumpWidget(const SizedBox());
    registration.dispose();
    await fcm.controller.close();
  });

  testWidgets('PhoneAlertsScreen shows 3 channels, devices and test result', (
    t,
  ) async {
    t.view.physicalSize = const Size(320, 800);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpWidget(_phoneAlerts(devices: 2));
    await t.pumpAndSettle();
    expect(_channel('fcm', 'On'), findsOneWidget);
    expect(find.textContaining('Connected, 2 devices'), findsOneWidget);
    expect(_channel('ntfy', 'On'), findsOneWidget);
    expect(_channel('telegram', 'Off'), findsOneWidget);
    expect(find.textContaining('Battery → Unrestricted'), findsOneWidget);

    await t.ensureVisible(find.text('Send test alert'));
    await t.tap(find.text('Send test alert'));
    await t.pumpAndSettle();
    expect(
      find.text('App push: sent, ntfy: sent, Telegram: not linked'),
      findsOneWidget,
    );
    expect(t.takeException(), isNull);
  });

  testWidgets('PhoneAlertsScreen shows waiting when no device registered', (
    t,
  ) async {
    await t.pumpWidget(_phoneAlerts(devices: 0));
    await t.pumpAndSettle();
    expect(
      find.textContaining('Waiting for device registration'),
      findsOneWidget,
    );
  });

  testWidgets('PhoneAlertsScreen warns when server key is missing', (t) async {
    await t.pumpWidget(_phoneAlerts(devices: 2, fcmConfigured: false));
    await t.pumpAndSettle();
    expect(
      find.textContaining('Server key missing, 2 devices'),
      findsOneWidget,
    );
  });
}
