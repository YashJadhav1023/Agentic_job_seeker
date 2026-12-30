import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/remote_view_screen.dart';
import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/today_activity_sheet.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'field_finder.dart';

ApiClient _client(Future<http.Response> Function(http.Request) handler) =>
    ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 't' * 40,
      httpClient: MockClient(handler),
    );

http.Response _toolJson(String tool, Map<String, dynamic> result) =>
    http.Response(
      jsonEncode({'tool': tool, 'is_error': false, 'result': result}),
      200,
      headers: {'content-type': 'application/json'},
    );

class _FakeSettingsStore implements SettingsStore {
  @override
  Future<ServerSettings> load() async => const ServerSettings(
    baseUrl: 'https://jobs.example.com',
    token: 'tttttttttttttttttttttttttttttttttttttttt',
    fcmPermissionPrompted: true,
    themeMode: ThemeMode.light,
  );

  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  testWidgets(
    'RemoteViewScreen browser fallback button and spinner stay visible in light theme',
    (tester) async {
      var fail = true;
      final client = _client((req) async {
        if (req.url.path.endsWith('/view/frame')) {
          if (fail) {
            return http.Response(
              '',
              204,
              headers: {
                'x-session-state': 'active',
                'x-capture-error': 'capture_failed',
              },
            );
          }
          return http.Response(
            '',
            204,
            headers: {'x-session-state': 'waiting'},
          );
        }
        return http.Response('{}', 200);
      });

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const RemoteViewScreen(
              attentionId: 77,
              site: 'Naukri',
              fallbackUrl: 'https://example.com/login',
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      final btn = find.widgetWithText(OutlinedButton, 'Open in browser');
      expect(btn, findsOneWidget);
      final style = tester.widget<OutlinedButton>(btn).style;
      final bg = style?.backgroundColor?.resolve({});
      final fg = style?.foregroundColor?.resolve({});
      // Must NOT fall back to lightTheme's white surface background under white text.
      expect(bg, isNotNull);
      expect(bg, isNot(equals(fg)));
      expect(bg!.a, equals(0.0));

      // Switch to waiting state to verify spinner contrast on dark canvas.
      fail = false;
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pump(const Duration(milliseconds: 50));
      final spinner = tester.widget<CircularProgressIndicator>(
        find.byType(CircularProgressIndicator),
      );
      // The ink of the dark picture area, whatever the theme.
      final ink = NrColors.forTheme(NrPalette.blue, Brightness.dark).text;
      expect(spinner.color, ink);
      expect(ink.computeLuminance(), greaterThan(.8));

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'StatusScreen formats resume bytes as KB, omits null LLM model and max 0',
    (tester) async {
      final client = _client((req) async {
        if (req.url.path.endsWith('/hub_status')) {
          return _toolJson('hub_status', {
            'resume': {
              'exists': true,
              'original_filename': 'cv.pdf',
              'bytes': 148200,
            },
            'credentials': {
              'gmail_app_password': true,
              'gmail_user': 'a@example.com',
            },
            'login_sessions_saved': {
              'linkedin': true,
              'naukri': true,
              'indeed': true,
            },
            'llm': {'ready': true, 'provider': 'synthetic', 'model': null},
            'today': {
              'applications': 4,
              'emails_sent': 2,
              'caps': {'applications': 15, 'emails': 10},
            },
            'runs': {
              'running': ['r1'],
            },
            'autopilot': {'stopped': false, 'cooldowns': {}},
          });
        }
        return http.Response(
          jsonEncode({'running': [], 'queued': [], 'max_parallel': 2}),
          200,
        );
      });

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const StatusScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // What works is folded under the problems.
      final working = find.byKey(const ValueKey('status-working'));
      await tester.scrollUntilVisible(
        working,
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.pumpAndSettle();
      await tester.tap(working);
      await tester.pumpAndSettle();
      expect(find.textContaining('145 KB'), findsOneWidget);
      expect(find.textContaining('148200 bytes'), findsNothing);
      expect(find.textContaining('null'), findsNothing);
      expect(find.text('synthetic'), findsOneWidget);
      expect(find.textContaining('(max'), findsNothing);
      expect(find.text('running now'), findsOneWidget);
      expect(find.text('applied today'), findsOneWidget);
      expect(find.textContaining('of 15'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'ErrorPanel distinguishes HTTP 500 server error and HTTP 401 token action',
    (tester) async {
      final router = buildRouter(initialLocation: '/');
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_FakeSettingsStore()),
          ],
          child: MaterialApp.router(
            theme: AppTheme.lightTheme,
            routerConfig: router,
          ),
        ),
      );
      await tester.pump();

      await tester.pumpWidget(
        ProviderScope(
          key: UniqueKey(),
          overrides: [
            savedBaseUrlProvider.overrideWithValue('https://jobs.example.com'),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: Scaffold(
              body: ErrorPanel(
                error: ApiException('Internal failure', status: 500),
                onRetry: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Server error'), findsOneWidget);
      expect(find.text('Connection error'), findsNothing);

      final router2 = buildRouter(initialLocation: '/');
      await tester.pumpWidget(
        ProviderScope(
          key: UniqueKey(),
          overrides: [
            settingsStoreProvider.overrideWithValue(_FakeSettingsStore()),
            statusProvider.overrideWith(
              (ref) async => throw ApiException('Invalid token', status: 401),
            ),
            runsProvider.overrideWith((ref) async => const []),
            queueProvider.overrideWith(
              (ref) async => const {'running': [], 'queued': []},
            ),
            attentionProvider.overrideWith((ref) async => const []),
            pendingQuestionsProvider.overrideWith((ref) async => const []),
            memoryVaultProvider.overrideWith((ref) async => const []),
          ],
          child: JobSeekerApp(router: router2),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Your access code was not accepted'), findsOneWidget);
      expect(find.text('Update access code'), findsOneWidget);
      expect(find.text('Change server address'), findsNothing);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'ScheduleScreen does not crash when alarm_list returns non-Map tasks',
    (tester) async {
      final client = _client((req) async {
        if (req.url.path.endsWith('/alarm_list')) {
          return _toolJson('alarm_list', {
            'alarms': [],
            'tasks': ['unexpected-list-shape'],
          });
        }
        return _toolJson('hub_status', {});
      });

      await tester.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const ScheduleScreen(embedded: true),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.text('Alarms'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('a notification tap to another tab leaves no sheet over it', (
    tester,
  ) async {
    final client = _client((req) async {
      if (req.url.path.endsWith('/list_jobs')) {
        return _toolJson('list_jobs', {'jobs': [], 'total': 0});
      }
      return http.Response('{}', 200);
    });
    for (final open in <void Function(BuildContext)>[
      (c) => showTodayActivitySheet(c, 0),
      (c) => showJobDetails(c, {
        'id': 1,
        'title': 'DevOps Role',
        'company': 'Acme',
        'status': 'scored',
      }),
    ]) {
      final router = buildRouter(initialLocation: '/');
      await tester.pumpWidget(
        ProviderScope(
          key: UniqueKey(),
          overrides: [
            settingsStoreProvider.overrideWithValue(_FakeSettingsStore()),
            clientProvider.overrideWithValue(client),
            statusProvider.overrideWith((ref) async => <String, dynamic>{}),
            runsProvider.overrideWith((ref) async => const []),
            queueProvider.overrideWith(
              (ref) async => const {'running': [], 'queued': []},
            ),
            attentionProvider.overrideWith((ref) async => const []),
            pendingQuestionsProvider.overrideWith((ref) async => const []),
            memoryVaultProvider.overrideWith((ref) async => const []),
            todayActivityProvider.overrideWith(
              (ref) async => {'applications': [], 'emails_sent': []},
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();

      open(tester.element(find.byType(HomeScreen)));
      await tester.pumpAndSettle();
      expect(find.byType(BottomSheet), findsOneWidget);

      // A tapped job_match alert routes exactly like this (app.dart).
      router.go('/jobs?stage=ready');
      await tester.pumpAndSettle();

      expect(find.byType(BottomSheet), findsNothing);
      await tester.pumpWidget(const SizedBox());
      router.dispose();
    }
  });

  testWidgets('ErrorPanel shows the server error hint for a gateway timeout', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          savedBaseUrlProvider.overrideWithValue('https://jobs.example.com'),
        ],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: ErrorPanel(
              error: ApiException('Gateway Timeout', status: 504),
              onRetry: () {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Server error'), findsOneWidget);
    expect(find.textContaining('took too long'), findsNothing);
    expect(find.textContaining('unexpected error'), findsOneWidget);
  });

  testWidgets('Update access code opens Settings on the token field', (
    tester,
  ) async {
    final router = buildRouter(initialLocation: '/');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsStoreProvider.overrideWithValue(_FakeSettingsStore()),
          statusProvider.overrideWith(
            (ref) async => throw ApiException('Invalid token', status: 401),
          ),
          runsProvider.overrideWith((ref) async => const []),
          queueProvider.overrideWith(
            (ref) async => const {'running': [], 'queued': []},
          ),
          attentionProvider.overrideWith((ref) async => const []),
          pendingQuestionsProvider.overrideWith((ref) async => const []),
          memoryVaultProvider.overrideWith((ref) async => const []),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Update access code'));
    await tester.pumpAndSettle();

    bool focused(String label) => tester
        .widget<EditableText>(
          find.descendant(
            of: fieldLabelled(label),
            matching: find.byType(EditableText),
          ),
        )
        .focusNode
        .hasFocus;
    expect(focused('Access code'), isTrue);
    expect(focused('Web address'), isFalse);
    // The server answered, so Settings must not call it unreachable.
    expect(find.textContaining('Could not connect'), findsNothing);
    expect(
      find.textContaining('did not accept this access code'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });
}
