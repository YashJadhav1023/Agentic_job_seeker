import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/device_registration_scope.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _topic = 'synthetic_topic_123456';

Map<String, dynamic> _status({bool ntfy = false, bool telegram = false}) => {
  'ntfy': {
    'configured': ntfy,
    'server': 'https://ntfy.sh',
    'topic_hint': ntfy ? 'syn...' : '',
  },
  'telegram': {'configured': telegram},
  'last_test': {'at': null, 'sent': null},
};

class _Fake {
  _Fake({this.ntfy = false, this.telegram = false, this.test});
  bool ntfy;
  bool telegram;
  Map<String, dynamic>? test;
  final calls = <String>[];

  ApiClient client() => ApiClient(
    baseUrl: 'https://example.invalid',
    token: 'test-token',
    httpClient: MockClient((r) async {
      calls.add('${r.method} ${r.url.path}');
      switch (r.url.path) {
        case '/api/v1/notifications/status':
          return http.Response(
            jsonEncode(_status(ntfy: ntfy, telegram: telegram)),
            200,
          );
        case '/api/v1/notifications/ntfy/setup':
          ntfy = true;
          return http.Response(
            jsonEncode({
              'configured': true,
              'server': 'https://ntfy.sh',
              'topic': _topic,
              'subscribe_url': 'ntfy://ntfy.sh/$_topic',
              'web_url': 'https://ntfy.sh/$_topic',
              'install_url': 'https://play.google.com/store/apps/details?id=io.heckel.ntfy',
              'fdroid_url': 'https://f-droid.org/packages/io.heckel.ntfy/',
            }),
            200,
          );
        case '/api/v1/notifications/test':
          return http.Response(jsonEncode(test), 200);
      }
      return http.Response('{}', 404);
    }),
  );
}

Widget _app(_Fake fake, {Future<bool> Function(Uri)? openUrl}) => ProviderScope(
  overrides: [clientProvider.overrideWithValue(fake.client())],
  child: MaterialApp(
    theme: AppTheme.darkTheme,
    home: PhoneAlertsScreen(openUrl: openUrl ?? (_) async => false),
  ),
);

class _PermissionFcm extends NoopFcmClient
    implements NotificationPermissionReader {
  NotificationPermission permission = NotificationPermission.denied;
  int prompts = 0;

  @override
  Future<void> requestPermission() async => prompts++;

  @override
  Future<NotificationPermission> readNotificationPermission() async =>
      permission;
}

Finder _channel(String id, String text) => find.descendant(
  of: find.byKey(ValueKey('alert-channel:$id')),
  matching: find.text(text),
);

void main() {
  testWidgets('disabled notice follows the device permission on resume', (
    t,
  ) async {
    final fcm = _PermissionFcm();
    final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
    addTearDown(controller.dispose);
    await t.pumpWidget(
      DeviceRegistrationScope(controller: controller, child: _app(_Fake())),
    );
    await t.pumpAndSettle();
    final notice = find.textContaining('Notifications are off for NextRole');
    expect(notice, findsOneWidget);

    fcm.permission = NotificationPermission.enabled;
    t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await t.pumpAndSettle();
    expect(notice, findsNothing);
    expect(fcm.prompts, 0);
  });

  for (final (ntfy, telegram) in const [
    (false, false),
    (true, false),
    (false, true),
    (true, true),
  ]) {
    testWidgets('status shows ntfy=$ntfy telegram=$telegram', (t) async {
      await t.pumpWidget(_app(_Fake(ntfy: ntfy, telegram: telegram)));
      await t.pumpAndSettle();
      expect(
        _channel('ntfy', ntfy ? 'On' : 'Off'),
        findsOneWidget,
      );
      expect(
        _channel('telegram', telegram ? 'On' : 'Off'),
        findsOneWidget,
      );
      expect(find.text('Set up alerts on this phone'), findsOneWidget);
      expect(find.text('Send test alert'), findsOneWidget);
    });
  }

  testWidgets('setup opens the ntfy app link', (t) async {
    final opened = <Uri>[];
    final fake = _Fake();
    await t.pumpWidget(
      _app(
        fake,
        openUrl: (u) async {
          opened.add(u);
          return true;
        },
      ),
    );
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Set up alerts on this phone'));
    await t.pumpAndSettle();
    await t.tap(find.text('Set up alerts on this phone'));
    await t.pumpAndSettle();
    expect(fake.calls, contains('POST /api/v1/notifications/ntfy/setup'));
    expect(opened.single.toString(), 'ntfy://ntfy.sh/$_topic');
    expect(_channel('ntfy', 'On'), findsOneWidget);
    expect(
      find.textContaining('Install the free open-source app'),
      findsNothing,
    );
  });

  testWidgets('setup shows the two-step card when the app is missing', (
    t,
  ) async {
    final opened = <Uri>[];
    final fake = _Fake();
    await t.pumpWidget(
      _app(
        fake,
        openUrl: (u) async {
          opened.add(u);
          return u.scheme != 'ntfy';
        },
      ),
    );
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Set up alerts on this phone'));
    await t.pumpAndSettle();
    await t.tap(find.text('Set up alerts on this phone'));
    await t.pumpAndSettle();
    expect(
      find.textContaining('1. Install the free open-source app ntfy'),
      findsOneWidget,
    );
    expect(find.textContaining('2. Open ntfy, tap +'), findsOneWidget);
    expect(find.widgetWithText(SelectableText, _topic), findsOneWidget);

    String? copied;
    t.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String?;
        }
        return null;
      },
    );
    await t.ensureVisible(find.text('Copy'));
    await t.pumpAndSettle();
    await t.tap(find.text('Copy'));
    await t.pumpAndSettle();
    expect(copied, _topic);

    await t.ensureVisible(find.text('Google Play'));
    await t.pumpAndSettle();
    await t.tap(find.text('Google Play'));
    await t.ensureVisible(find.text('F-Droid'));
    await t.pumpAndSettle();
    await t.tap(find.text('F-Droid'));
    await t.pumpAndSettle();
    expect(opened.map((u) => u.host), [
      'ntfy.sh',
      'play.google.com',
      'f-droid.org',
    ]);
  });

  testWidgets('test button reports each channel on success', (t) async {
    final fake = _Fake(
      ntfy: true,
      test: {
        'sent': true,
        'channels': {'ntfy': true, 'telegram': false},
      },
    );
    await t.pumpWidget(_app(fake));
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Send test alert'));
    await t.pumpAndSettle();
    await t.tap(find.text('Send test alert'));
    await t.pumpAndSettle();
    expect(fake.calls, contains('POST /api/v1/notifications/test'));
    expect(find.text('Sent. Check your phone.'), findsOneWidget);
    expect(find.text('ntfy: sent, Telegram: not linked'), findsOneWidget);
  });

  testWidgets('test button shows the failure message', (t) async {
    final fake = _Fake(
      test: {
        'sent': false,
        'channels': {'ntfy': false, 'telegram': false},
        'message': 'No phone alerts are set up yet. Tap Set up alerts on this phone first.',
      },
    );
    await t.pumpWidget(_app(fake));
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Send test alert'));
    await t.pumpAndSettle();
    await t.tap(find.text('Send test alert'));
    await t.pumpAndSettle();
    expect(
      find.text(
        'No phone alerts are set up yet. Tap Set up alerts on this phone first.',
      ),
      findsOneWidget,
    );
    expect(find.text('ntfy: not set up, Telegram: not linked'), findsOneWidget);
    expect(find.text('Sent. Check your phone.'), findsNothing);
  });

  testWidgets('test button names a channel that failed', (t) async {
    final fake = _Fake(
      ntfy: true,
      telegram: true,
      test: {
        'sent': true,
        'channels': {'ntfy': false, 'telegram': true},
      },
    );
    await t.pumpWidget(_app(fake));
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Send test alert'));
    await t.pumpAndSettle();
    await t.tap(find.text('Send test alert'));
    await t.pumpAndSettle();
    expect(find.text('ntfy: failed, Telegram: sent'), findsOneWidget);
  });
}
