import 'dart:async';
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
        final inm =
            req.headers['If-None-Match'] ?? req.headers['if-none-match'];
        seenEtags.add(inm);
        if (always404) {
          return http.Response(
            jsonEncode({
              'detail': 'this browser help request is no longer active',
            }),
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
        return http.Response(
          jsonEncode({'queued': true, 'type': sentInputs.last['type']}),
          200,
        );
      }
      if (req.url.path.endsWith('/attention_resolve')) {
        resolved.add(jsonDecode(req.body) as Map<String, dynamic>);
        return http.Response(
          jsonEncode({
            'tool': 'attention_resolve',
            'is_error': false,
            'result': {'closed': true},
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    }),
  );
}

Finder _button(String tooltip) =>
    find.byWidgetPredicate((w) => w is IconButton && w.tooltip == tooltip);

/// Taps one entry of the page menu.
Future<void> _fromMenu(WidgetTester tester, String entry) async {
  await tester.tap(find.byKey(const ValueKey('remote-view-menu')));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
  await tester.tap(find.text(entry));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

/// Shows the page keys when they are folded away.
Future<void> _showKeys(WidgetTester tester) async {
  final show = find.byTooltip('Show page keys');
  if (show.evaluate().isEmpty) return;
  await tester.tap(show);
  await tester.pump();
}

void main() {
  testWidgets(
    'unconditionally ignores letterbox taps, maps center tap, and sends 304 etag',
    (tester) async {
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
    },
  );

  testWidgets(
    'defaults to obscured text, disables IME learning, clears on pause, and handles input 401',
    (tester) async {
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
      await _fromMenu(tester, 'Open in browser');
      await tester.pump();
      expect(find.text('Fallback browser link is invalid.'), findsOneWidget);

      // 401 on input ends the session immediately.
      await _showKeys(tester);
      await tester.tap(find.text('Enter'));
      await tester.pump();
      expect(
        find.text('Authentication expired. Check your access code in Settings.'),
        findsOneWidget,
      );

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'sends text, keys, navigation, and resolves done and skip cleanly',
    (tester) async {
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

      await _showKeys(tester);
      await tester.tap(find.text('Enter'));
      await tester.pump();
      await _fromMenu(tester, 'Page back');
      await tester.pump();
      await _fromMenu(tester, 'Reload page');
      await tester.pump();

      expect(sentInputs.map((e) => e['type']).toList(), [
        'text',
        'key',
        'nav',
        'nav',
      ]);

      await tester.tap(find.text('Skip job'));
      await tester.pump();
      expect(resolved.single, {'id': 7, 'status': 'skipped'});
      expect(find.text('Skipped this job.'), findsWidgets);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('200 without ETag clears stale ETag on subsequent poll', (
    tester,
  ) async {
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

    expect(
      find.text('This browser session has ended or expired.'),
      findsOneWidget,
    );
    final callsAfter404 = seenEtags.length;
    await tester.pump(const Duration(milliseconds: 400));
    expect(seenEtags.length, callsAfter404);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'renders without overflow at 320px width and 1.3x text scale in light and dark themes',
    (tester) async {
      tester.view.physicalSize = const Size(320, 640);
      tester.view.devicePixelRatio = 1.0;
      tester.platformDispatcher.textScaleFactorTestValue = 1.3;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
        tester.platformDispatcher.clearTextScaleFactorTestValue();
      });

      for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
        final client = _mockRemoteClient(
          sentInputs: [],
          resolved: [],
          seenEtags: [],
        );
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
    },
  );

  testWidgets(
    'AttentionBanner opens the site in the app and navigates to RemoteViewScreen',
    (tester) async {
      final client = _mockRemoteClient(
        sentInputs: [],
        resolved: [],
        seenEtags: [],
      );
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
            home: Scaffold(
              body: SingleChildScrollView(child: AttentionBanner()),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Open the check'), findsOneWidget);
      await tester.tap(find.text('Other ways'));
      await tester.pump();
      expect(find.text('Use my browser'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('open-in-app-12')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.byType(RemoteViewScreen), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    '204 disables input controls and surfaces noVNC after slow connect',
    (tester) async {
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
              fallbackUrl:
                  'https://jobs.example.com/api/v1/attention/open?id=63&k=z',
              pollInterval: Duration(milliseconds: 50),
              slowConnectAfter: Duration.zero,
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(
        find.text('Page is still loading or blocked by the site.'),
        findsOneWidget,
      );
      expect(find.text('Open in browser'), findsOneWidget);
      final field = tester.widget<TextField>(
        find.byKey(const ValueKey('remote-view-text-input')),
      );
      expect(field.enabled, isFalse);
      final sendBtn = tester.widget<FilledButton>(
        find.byKey(const ValueKey('remote-view-send')),
      );
      expect(sendBtn.onPressed, isNull);
      expect(sent, isEmpty);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'capture errors replace stale frames immediately and recover without an old ETag',
    (tester) async {
      var step = 0;
      final etags = <String?>[];
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'fixture',
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          etags.add(req.headers['if-none-match']);
          if (step == 0 || step == 2) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"a"'},
            );
          }
          return http.Response(
            '',
            204,
            headers: {
              'X-Session-State': 'active',
              'X-Capture-Error': 'capture_failed',
            },
          );
        }),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 63,
              fallbackUrl: 'https://jobs.example.com/open',
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      final field = find.byKey(const ValueKey('remote-view-text-input'));
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      expect(tester.widget<TextField>(field).enabled, isTrue);
      step = 1;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(
        find.text('Could not capture the page. Retrying…'),
        findsOneWidget,
      );
      expect(find.text('Open in browser'), findsOneWidget);
      expect(tester.widget<TextField>(field).enabled, isFalse);
      step = 2;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(etags, [null, '"a"', null]);
      expect(find.text('Open in browser'), findsNothing);
      expect(tester.widget<TextField>(field).enabled, isTrue);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'waiting and starting are distinct, input 404 closes a skipped request',
    (tester) async {
      var frames = 0;
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'fixture',
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/view/input')) {
            return http.Response(
              '{"detail":"This browser request was skipped."}',
              404,
            );
          }
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          frames++;
          if (frames < 3) {
            return http.Response(
              '',
              204,
              headers: {
                'x-session-state': frames == 1 ? 'waiting' : 'starting',
              },
            );
          }
          return http.Response.bytes(_oneByOnePng, 200);
        }),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 63,
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      expect(find.text('Waiting for the browser session…'), findsOneWidget);
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(find.text('Starting the browser…'), findsOneWidget);
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      await tester.enterText(
        find.byKey(const ValueKey('remote-view-text-input')),
        'fixture',
      );
      await tester.tap(find.byKey(const ValueKey('remote-view-send')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      expect(find.text('This browser request was skipped.'), findsOneWidget);
      expect(frames, 3);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('404 with skipped detail displays specific reason', (
    tester,
  ) async {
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

  testWidgets(
    'late non-ApiException after session end does not overwrite ended message',
    (tester) async {
      var frameCalls = 0;
      final stalePoll = Completer<http.Response>();
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/view/input')) {
            return http.Response(
              jsonEncode({'detail': 'This browser request was skipped.'}),
              404,
            );
          }
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          frameCalls++;
          if (frameCalls == 1) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"e1"'},
            );
          }
          return stalePoll.future;
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 101,
              site: 'portal.example.com',
              pollInterval: Duration(milliseconds: 50),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 60));
      expect(frameCalls, 2);

      // End the session via input 404 while frame poll 2 is still in flight.
      await _showKeys(tester);
      await tester.tap(find.text('Enter'));
      await tester.pump();
      expect(find.text('This browser request was skipped.'), findsOneWidget);

      // Late non-ApiException (Error bypasses `on Exception` in ApiClient).
      stalePoll.completeError(StateError('late boom'));
      await tester.pump();
      await tester.pump();

      expect(find.text('This browser request was skipped.'), findsOneWidget);
      expect(find.text('Connection interrupted. Retrying...'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'late non-ApiException while resolving does not write error text',
    (tester) async {
      var frameCalls = 0;
      final stalePoll = Completer<http.Response>();
      final resolveCompleter = Completer<http.Response>();
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/attention_resolve')) {
            return resolveCompleter.future;
          }
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          frameCalls++;
          if (frameCalls == 1) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"e1"'},
            );
          }
          return stalePoll.future;
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 102,
              site: 'portal.example.com',
              pollInterval: Duration(milliseconds: 50),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 60));
      expect(frameCalls, 2);

      await tester.tap(find.byKey(const ValueKey('remote-view-done')));
      await tester.pump();

      stalePoll.completeError(StateError('late boom'));
      await tester.pump();
      await tester.pump();

      expect(find.text('Connection interrupted. Retrying...'), findsNothing);

      resolveCompleter.complete(
        http.Response(
          jsonEncode({
            'tool': 'attention_resolve',
            'is_error': false,
            'result': {'closed': true},
          }),
          200,
        ),
      );
      await tester.pump();
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'late non-ApiException while backgrounded does not write error text',
    (tester) async {
      var frameCalls = 0;
      final stalePoll = Completer<http.Response>();
      final afterResume = Completer<http.Response>();
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          frameCalls++;
          if (frameCalls == 1) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"e1"'},
            );
          }
          if (frameCalls == 2) return stalePoll.future;
          return afterResume.future;
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 103,
              site: 'portal.example.com',
              pollInterval: Duration(milliseconds: 50),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 60));
      expect(frameCalls, 2);

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await tester.pump();

      stalePoll.completeError(StateError('late boom'));
      await tester.pump();
      await tester.pump();

      // Resume so Flutter renders frames again (hidden/paused pauses frame scheduling).
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      await tester.pump();

      expect(find.text('Connection interrupted. Retrying...'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'capture_failed after slow connect shows fallback without conflicting slow-connect text',
    (tester) async {
      var step = 0;
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          if (step == 0) {
            return http.Response(
              '',
              204,
              headers: {'X-Session-State': 'starting'},
            );
          }
          return http.Response(
            '',
            204,
            headers: {
              'X-Session-State': 'active',
              'X-Capture-Error': 'capture_failed',
            },
          );
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 104,
              fallbackUrl: 'https://jobs.example.com/open',
              pollInterval: Duration(milliseconds: 100),
              slowConnectAfter: Duration(milliseconds: 50),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 60));
      expect(
        find.text('Page is still loading or blocked by the site.'),
        findsOneWidget,
      );
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(find.text('Open in browser'), findsOneWidget);

      step = 1;
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump();
      expect(
        find.text('Could not capture the page. Retrying…'),
        findsOneWidget,
      );
      expect(
        find.text('Page is still loading or blocked by the site.'),
        findsNothing,
      );
      expect(find.byType(CircularProgressIndicator), findsNothing);
      expect(find.text('Open in browser'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    '200 and 304 with empty url and title clear previous page metadata',
    (tester) async {
      var call = 0;
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          call++;
          if (call == 1) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {
                'etag': '"e1"',
                'x-page-url': 'https://portal.example.com/login',
                'x-page-title': 'Sign%20In',
              },
            );
          }
          if (call == 2) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"e2"', 'x-page-url': '', 'x-page-title': ''},
            );
          }
          if (call == 3) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {
                'etag': '"e3"',
                'x-page-url': 'https://portal.example.com/home',
                'x-page-title': 'Home',
              },
            );
          }
          return http.Response(
            '',
            304,
            headers: {'etag': '"e3"', 'x-page-url': '', 'x-page-title': ''},
          );
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 105,
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      expect(find.text('Sign In'), findsOneWidget);
      expect(find.text('https://portal.example.com/login'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(find.text('Sign In'), findsNothing);
      expect(find.text('https://portal.example.com/login'), findsNothing);
      expect(find.text('Remote Browser'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(find.text('Home'), findsOneWidget);
      expect(find.text('https://portal.example.com/home'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(find.text('Home'), findsNothing);
      expect(find.text('https://portal.example.com/home'), findsNothing);
      expect(find.text('Remote Browser'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'stale suspended poll does not block, overwrite, or unlock resumed poll',
    (tester) async {
      var call = 0;
      final suspendedPoll = Completer<http.Response>();
      final resumedPoll = Completer<http.Response>();
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          call++;
          if (call == 1) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {
                'etag': '"e1"',
                'x-page-url': 'https://first.example.com/',
                'x-page-title': 'First',
              },
            );
          }
          if (call == 2) return suspendedPoll.future;
          if (call == 3) return resumedPoll.future;
          return http.Response.bytes(
            _oneByOnePng,
            200,
            headers: {
              'etag': '"e4"',
              'x-page-url': 'https://after.example.com/',
              'x-page-title': 'After',
            },
          );
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 106,
              pollInterval: Duration(milliseconds: 50),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      expect(find.text('First'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 60));
      expect(call, 2);

      // Pause and resume while poll 2 is still in flight.
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await tester.pump();

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();

      // Resumed poll 3 must start immediately without waiting for stale poll 2.
      expect(call, 3);

      // Completing stale poll 2 must not overwrite state or unlock poll 4.
      suspendedPoll.complete(
        http.Response.bytes(
          _oneByOnePng,
          200,
          headers: {
            'etag': '"e2"',
            'x-page-url': 'https://stale.example.com/',
            'x-page-title': 'Stale',
          },
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text('First'), findsOneWidget);
      expect(find.text('Stale'), findsNothing);
      expect(call, 3);

      // Completing resumed poll 3 applies fresh metadata and resumes polling.
      resumedPoll.complete(
        http.Response.bytes(
          _oneByOnePng,
          200,
          headers: {
            'etag': '"e3"',
            'x-page-url': 'https://resumed.example.com/',
            'x-page-title': 'Resumed',
          },
        ),
      );
      await tester.pump();
      await tester.pump();
      expect(find.text('Resumed'), findsOneWidget);
      await tester.pump(const Duration(milliseconds: 60));
      expect(call, 4);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'capture_failed keeps typed text and lets Back/Reload work while frame inputs stay disabled',
    (tester) async {
      var step = 0;
      final sentInputs = <Map<String, dynamic>>[];
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'fixture',
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/view/input')) {
            sentInputs.add(jsonDecode(req.body) as Map<String, dynamic>);
            return http.Response('{"queued":true}', 200);
          }
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          if (step == 0 || step == 2) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"a"'},
            );
          }
          return http.Response(
            '',
            204,
            headers: {
              'X-Session-State': 'active',
              'X-Capture-Error': 'capture_failed',
            },
          );
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 201,
              fallbackUrl: 'https://jobs.example.com/open',
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      final field = find.byKey(const ValueKey('remote-view-text-input'));
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      await _showKeys(tester);
      await tester.enterText(field, 'user@example.com');
      expect(
        tester.widget<TextField>(field).controller?.text,
        'user@example.com',
      );

      step = 1;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();

      // Typed text survives a short capture failure.
      expect(
        tester.widget<TextField>(field).controller?.text,
        'user@example.com',
      );
      // Inputs requiring a frame stay disabled.
      expect(tester.widget<TextField>(field).enabled, isFalse);
      expect(
        tester
            .widget<FilledButton>(
              find.byKey(const ValueKey('remote-view-send')),
            )
            .onPressed,
        isNull,
      );
      expect(
        tester
            .widget<ActionChip>(find.widgetWithText(ActionChip, 'Enter'))
            .onPressed,
        isNull,
      );
      expect(
        tester.widget<IconButton>(_button('Scroll down')).onPressed,
        isNull,
      );

      // Reload and Back work while capture_failed is active without a frame.
      await _fromMenu(tester, 'Reload page');
      await tester.pump();
      await _fromMenu(tester, 'Page back');
      await tester.pump();
      expect(sentInputs, [
        {'type': 'nav', 'action': 'reload'},
        {'type': 'nav', 'action': 'back'},
      ]);

      // When the frame returns, input is re-enabled with the typed text intact.
      step = 2;
      await tester.pump(const Duration(milliseconds: 130));
      await tester.pump();
      expect(tester.widget<TextField>(field).enabled, isTrue);
      expect(
        tester.widget<TextField>(field).controller?.text,
        'user@example.com',
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('waiting 204 disables Back and Reload buttons', (tester) async {
    final sentInputs = <Map<String, dynamic>>[];
    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'fixture',
      httpClient: MockClient((req) async {
        if (req.url.path.endsWith('/view/input')) {
          sentInputs.add(jsonDecode(req.body) as Map<String, dynamic>);
          return http.Response('{"queued":true}', 200);
        }
        return http.Response('', 204, headers: {'X-Session-State': 'waiting'});
      }),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: const MaterialApp(
          home: RemoteViewScreen(
            attentionId: 202,
            pollInterval: Duration(seconds: 30),
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 10));
    await tester.pump();

    expect(find.text('Waiting for the browser session…'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('remote-view-menu')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    for (final entry in ['Page back', 'Reload page']) {
      final item = tester.widget<PopupMenuItem<Object?>>(
        find.ancestor(
          of: find.text(entry),
          matching: find.byWidgetPredicate((w) => w is PopupMenuItem),
        ),
      );
      expect(item.enabled, isFalse, reason: entry);
    }
    expect(sentInputs, isEmpty);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets(
    'a waiting 204 after capture_failed still clears the typed text',
    (tester) async {
      var step = 0;
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'fixture',
        httpClient: MockClient((req) async {
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          if (step == 0) {
            return http.Response.bytes(
              _oneByOnePng,
              200,
              headers: {'etag': '"a"'},
            );
          }
          return http.Response(
            '',
            204,
            headers: {
              'X-Session-State': step == 1 ? 'active' : 'waiting',
              if (step == 1) 'X-Capture-Error': 'capture_failed',
            },
          );
        }),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 202,
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      final field = find.byKey(const ValueKey('remote-view-text-input'));
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      await tester.enterText(field, 'secret');
      step = 1;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(tester.widget<TextField>(field).controller?.text, 'secret');
      step = 2;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(tester.widget<TextField>(field).controller?.text, '');
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'a late input error after the session ends shows nothing over the ended view',
    (tester) async {
      var ended = false;
      final inputReply = Completer<http.Response>();
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 'fixture',
        httpClient: MockClient((req) async {
          if (req.url.path.endsWith('/view/input')) return inputReply.future;
          if (!req.url.path.endsWith('/view/frame')) {
            return http.Response('{}', 200);
          }
          if (ended) {
            return http.Response(
              '{"detail":"This browser request was skipped."}',
              404,
            );
          }
          return http.Response(
            '',
            204,
            headers: {
              'X-Session-State': 'active',
              'X-Capture-Error': 'capture_failed',
            },
          );
        }),
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: const MaterialApp(
            home: RemoteViewScreen(
              attentionId: 203,
              pollInterval: Duration(milliseconds: 100),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump();
      await _fromMenu(tester, 'Reload page');
      ended = true;
      await tester.pump(const Duration(milliseconds: 110));
      await tester.pump();
      expect(find.text('This browser request was skipped.'), findsOneWidget);
      inputReply.complete(http.Response('{"detail":"Server is busy."}', 500));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 20));
      expect(find.byType(SnackBar), findsNothing);
      expect(find.text('This browser request was skipped.'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
