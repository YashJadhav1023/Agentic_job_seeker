import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/notifications/firebase_fcm_client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/device_registration_scope.dart';
// ignore: depend_on_referenced_packages
import 'package:firebase_core_platform_interface/test.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _messagingChannel = MethodChannel('plugins.flutter.io/firebase_messaging');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  int authStatus = 0;

  setUpAll(() {
    setupFirebaseCoreMocks();
  });

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_messagingChannel, (call) async {
          if (call.method == 'Messaging#getNotificationSettings') {
            return <String, int>{'authorizationStatus': authStatus};
          }
          return null;
        });
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_messagingChannel, null);
  });

  test('maps AuthorizationStatus.deniedPermanently (3) to NotificationPermission.denied', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    const client = FirebaseFcmClient();
    await client.initialize();

    authStatus = 3; // AuthorizationStatus.deniedPermanently
    expect(
      await client.readNotificationPermission(),
      NotificationPermission.denied,
    );
  });

  testWidgets(
    'PhoneAlertsScreen warns when Firebase reports deniedPermanently',
    variant: TargetPlatformVariant.only(TargetPlatform.android),
    (tester) async {
    const fcm = FirebaseFcmClient();
    await fcm.initialize();
    authStatus = 3; // AuthorizationStatus.deniedPermanently

    final controller = FcmController(
      fcm: fcm,
      onOpenRoute: (_) {},
      permissionAlreadyPrompted: true,
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'https://example.invalid',
              token: 'fixture',
              httpClient: MockClient((r) async {
                if (r.url.path == '/api/v1/notifications/status') {
                  return http.Response(
                    jsonEncode({
                      'ntfy': {'configured': false},
                      'telegram': {'configured': false},
                      'fcm': {'configured': true, 'devices': 1},
                    }),
                    200,
                  );
                }
                return http.Response('{}', 200);
              }),
            ),
          ),
        ],
        child: DeviceRegistrationScope(
          controller: controller,
          child: MaterialApp(home: PhoneAlertsScreen(openUrl: (_) async => false)),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Notifications are off for NextRole on this device. Turn them on in Android settings.',
      ),
      findsOneWidget,
    );

    await tester.pumpWidget(const SizedBox());
    controller.dispose();
  });
}
