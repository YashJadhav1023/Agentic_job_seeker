import 'dart:convert';
import 'dart:typed_data';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/remote_view_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final Uint8List _oneByOnePng = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
);

ApiClient _mockRemoteClient({
  required List<Map<String, dynamic>> sentInputs,
  required List<Map<String, dynamic>> resolved,
  required List<String?> seenEtags,
  int pageWidth = 1280,
  int pageHeight = 640,
  bool always404 = false,
  bool input401 = false,
  bool omitEtagOnSecond200 = false,
}) {
  var frameCalls = 0;
  return ApiClient(
    baseUrl: 'https://jobs.example.com',
    token: 't' * 40,
    httpClient: MockClient((req) async {
      if (req.url.path.endsWith('/view/frame')) {
        frameCalls++;
        final inm = req.headers['If-None-Match'] ?? req.headers['if-none-match'];
        seenEtags.add(inm);
        if (always404) {
          return http.Response(
            jsonEncode({'detail': 'this browser help request is no longer active'}),
            404,
          );
        }
        if (omitEtagOnSecond200 && frameCalls == 2) {
          return http.Response.bytes(
            _oneByOnePng,
            200,
            headers: {
              'content-type': 'image/jpeg',
              'x-page-width': '$pageWidth',
              'x-page-height': '$pageHeight',
            },
          );
        }
        if (!omitEtagOnSecond200 && inm == '"etag1"') {
          return http.Response(
            '',
            304,
            headers: {
              'etag': '"etag1"',
              'x-page-width': '$pageWidth',
              'x-page-height': '$pageHeight',
              'x-page-url': 'https://portal.example.com/login',
              'x-page-title': 'Sign%20In',
            },
          );
        }
        return http.Response.bytes(
          _oneByOnePng,
          200,
          headers: {
            'content-type': 'image/jpeg',
            'etag': '"etag1"',
            'x-page-width': '$pageWidth',
            'x-page-height': '$pageHeight',
            'x-page-url': 'https://portal.example.com/login',
            'x-page-title': 'Sign%20In',
          },
        );
      }
      if (req.url.path.endsWith('/view/input')) {
        if (input401) {
          return http.Response(jsonEncode({'detail': 'unauthorized'}), 401);
        }
        sentInputs.add(jsonDecode(req.body) as Map<String, dynamic>);
        return http.Response(jsonEncode({'queued': true, 'type': sentInputs.last['type']}), 200);
      }
      if (req.url.path.endsWith('/attention_resolve')) {
        resolved.add(jsonDecode(req.body) as Map<String, dynamic>);
        return http.Response(
          jsonEncode({'tool': 'attention_resolve', 'is_error': false, 'result': {'closed': true}}),
          200,
        );
      }
      return http.Response('{}', 200);
    }),
  );
}

void main() {
  testWidgets('unconditionally ignores letterbox taps, maps center tap, and sends 304 etag', (tester) async {
    tester.view.physicalSize = const Size(400, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final sentInputs = <Map<String, dynamic>>[];
    final resolved = <Map<String, dynamic>>[];
    final seenEtags = <String?>[];
    final client = _mockRemoteClient(
      sentInputs: sentInputs,
      resolved: resolved,
      seenEtags: seenEtags,
      pageWidth: 1280,
      pageHeight: 640,
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 42,
            site: 'portal.example.com',
            pollInterval: Duration(milliseconds: 200),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final canvas = find.byKey(const ValueKey('remote-view-canvas'));
    final rect = tester.getRect(canvas);
    expect(rect.height, greaterThan(rect.width / 2 + 20));

    await tester.pump(const Duration(milliseconds: 250));
    expect(seenEtags, contains('"etag1"'));

    // Top letterbox tap must be ignored unconditionally.
    await tester.tapAt(Offset(rect.center.dx, rect.top + 4));
    await tester.pump();
    expect(sentInputs, isEmpty);

    // Center tap maps to (0.5, 0.5).
    await tester.tapAt(rect.center);
    await tester.pump();
    expect(sentInputs, hasLength(1));
    expect(sentInputs.single['type'], 'click');
    expect((sentInputs.single['x'] as num).toDouble(), closeTo(0.5, 0.02));
    expect((sentInputs.single['y'] as num).toDouble(), closeTo(0.5, 0.02));

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('defaults to obscured text, disables IME learning, clears on pause, and handles input 401', (tester) async {
    final sentInputs = <Map<String, dynamic>>[];
    final client = _mockRemoteClient(
      sentInputs: sentInputs,
      resolved: [],
      seenEtags: [],
      input401: true,
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 8,
            site: 'portal.example.com',
            kind: 'login',
            fallbackUrl: 'javascript:alert(1)',
            pollInterval: Duration(seconds: 30),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final fieldFinder = find.byKey(const ValueKey('remote-view-text-input'));
    final tf = tester.widget<TextField>(fieldFinder);
    expect(tf.obscureText, isTrue);
    expect(tf.enableIMEPersonalizedLearning, isFalse);

    await tester.enterText(fieldFinder, 'secret-password');
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump();
    expect(tester.widget<TextField>(fieldFinder).controller?.text, isEmpty);

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();

    // Invalid fallback URL scheme is safely rejected.
    await tester.tap(find.byTooltip('Open in browser (noVNC)'));
    await tester.pump();
    expect(find.text('Fallback browser link is invalid.'), findsOneWidget);

    // 401 on input ends the session immediately.
    await tester.tap(find.text('Enter'));
    await tester.pump();
    expect(find.text('Authentication expired. Check your API token in Settings.'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('sends text, keys, navigation, and resolves done and skip cleanly', (tester) async {
    final sentInputs = <Map<String, dynamic>>[];
    final resolved = <Map<String, dynamic>>[];
    final client = _mockRemoteClient(
      sentInputs: sentInputs,
      resolved: resolved,
      seenEtags: [],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 7,
            site: 'quadrasystems.net',
            fallbackUrl: 'https://jobs.example.com/open?id=7',
            pollInterval: Duration(seconds: 30),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final field = find.byKey(const ValueKey('remote-view-text-input'));
    await tester.enterText(field, 'user@example.com');
    await tester.tap(find.byKey(const ValueKey('remote-view-send')));
    await tester.pump();
    expect(tester.widget<TextField>(field).controller?.text, isEmpty);

    await tester.tap(find.text('Enter'));
    await tester.pump();
    await tester.tap(find.byTooltip('Page back'));
    await tester.pump();
    await tester.tap(find.byTooltip('Reload page'));
    await tester.pump();

    expect(sentInputs.map((e) => e['type']).toList(), ['text', 'key', 'nav', 'nav']);

    await tester.tap(find.text('Skip Job'));
    await tester.pump();
    expect(resolved.single, {'id': 7, 'status': 'skipped'});
    expect(find.text('Skipped this job.'), findsWidgets);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('200 without ETag clears stale ETag on subsequent poll', (tester) async {
    final seenEtags = <String?>[];
    final client = _mockRemoteClient(
      sentInputs: [],
      resolved: [],
      seenEtags: seenEtags,
      omitEtagOnSecond200: true,
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 6,
            site: 'portal.example.com',
            pollInterval: Duration(milliseconds: 100),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 150));
    await tester.pump(const Duration(milliseconds: 150));
    expect(seenEtags.length, greaterThanOrEqualTo(3));
    expect(seenEtags[1], '"etag1"');
    expect(seenEtags[2], isNull);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('404 stops polling and renders expired view', (tester) async {
    final seenEtags = <String?>[];
    final client = _mockRemoteClient(
      sentInputs: [],
      resolved: [],
      seenEtags: seenEtags,
      always404: true,
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 99,
            site: 'expired.example.com',
            pollInterval: Duration(milliseconds: 100),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.text('This browser session has ended or expired.'), findsOneWidget);
    final callsAfter404 = seenEtags.length;
    await tester.pump(const Duration(milliseconds: 400));
    expect(seenEtags.length, callsAfter404);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('renders without overflow at 320px width and 1.3x text scale in light and dark themes', (tester) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1.0;
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
      tester.platformDispatcher.clearTextScaleFactorTestValue();
    });

    for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
      final client = _mockRemoteClient(sentInputs: [], resolved: [], seenEtags: []);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: theme,
            home: const RemoteViewScreen(
              attentionId: 5,
              site: 'very-long-career-portal.example.com',
              job: 'Senior Platform Reliability Engineer @ Enterprise Corp',
              fallbackUrl: 'https://jobs.example.com/open?id=5',
              pollInterval: Duration(seconds: 30),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(tester.takeException(), isNull);
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('AttentionBanner shows Open in app and navigates to RemoteViewScreen', (tester) async {
    final client = _mockRemoteClient(sentInputs: [], resolved: [], seenEtags: []);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
          attentionProvider.overrideWith(
            (ref) async => [
              {
                'id': 12,
                'kind': 'human_check',
                'site': 'quadrasystems.net',
                'job': 'AWS DevOps Engineer',
                'needs_value': false,
                'open_url': 'https://jobs.example.com/api/v1/attention/open?id=12&k=z',
                'minutes_left': 12,
              },
            ],
          ),
        ],
        child: const MaterialApp(
          home: Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
        ),
      ),
    );
    await tester.pump();
    expect(find.text('Open in app'), findsOneWidget);
    expect(find.text('Sign In / Register'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('open-in-app-12')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(RemoteViewScreen), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('204 disables input controls and surfaces noVNC after slow connect', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 't' * 40,
      httpClient: MockClient((req) async {
        if (req.url.path.endsWith('/view/frame')) {
          return http.Response('', 204);
        }
        if (req.url.path.endsWith('/view/input')) {
          sent.add(jsonDecode(req.body) as Map<String, dynamic>);
          return http.Response('{"queued":true}', 200);
        }
        return http.Response('{}', 200);
      }),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 63,
            site: 'Naukri',
            fallbackUrl: 'https://jobs.example.com/api/v1/attention/open?id=63&k=z',
            pollInterval: Duration(milliseconds: 50),
            slowConnectAfter: Duration.zero,
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.text('Page is still loading or blocked by the site.'), findsOneWidget);
    expect(find.text('Open in browser (noVNC)'), findsOneWidget);
    final field = tester.widget<TextField>(find.byKey(const ValueKey('remote-view-text-input')));
    expect(field.enabled, isFalse);
    final sendBtn = tester.widget<FilledButton>(find.byKey(const ValueKey('remote-view-send')));
    expect(sendBtn.onPressed, isNull);
    expect(sent, isEmpty);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('404 with skipped detail displays specific reason', (tester) async {
    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 't' * 40,
      httpClient: MockClient((req) async {
        return http.Response(
          jsonEncode({'detail': 'This browser request was skipped.'}),
          404,
        );
      }),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 63,
            site: 'Naukri',
            pollInterval: Duration(milliseconds: 50),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.text('This browser request was skipped.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}
