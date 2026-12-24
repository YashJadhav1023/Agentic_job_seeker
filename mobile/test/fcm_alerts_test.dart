import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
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

class _FakeFcmClient implements FcmClient {
  _FakeFcmClient({this.token = 'fcm-token-1', this.initialMessage});

  String? token;
  Map<String, dynamic>? initialMessage;
  int initializeCalls = 0;
  int permissionCalls = 0;
  int getTokenCalls = 0;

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
  }

  @override
  Future<void> requestPermission() async {
    permissionCalls++;
  }

  @override
  Future<String?> getToken() async {
    getTokenCalls++;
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

void main() {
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

      expect(find.text('NextRole'), findsOneWidget);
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
    expect(find.text('Jobs Pipeline'), findsOneWidget);
    expect(
      tester
          .widget<Semantics>(
            find.ancestor(
              of: find.byKey(const ValueKey('jobs-stage:review')),
              matching: find.byType(Semantics),
            ).first,
          )
          .properties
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
      expect(find.text("What's needed"), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(DraggableScrollableSheet),
          matching: find.text('Notice period (days)'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byType(DraggableScrollableSheet),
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

      expect(find.text("What's needed"), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(DraggableScrollableSheet),
          matching: find.text('Job Ten Title'),
        ),
        findsOneWidget,
      );

      Navigator.of(tester.element(find.byType(DraggableScrollableSheet))).pop();
      await tester.pumpAndSettle();
      expect(find.text("What's needed"), findsNothing);

      fcm.emitOpened({'kind': 'question', 'job_id': '20'});
      await tester.pumpAndSettle();

      expect(find.text("What's needed"), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(DraggableScrollableSheet),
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
}
