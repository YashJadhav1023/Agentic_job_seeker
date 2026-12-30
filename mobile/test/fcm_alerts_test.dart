import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemorySettingsStore implements SettingsStore {
  _MemorySettingsStore([this.current = const ServerSettings()]);
  ServerSettings current;

  @override
  Future<ServerSettings> load() async => current;

  @override
  Future<void> save(ServerSettings s) async {
    current = s;
  }
}

class _SlowStore extends _MemorySettingsStore {
  final ready = Completer<ServerSettings>();
  bool fail = false;

  @override
  Future<ServerSettings> load() async {
    if (fail) throw StateError('Storage unavailable');
    return ready.future;
  }
}

class _FakeFcmClient implements FcmClient {
  _FakeFcmClient({this.token = 'fcm-token-1', this.initialMessage});

  String? token;
  Map<String, dynamic>? initialMessage;
  int initializeCalls = 0;
  int permissionCalls = 0;
  int getTokenCalls = 0;
  int initFailures = 0;
  int tokenFailures = 0;
  Completer<String?>? pendingToken;

  final _refreshController = StreamController<String>.broadcast();
  final _openedController = StreamController<Map<String, dynamic>>.broadcast();

  void emitRefresh(String newToken) {
    token = newToken;
    _refreshController.add(newToken);
  }

  void emitOpened(Map<String, dynamic> data) {
    _openedController.add(data);
  }

  @override
  Future<void> initialize() async {
    initializeCalls++;
    if (initializeCalls <= initFailures) throw StateError('Offline');
  }

  @override
  Future<void> requestPermission() async {
    permissionCalls++;
  }

  @override
  Future<String?> getToken() async {
    getTokenCalls++;
    if (getTokenCalls <= tokenFailures) throw StateError('Offline');
    if (pendingToken != null) return pendingToken!.future;
    return token;
  }

  @override
  Stream<String> get onTokenRefresh => _refreshController.stream;

  @override
  Future<Map<String, dynamic>?> getInitialMessageData() async => initialMessage;

  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData =>
      _openedController.stream;

  @override
  Stream<Map<String, dynamic>> get onForegroundMessageData =>
      const Stream.empty();

  Future<void> dispose() async {
    await _refreshController.close();
    await _openedController.close();
  }
}

class _SyncFailureFcm extends _FakeFcmClient {
  @override
  Future<void> initialize() {
    if (++initializeCalls == 1) throw StateError('Platform not ready');
    return Future.value();
  }

  @override
  Future<void> requestPermission() {
    if (++permissionCalls == 1) throw StateError('Activity not ready');
    return Future.value();
  }
}

Widget _buildScopedApp({
  required SettingsStore store,
  required http.Client mockHttp,
  required FcmClient fcm,
  required GoRouter router,
}) => ProviderScope(
  overrides: [
    settingsStoreProvider.overrideWithValue(store),
    httpClientProvider.overrideWithValue(mockHttp),
    fcmClientProvider.overrideWithValue(fcm),
    statusProvider.overrideWith((ref) async => {'today': {}}),
    attentionProvider.overrideWith((ref) async => const []),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    runsProvider.overrideWith((ref) async => const []),
  ],
  child: JobSeekerApp(router: router),
);

ApiClient _server(Future<http.Response> Function(http.Request) handler) =>
    ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'fixture',
      httpClient: MockClient(handler),
    );

void main() {
  testWidgets(
    'first launch waits for storage, offers retry and avoids a false disconnect',
    (tester) async {
      final store = _SlowStore()..fail = true;
      final fcm = _FakeFcmClient();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(store),
            fcmClientProvider.overrideWithValue(fcm),
          ],
          child: const JobSeekerApp(),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Could not open your saved settings.'), findsOneWidget);
      store.fail = false;
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(find.text('Opening NextRole…'), findsOneWidget);
      expect(find.text('3 steps to start'), findsNothing);
      expect(fcm.initializeCalls, 0);
      store.ready.complete(const ServerSettings());
      await tester.pumpAndSettle();
      expect(find.text('3 steps to start'), findsOneWidget);
      expect(fcm.initializeCalls, 1);
      expect(fcm.getTokenCalls, 0);
      await tester.pumpWidget(const SizedBox());
      await fcm.dispose();
    },
  );

  testWidgets('settings load failure still lets user open Settings', (
    tester,
  ) async {
    final store = _SlowStore()..fail = true;
    final fcm = _FakeFcmClient();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(store),
          fcmClientProvider.overrideWithValue(fcm),
        ],
        child: const JobSeekerApp(),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Could not open your saved settings.'), findsOneWidget);
    await tester.tap(find.text('Open Settings'));
    await tester.pumpAndSettle();
    expect(find.byType(SettingsScreen), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await fcm.dispose();
  });

  test('permission and theme updates keep the active connection', () async {
    final store = _MemorySettingsStore(
      const ServerSettings(
        baseUrl: 'https://example.invalid',
        token: 'fixture',
      ),
    );
    final container = ProviderContainer(
      overrides: [settingsStoreProvider.overrideWithValue(store)],
    );
    addTearDown(container.dispose);
    await container.read(settingsProvider.future);
    final first = container.read(clientProvider);
    final settings = container.read(settingsProvider.notifier);
    await settings.markFcmPermissionPrompted();
    await settings.saveThemeMode(ThemeMode.dark);
    expect(container.read(clientProvider), same(first));
    await settings.save(store.current.copyWith(token: 'changed'));
    expect(container.read(clientProvider), isNot(same(first)));
  });

  testWidgets('synchronous plugin errors and stuck preference writes recover', (
    tester,
  ) async {
    final fcm = _SyncFailureFcm();
    final write = Completer<void>();
    final controller = FcmController(
      fcm: fcm,
      onOpenRoute: (_) {},
      onPermissionPrompted: () => write.future,
    );
    await controller.setClient(
      _server((_) async => http.Response('{"saved":true}', 200)),
    );
    await tester.pump(const Duration(seconds: 2));
    expect(fcm.permissionCalls, 1);
    expect(controller.permissionAlreadyPrompted, isFalse);
    await tester.pump(const Duration(seconds: 4));
    expect(fcm.permissionCalls, 2);
    await tester.pump(const Duration(seconds: 15));
    expect(controller.value, PushRegistration.registered);
    expect(controller.permissionAlreadyPrompted, isTrue);
    expect(fcm.initializeCalls, 2);
    write.complete();
    controller.dispose();
    await fcm.dispose();
  });

  testWidgets('a newer token waits for the old upload and is saved last', (
    tester,
  ) async {
    final fcm = _FakeFcmClient();
    final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
    final response = Completer<http.Response>();
    final sent = <String>[];
    await controller.start();
    final work = controller.setClient(
      _server((request) async {
        sent.add(jsonDecode(request.body)['token'] as String);
        if (sent.length == 1) return response.future;
        return http.Response('{"saved":true}', 200);
      }),
    );
    await tester.pump();
    fcm.emitRefresh('new-token');
    await tester.pump();
    expect(sent, ['fcm-token-1']);
    response.complete(http.Response('{"saved":true}', 200));
    await work;
    await tester.pump();
    expect(sent, ['fcm-token-1', 'new-token']);
    expect(controller.value, PushRegistration.registered);
    controller.dispose();
    await fcm.dispose();
  });

  testWidgets(
    'recovers from failed init and token lookup, then requires saved=true',
    (tester) async {
      final fcm = _FakeFcmClient(initialMessage: {'kind': 'reply'})
        ..initFailures = 1
        ..tokenFailures = 1;
      final routes = <String>[];
      final controller = FcmController(fcm: fcm, onOpenRoute: routes.add);
      var posts = 0;
      final server = _server(
        (_) async => http.Response(jsonEncode({'saved': ++posts > 1}), 200),
      );
      await Future.wait([controller.start(), controller.setClient(server)]);
      expect(controller.value, PushRegistration.retrying);
      expect(fcm.permissionCalls, 0);
      await tester.pump(const Duration(seconds: 2));
      expect(fcm.initializeCalls, 2);
      expect(routes, ['/inbox']);
      expect(posts, 0);
      await tester.pump(const Duration(seconds: 4));
      expect(posts, 1);
      expect(controller.value, PushRegistration.retrying);
      await tester.pump(const Duration(seconds: 8));
      expect(controller.value, PushRegistration.registered);
      fcm.emitRefresh('fcm-token-1');
      await tester.pump(const Duration(minutes: 1));
      expect(posts, 2);
      expect(fcm.getTokenCalls, 2);
      expect(fcm.permissionCalls, 1);
      expect(routes, ['/inbox']);
      controller.dispose();
      await fcm.dispose();
    },
  );

  testWidgets('a refresh supersedes an unfinished lookup and stale retry', (
    tester,
  ) async {
    final fcm = _FakeFcmClient()..pendingToken = Completer<String?>();
    final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
    final sent = <String>[];
    final server = _server((r) async {
      sent.add(jsonDecode(r.body)['token'] as String);
      return http.Response('{"saved":true}', sent.length == 1 ? 503 : 200);
    });
    await controller.start();
    final work = controller.setClient(server);
    await tester.pump();
    fcm.emitRefresh('newer');
    await tester.pump();
    fcm.pendingToken!.complete('stale');
    await work;
    await tester.pump();
    expect(sent, ['newer']);
    fcm.emitRefresh('newest');
    await tester.pump();
    await tester.pump(const Duration(minutes: 1));
    expect(sent, ['newer', 'newest']);
    expect(controller.value, PushRegistration.registered);
    controller.dispose();
    await fcm.dispose();
  });

  testWidgets(
    'rejected credentials wait for correction, logout and disposal cancel retries',
    (tester) async {
      final fcm = _FakeFcmClient();
      final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
      var calls = 0;
      await controller.start();
      await controller.setClient(
        _server((_) async {
          calls++;
          return http.Response('{}', 401);
        }),
      );
      await tester.pump(const Duration(minutes: 1));
      expect(calls, 1);
      expect(controller.value, PushRegistration.rejected);
      final offline = _server((_) async {
        calls++;
        return http.Response('{}', 503);
      });
      await controller.setClient(offline);
      expect(controller.value, PushRegistration.retrying);
      await controller.setClient(null);
      await tester.pump(const Duration(minutes: 1));
      expect(calls, 2);
      await controller.setClient(offline);
      controller.dispose();
      await tester.pump(const Duration(minutes: 1));
      expect(calls, 3);
      await fcm.dispose();
    },
  );

  testWidgets('missing device token retries are bounded and can be restarted', (
    tester,
  ) async {
    final fcm = _FakeFcmClient(token: null);
    final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
    await controller.start();
    await controller.setClient(
      _server((_) async => http.Response('{"saved":true}', 200)),
    );
    for (final seconds in [2, 4, 8, 16, 60]) {
      await tester.pump(Duration(seconds: seconds));
    }
    expect(fcm.getTokenCalls, 5);
    expect(controller.value, PushRegistration.failed);
    fcm.token = 'restored';
    await controller.retry();
    expect(controller.value, PushRegistration.registered);
    controller.dispose();
    await fcm.dispose();
  });

  testWidgets(
    'registers FCM token once with bearer auth after server URL and token are configured',
    (tester) async {
      final fcm = _FakeFcmClient(token: 'fcm-abc-123');
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore(
        const ServerSettings(
          baseUrl: 'https://jobs.example.com',
          token: 'bearer-secret-token-1234567890123456',
        ),
      );

      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'saved': true}), 200);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      // Trigger another rebuild to confirm registration is only sent once.
      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      final fcmRequests = requests
          .where((r) => r.url.path == '/api/v1/notifications/fcm-token')
          .toList();
      expect(fcmRequests, hasLength(1));
      final req = fcmRequests.single;
      expect(req.method, 'POST');
      expect(
        req.url.toString(),
        'https://jobs.example.com/api/v1/notifications/fcm-token',
      );
      expect(
        req.headers['Authorization'],
        'Bearer bearer-secret-token-1234567890123456',
      );
      expect(jsonDecode(req.body), {
        'token': 'fcm-abc-123',
        'platform': 'android',
      });

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('re-sends FCM token on token refresh', (tester) async {
    final fcm = _FakeFcmClient(token: 'fcm-token-1');
    addTearDown(fcm.dispose);

    final store = _MemorySettingsStore(
      const ServerSettings(
        baseUrl: 'https://jobs.example.com',
        token: 'bearer-secret-token-1234567890123456',
      ),
    );

    final requests = <http.Request>[];
    final mockHttp = MockClient((req) async {
      requests.add(req);
      if (req.url.path == '/api/v1/notifications/fcm-token') {
        return http.Response(jsonEncode({'saved': true}), 200);
      }
      return http.Response('{}', 200);
    });

    final router = buildRouter(initialLocation: '/');
    addTearDown(router.dispose);

    await tester.pumpWidget(
      _buildScopedApp(
        store: store,
        mockHttp: mockHttp,
        fcm: fcm,
        router: router,
      ),
    );
    await tester.pumpAndSettle();

    fcm.emitRefresh('fcm-token-2');
    await tester.pumpAndSettle();

    final fcmBodies = requests
        .where((r) => r.url.path == '/api/v1/notifications/fcm-token')
        .map((r) => jsonDecode(r.body) as Map<String, dynamic>)
        .toList();
    expect(fcmBodies, [
      {'token': 'fcm-token-1', 'platform': 'android'},
      {'token': 'fcm-token-2', 'platform': 'android'},
    ]);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'ignores FCM token registration failure without showing an error or blocking the app',
    (tester) async {
      final fcm = _FakeFcmClient(token: 'fcm-token-1');
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore(
        const ServerSettings(
          baseUrl: 'https://jobs.example.com',
          token: 'bearer-secret-token-1234567890123456',
        ),
      );

      final mockHttp = MockClient((req) async {
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'detail': 'server boom'}), 500);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      fcm.emitRefresh('fcm-token-2');
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('home-bell')), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
      expect(find.textContaining('server boom'), findsNothing);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'asks notification permission once after server config, and not again on settings change',
    (tester) async {
      final fcm = _FakeFcmClient(token: 'fcm-token-1');
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore();
      final requests = <http.Request>[];
      final mockHttp = MockClient((req) async {
        requests.add(req);
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'saved': true}), 200);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      // Not configured yet: permission must not be requested and no token posted.
      expect(fcm.permissionCalls, 0);
      expect(
        requests.where((r) => r.url.path == '/api/v1/notifications/fcm-token'),
        isEmpty,
      );

      // Save server URL and token.
      final element = tester.element(find.byType(JobSeekerApp));
      final container = ProviderScope.containerOf(element);
      await container
          .read(settingsProvider.notifier)
          .save(
            const ServerSettings(
              baseUrl: 'https://jobs.example.com',
              token: 'bearer-secret-token-1-1234567890123456',
            ),
          );
      await tester.pumpAndSettle();
      expect(fcm.permissionCalls, 1);

      // Updating server settings re-registers token with new auth, without re-asking permission.
      await container
          .read(settingsProvider.notifier)
          .save(
            const ServerSettings(
              baseUrl: 'https://jobs2.example.com',
              token: 'bearer-secret-token-2-1234567890123456',
            ),
          );
      await tester.pumpAndSettle();
      expect(fcm.permissionCalls, 1);
      expect(
        requests
            .where((r) => r.url.path == '/api/v1/notifications/fcm-token')
            .map((r) => r.url.toString())
            .toList(),
        [
          'https://jobs.example.com/api/v1/notifications/fcm-token',
          'https://jobs2.example.com/api/v1/notifications/fcm-token',
        ],
      );

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('tapping an alert without job_id opens the Review screen', (
    tester,
  ) async {
    final fcm = _FakeFcmClient(token: 'fcm-token-1');
    addTearDown(fcm.dispose);

    final store = _MemorySettingsStore(
      const ServerSettings(
        baseUrl: 'https://jobs.example.com',
        token: 'bearer-secret-token-1234567890123456',
      ),
    );

    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/notifications/fcm-token') {
        return http.Response(jsonEncode({'saved': true}), 200);
      }
      if (req.url.path == '/api/v1/review') {
        return http.Response(jsonEncode({'counts': {}, 'items': []}), 200);
      }
      return http.Response('{}', 200);
    });

    final router = buildRouter(initialLocation: '/');
    addTearDown(router.dispose);

    await tester.pumpWidget(
      _buildScopedApp(
        store: store,
        mockHttp: mockHttp,
        fcm: fcm,
        router: router,
      ),
    );
    await tester.pumpAndSettle();

    expect(router.routerDelegate.currentConfiguration.uri.path, '/');

    fcm.emitOpened({'kind': 'review'});
    await tester.pumpAndSettle();

    expect(router.routerDelegate.currentConfiguration.uri.path, '/jobs');
    expect(
      router.routerDelegate.currentConfiguration.uri.queryParameters['stage'],
      'review',
    );
    expect(find.widgetWithText(NrHeader, 'Jobs'), findsOneWidget);
    expect(
      tester
          .widget<NrChip>(find.byKey(const ValueKey('jobs-stage:review')))
          .selected,
      isTrue,
    );

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'tapping a cold-start alert with job_id opens the Review screen for that job',
    (tester) async {
      final fcm = _FakeFcmClient(
        token: 'fcm-token-1',
        initialMessage: const {'kind': 'answer', 'job_id': '452'},
      );
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore(
        const ServerSettings(
          baseUrl: 'https://jobs.example.com',
          token: 'bearer-secret-token-1234567890123456',
        ),
      );

      final mockHttp = MockClient((req) async {
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'saved': true}), 200);
        }
        if (req.url.path == '/api/v1/review') {
          return http.Response(
            jsonEncode({
              'counts': {'answer': 1, 'error': 1},
              'items': [
                {
                  'job_id': 461,
                  'task_id': 550,
                  'title': 'Platform Engineer',
                  'company': 'Cloud Labs',
                  'platform': 'linkedin',
                  'url': 'https://example.com/job/461',
                  'need': 'error',
                  'reason': 'Network timeout.',
                  'questions': <Map<String, dynamic>>[],
                },
                {
                  'job_id': 452,
                  'task_id': 544,
                  'title': 'Site Reliability Engineer',
                  'company': 'Example Co',
                  'platform': 'career',
                  'url': 'https://example.com/job/452',
                  'need': 'answer',
                  'reason': 'The bot needs 1 answer to finish this form.',
                  'questions': [
                    {
                      'id': 31,
                      'question': 'Notice period (days)',
                      'options': <String>[],
                      'answer': null,
                    },
                  ],
                },
              ],
            }),
            200,
          );
        }
        if (req.url.path == '/api/v1/jobs/452/resume-match') {
          return http.Response(jsonEncode({'score': 80}), 200);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      expect(router.routerDelegate.currentConfiguration.uri.path, '/jobs');
      expect(
        router.routerDelegate.currentConfiguration.uri.queryParameters['stage'],
        'review',
      );
      expect(find.textContaining('1 question. We never guess'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(NrSheet),
          matching: find.text('Notice period (days)'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byType(NrSheet),
          matching: find.text('Network timeout.'),
        ),
        findsNothing,
      );

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'opening a review alert for a new job does not reuse the stale cached '
    'review list',
    (tester) async {
      Map<String, dynamic> reviewJob(int id) => {
        'job_id': id,
        'task_id': 500 + id,
        'title': id == 10 ? 'Job Ten Title' : 'Job Twenty Title',
        'company': 'Example Co',
        'platform': 'career',
        'url': 'https://example.com/job/$id',
        'need': 'answer',
        'reason': 'The bot needs 1 answer to finish this form.',
        'questions': [
          {
            'id': 100 + id,
            'question': 'Notice period (days)',
            'options': <String>[],
            'answer': null,
          },
        ],
      };

      final fcm = _FakeFcmClient(token: 'fcm-token-1');
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore(
        const ServerSettings(
          baseUrl: 'https://jobs.example.com',
          token: 'bearer-secret-token-1234567890123456',
        ),
      );

      var reviewCalls = 0;
      final mockHttp = MockClient((req) async {
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'saved': true}), 200);
        }
        if (req.url.path == '/api/v1/review') {
          reviewCalls++;
          final call = reviewCalls;
          if (call > 1) {
            await Future<void>.delayed(const Duration(milliseconds: 100));
          }
          return http.Response(
            jsonEncode({
              'counts': {'answer': call == 1 ? 1 : 2},
              'items': call == 1
                  ? [reviewJob(10)]
                  : [reviewJob(10), reviewJob(20)],
            }),
            200,
          );
        }
        if (req.url.path.startsWith('/api/v1/jobs/')) {
          return http.Response(jsonEncode({'score': 80}), 200);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();

      fcm.emitOpened({'kind': 'question', 'job_id': '10'});
      await tester.pumpAndSettle();

      expect(find.textContaining('1 question. We never guess'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(NrSheet),
          matching: find.text('Job Ten Title'),
        ),
        findsOneWidget,
      );

      Navigator.of(tester.element(find.byType(NrSheet))).pop();
      await tester.pumpAndSettle();
      expect(find.textContaining('1 question. We never guess'), findsNothing);

      fcm.emitOpened({'kind': 'question', 'job_id': '20'});
      await tester.pumpAndSettle();

      expect(find.textContaining('1 question. We never guess'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(NrSheet),
          matching: find.text('Job Twenty Title'),
        ),
        findsOneWidget,
      );

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'does not re-request notification permission across app restarts',
    (tester) async {
      final fcm = _FakeFcmClient(token: 'fcm-token-1');
      addTearDown(fcm.dispose);

      final store = _MemorySettingsStore(
        const ServerSettings(
          baseUrl: 'https://jobs.example.com',
          token: 'bearer-secret-token-1234567890123456',
        ),
      );

      final mockHttp = MockClient((req) async {
        if (req.url.path == '/api/v1/notifications/fcm-token') {
          return http.Response(jsonEncode({'saved': true}), 200);
        }
        return http.Response('{}', 200);
      });

      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router,
        ),
      );
      await tester.pumpAndSettle();
      expect(fcm.permissionCalls, 1);
      expect(store.current.fcmPermissionPrompted, isTrue);

      await tester.pumpWidget(const SizedBox());
      await tester.pumpAndSettle();

      final router2 = buildRouter(initialLocation: '/');
      addTearDown(router2.dispose);

      await tester.pumpWidget(
        _buildScopedApp(
          store: store,
          mockHttp: mockHttp,
          fcm: fcm,
          router: router2,
        ),
      );
      await tester.pumpAndSettle();
      expect(fcm.permissionCalls, 1);

      await tester.pumpWidget(const SizedBox());
    },
  );
  testWidgets('corrected credentials register after a 401 without looping', (
    tester,
  ) async {
    final fcm = _FakeFcmClient();
    final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
    var rejectedCalls = 0;
    await controller.start();
    await controller.setClient(
      _server((_) async {
        rejectedCalls++;
        return http.Response('{}', 401);
      }),
    );
    await tester.pump(const Duration(minutes: 1));
    expect(rejectedCalls, 1);
    expect(controller.value, PushRegistration.rejected);
    final sent = <String>[];
    await controller.setClient(
      _server((r) async {
        sent.add(r.headers['Authorization'] ?? '');
        return http.Response('{"saved":true}', 200);
      }),
    );
    expect(controller.value, PushRegistration.registered);
    await tester.pump(const Duration(minutes: 1));
    expect(rejectedCalls, 1);
    expect(sent, ['Bearer fixture']);
    controller.dispose();
    await fcm.dispose();
  });

  for (final status in [408, 429, 503]) {
    testWidgets(
      '$status retries on a bounded backoff, then manual retry works',
      (tester) async {
        final fcm = _FakeFcmClient();
        final controller = FcmController(fcm: fcm, onOpenRoute: (_) {});
        var calls = 0;
        var healthy = false;
        await controller.start();
        await controller.setClient(
          _server((_) async {
            calls++;
            return healthy
                ? http.Response('{"saved":true}', 200)
                : http.Response('{}', status);
          }),
        );
        expect(calls, 1);
        expect(controller.value, PushRegistration.retrying);
        for (final seconds in [2, 4, 8, 16]) {
          await tester.pump(Duration(seconds: seconds - 1));
          expect(calls, 1 + [2, 4, 8, 16].indexOf(seconds));
          await tester.pump(const Duration(seconds: 1));
          expect(calls, 2 + [2, 4, 8, 16].indexOf(seconds));
        }
        expect(calls, 5);
        expect(controller.value, PushRegistration.failed);
        await tester.pump(const Duration(minutes: 5));
        expect(calls, 5);
        healthy = true;
        await controller.retry();
        expect(calls, 6);
        expect(controller.value, PushRegistration.registered);
        controller.dispose();
        await fcm.dispose();
      },
    );
  }

  test(
    'storage load error keeps saved data and recovers on invalidate',
    () async {
      final store = _SlowStore()
        ..current = const ServerSettings(
          baseUrl: 'https://example.invalid',
          token: 'fixture',
        )
        ..fail = true;
      final container = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(store)],
      );
      addTearDown(container.dispose);
      final sub = container.listen(settingsProvider, (_, _) {});
      addTearDown(sub.close);
      await expectLater(
        container.read(settingsProvider.future),
        throwsStateError,
      );
      expect(container.read(settingsProvider).hasError, isTrue);
      expect(store.current.token, 'fixture');
      store.fail = false;
      store.ready.complete(store.current);
      container.invalidate(settingsProvider);
      final recovered = await container.read(settingsProvider.future);
      expect(recovered.token, 'fixture');
      expect(recovered.baseUrl, 'https://example.invalid');
      expect(container.read(clientProvider), isNotNull);
    },
  );

  testWidgets(
    '400 rejection clears cached token so retry fetches a fresh one',
    (tester) async {
      final fcm = _FakeFcmClient();
      var tokenCalls = 0;
      final tokens = <String>[];
      final controller = FcmController(
        fcm: _TokenSeqFcm(fcm, () => 'tok-${++tokenCalls}'),
        onOpenRoute: (_) {},
        permissionAlreadyPrompted: true,
      );
      await controller.start();
      await controller.setClient(
        _server((r) async {
          tokens.add(r.body);
          return tokens.length == 1
              ? http.Response('{}', 400)
              : http.Response('{"saved":true}', 200);
        }),
      );
      await tester.pump(const Duration(minutes: 1));
      expect(controller.value, PushRegistration.rejected);
      expect(tokens.length, 1);
      await controller.retry();
      expect(controller.value, PushRegistration.registered);
      expect(tokenCalls, 2);
      expect(tokens.length, 2);
      expect(tokens[1], isNot(tokens[0]));
      controller.dispose();
      await fcm.dispose();
    },
  );
}

class _TokenSeqFcm implements FcmClient {
  _TokenSeqFcm(this._base, this._next);
  final _FakeFcmClient _base;
  final String Function() _next;

  @override
  Future<void> initialize() => _base.initialize();
  @override
  Future<void> requestPermission() => _base.requestPermission();
  @override
  Future<String?> getToken() async => _next();
  @override
  Stream<String> get onTokenRefresh => _base.onTokenRefresh;
  @override
  Future<Map<String, dynamic>?> getInitialMessageData() =>
      _base.getInitialMessageData();
  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData =>
      _base.onMessageOpenedAppData;
  @override
  Stream<Map<String, dynamic>> get onForegroundMessageData =>
      _base.onForegroundMessageData;
}
