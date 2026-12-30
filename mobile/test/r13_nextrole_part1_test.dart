import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart' show NrSwitch;
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemoryStore implements SettingsStore {
  _MemoryStore([this.current = const ServerSettings()]);
  ServerSettings current;
  int saves = 0;

  @override
  Future<ServerSettings> load() async => current;

  @override
  Future<void> save(ServerSettings s) async {
    saves++;
    current = s;
  }
}

const _status = <String, dynamic>{
  'candidate': 'Asha Rao',
  'resume': {'exists': true, 'original_filename': 'Asha_CV.pdf'},
  'missing_profile_fields': [],
  'dry_run_default': true,
  'real_actions_allowed': true,
  'send_window': '09:00-18:00, every day (autopilot.send_window)',
  'today': {
    'applications': 7,
    'emails_sent': 3,
    'caps': {'applications': 40, 'emails': 12},
  },
  'autopilot': {'stopped': false, 'cooldowns': {}},
  'login_sessions_saved': {'linkedin': true, 'naukri': true, 'indeed': false},
};

final _questions = [
  {'id': 9, 'question': 'Notice period?', 'answer': '30 days', 'seen': 4},
  {'id': 8, 'question': 'Current CTC?', 'answer': '900000', 'seen': 2},
  {'id': 7, 'question': 'Earliest joining date?', 'answer': null, 'seen': 1},
];

ApiClient _client(
  List<String> calls, {
  Map<String, dynamic>? toolBody,
  bool failQuestions = false,
}) => ApiClient(
  baseUrl: 'https://jobs.example.com',
  token: 'x' * 40,
  httpClient: MockClient((req) async {
    calls.add('${req.method} ${req.url.path}');
    if (req.url.path == '/api/v1/review') {
      if (failQuestions) return http.Response('{"detail":"boom"}', 500);
      return http.Response(jsonEncode({'items': [], 'counts': {}}), 200);
    }
    if (req.url.path == '/api/v1/form-questions') {
      if (failQuestions) return http.Response('{"detail":"boom"}', 500);
      final all = req.url.queryParameters['all'] == 'true';
      return http.Response(
        jsonEncode({
          'questions': all
              ? _questions
              : _questions.where((q) => q['answer'] == null).toList(),
        }),
        200,
      );
    }
    if (req.url.path == '/api/v1/notifications/test') {
      return http.Response(jsonEncode({'sent': true}), 200);
    }
    if (req.url.path == '/api/v1/profile') {
      return http.Response(
        jsonEncode({
          'autopilot': {
            'company_blocklist': ['acme'],
          },
        }),
        200,
      );
    }
    if (req.url.path.startsWith('/api/v1/tools/')) {
      return http.Response(
        jsonEncode({
          'tool': req.url.pathSegments.last,
          'is_error': false,
          'result': toolBody ?? {'ok': true},
        }),
        200,
      );
    }
    return http.Response('{}', 200);
  }),
);

Widget _app(
  Widget home, {
  required ApiClient client,
  ThemeMode mode = ThemeMode.light,
  Map<String, dynamic> status = _status,
  bool noRetry = false,
  bool failReview = false,
}) => ProviderScope(
  retry: noRetry ? (_, _) => null : null,
  overrides: [
    clientProvider.overrideWithValue(client),
    statusProvider.overrideWith((ref) async => status),
    attentionProvider.overrideWith((ref) async => []),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    runsProvider.overrideWith((ref) async => []),
    reviewProvider.overrideWith(
      (ref) async => failReview
          ? throw Exception('boom')
          : {'counts': <String, int>{}, 'items': []},
    ),
  ],
  child: MaterialApp(
    theme: AppTheme.lightTheme,
    darkTheme: AppTheme.darkTheme,
    themeMode: mode,
    home: home,
  ),
);

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(390, 844);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  group('theme persistence', () {
    test('a chosen theme is saved and restored after a restart', () async {
      final store = _MemoryStore(
        const ServerSettings(baseUrl: 'https://jobs.example.com', token: 't'),
      );
      final first = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(store)],
      );
      await first.read(settingsProvider.future);
      expect(first.read(themeModeProvider), ThemeMode.light);
      first.read(themeModeProvider.notifier).setMode(ThemeMode.dark);
      await Future<void>.delayed(Duration.zero);
      first.dispose();
      expect(store.current.themeMode, ThemeMode.dark);
      // The server address and token are untouched by the theme save.
      expect(store.current.baseUrl, 'https://jobs.example.com');
      expect(store.current.token, 't');

      // "Restart": a brand-new container reading the same storage.
      final second = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(store)],
      );
      addTearDown(second.dispose);
      second.listen(themeModeProvider, (_, _) {});
      await second.read(settingsProvider.future);
      expect(second.read(themeModeProvider), ThemeMode.dark);
    });

    testWidgets('Dark chosen in Menu survives an app restart', (tester) async {
      _phone(tester);
      final store = _MemoryStore();
      Future<void> boot() async {
        final router = buildRouter(initialLocation: '/menu');
        addTearDown(router.dispose);
        await tester.pumpWidget(
          ProviderScope(
            overrides: [settingsStoreProvider.overrideWithValue(store)],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pumpAndSettle();
      }

      await boot();
      expect(
        tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode,
        ThemeMode.light,
      );
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('theme:dark')),
        300,
        scrollable: find.byType(Scrollable).first,
      );
      // Clear of the floating nav bar.
      await tester.ensureVisible(find.byKey(const ValueKey('theme:dark')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('theme:dark')));
      await tester.pumpAndSettle();
      expect(store.current.themeMode, ThemeMode.dark);

      await tester.pumpWidget(const SizedBox());
      await boot();
      expect(
        tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode,
        ThemeMode.dark,
      );
      await tester.pumpWidget(const SizedBox());
    });
  });

  testWidgets(
    'narrow Home says real sending is on exactly once, without overflow',
    (tester) async {
      _phone(tester);
      tester.view.physicalSize = const Size(320, 900);
      await tester.pumpWidget(
        _app(
          MediaQuery(
            data: const MediaQueryData(
              size: Size(320, 900),
              textScaler: TextScaler.linear(1.3),
            ),
            child: const HomeScreen(),
          ),
          client: _client([]),
          status: {
            ..._status,
            'dry_run_default': false,
            'scheduler': {
              'thread_running': true,
              'autopilot': {
                'every_hours': 2,
                'next_at': '2026-12-24T18:57:00+05:30',
              },
            },
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('home-send-mode')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      // The scheduled run uses the usual mode, so the warning is not repeated.
      expect(find.text('Real sending is on'), findsOneWidget);
      expect(
        find.text('Applications and emails go out for real.'),
        findsOneWidget,
      );
      expect(find.text('Full run, every 2 hours.'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Home shows the NextRole layout from real state', (tester) async {
    _phone(tester);
    final calls = <String>[];
    await tester.pumpWidget(_app(const HomeScreen(), client: _client(calls)));
    await tester.pumpAndSettle();

    expect(find.text('Hi Asha'), findsOneWidget);
    expect(find.text('Autopilot'), findsOneWidget);
    expect(find.text('Schedule unavailable'), findsOneWidget);
    expect(find.text('Practice mode is on'), findsOneWidget);
    expect(find.text('Start a run'), findsOneWidget);
    // Test alerts have one home: Settings -> Phone alerts.
    expect(find.text('Test Alert'), findsNothing);
    // Daily caps come from hub_status today/caps.
    expect(find.text('Applied today'), findsOneWidget);
    expect(find.text('of 40'), findsOneWidget);
    expect(find.text('Emails sent'), findsOneWidget);
    expect(find.text('of 12'), findsOneWidget);
    // One-time setup and memory vault use the server's data.
    // No job needs review, but one form question is still open, so Home asks
    // for it instead of saying "All caught up".
    expect(find.text('Find jobs'), findsOneWidget);
    expect(find.text('1 question to answer'), findsOneWidget);
    expect(find.text('All caught up'), findsNothing);
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('home-setup:answers')),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Finish setting up'), findsOneWidget);
    expect(find.text('2 of 3 done'), findsOneWidget);
    expect(find.text('Asha_CV.pdf'), findsOneWidget);
    expect(find.text('Link Indeed'), findsOneWidget);
    expect(
      find.textContaining('LinkedIn and Naukri linked already.'),
      findsOneWidget,
    );
    expect(find.text('2 saved and reused on forms.'), findsOneWidget);
    // Legacy quick links moved to Menu.
    expect(find.text('Quick actions'), findsNothing);
    expect(tester.takeException(), isNull);

    // The test alert has one home (Settings -> Phone alerts), not Home.
    expect(find.byKey(const ValueKey('home-test-alert')), findsNothing);

    await tester.ensureVisible(
      find.byKey(const ValueKey('home-autopilot-toggle')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('home-autopilot-toggle')));
    await tester.pumpAndSettle();
    expect(calls, contains('POST /api/v1/tools/autopilot_stop'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'Home shows paused state, missing caps and first setup honestly',
    (tester) async {
      _phone(tester);
      final calls = <String>[];
      await tester.pumpWidget(
        _app(
          const HomeScreen(),
          mode: ThemeMode.dark,
          client: ApiClient(
            baseUrl: 'https://jobs.example.com',
            token: 'x' * 40,
            httpClient: MockClient((req) async {
              calls.add(req.url.path);
              return http.Response(jsonEncode({'questions': []}), 200);
            }),
          ),
          status: {
            'candidate': '',
            'resume': {'exists': false},
            'autopilot': {'stopped': true, 'cooldowns': {}},
            'today': {'applications': 0, 'emails_sent': 0, 'caps': {}},
            'login_sessions_saved': {},
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('Off. Scheduled searches and sending are paused.'),
        findsOneWidget,
      );
      expect(
        tester
            .widget<NrSwitch>(
              find.byKey(const ValueKey('home-autopilot-toggle')),
            )
            .value,
        isFalse,
      );
      expect(find.text('Upload your resume'), findsOneWidget);
      expect(find.text('0 of 3 done'), findsOneWidget);
      expect(find.text('no daily limit'), findsNWidgets(2));
      // Not "caught up" while there is no resume to work with.
      expect(find.text('All caught up'), findsNothing);
      expect(find.byKey(const ValueKey('home-pending')), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('Menu shows vault, resume, guardrails and grouped tools', (
    tester,
  ) async {
    _phone(tester);
    final calls = <String>[];
    await tester.pumpWidget(
      _app(const FeatureMenuScreen(), client: _client(calls)),
    );
    await tester.pumpAndSettle();
    expect(find.text('More'), findsOneWidget);
    expect(find.text('Saved form answers'), findsOneWidget);
    expect(find.text('AI Memory Vault'), findsNothing);
    expect(find.text('2 saved, reused on later forms'), findsOneWidget);
    expect(find.textContaining('Asha_CV.pdf'), findsOneWidget);
    expect(find.byKey(const ValueKey('menu-sync-naukri')), findsOneWidget);
    final listScroll = find.descendant(
      of: find.byType(ListView),
      matching: find.byWidgetPredicate(
        (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
      ),
    );
    Future<void> show(Finder finder) =>
        tester.scrollUntilVisible(finder, 100, scrollable: listScroll.first);
    await show(find.text('Blocked companies'));
    expect(find.byKey(const ValueKey('menu-guardrails')), findsOneWidget);
    expect(
      find.textContaining('9:00 AM to 6:00 PM, every day'),
      findsOneWidget,
    );
    expect(find.text('1 employer the agent never applies to.'), findsOneWidget);
    // Every feature has a row, without opening anything.
    await show(find.byKey(const ValueKey('feature:Full Autopilot')));
    await show(find.byKey(const ValueKey('feature:Recruiter Inbox')));
    // Find/Send HR emails live in Search -> HR Emails only.
    expect(find.byKey(const ValueKey('feature:Find HR Emails')), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });

  test('every feature keeps a unique title and a route', () {
    final titles = [
      for (final g in featureGroups.values)
        for (final f in g) f.title,
    ];
    expect(titles.toSet().length, titles.length);
    // Zero duplication: no two tiles open the same screen, and no tile
    // repeats a bottom tab.
    final targets = [
      for (final g in featureGroups.values)
        for (final f in g) f.route,
    ];
    expect(targets.toSet().length, targets.length);
    for (final tab in const ['/', '/search', '/jobs', '/runs', '/menu']) {
      expect(targets, isNot(contains(tab)));
    }
    for (final gone in const [
      '/schedule',
      '/contacts',
      '/whatsapp',
      '/review',
    ]) {
      expect(targets, isNot(contains(gone)));
    }
    for (final g in featureGroups.values) {
      for (final f in g) {
        expect(f.route, startsWith('/'));
      }
    }
  });

  testWidgets(
    'unreachable server shows the host tried and opens the server field',
    (tester) async {
      _phone(tester);
      final requested = <Uri>[];
      final store = _MemoryStore(
        ServerSettings(
          baseUrl: 'https://170-23-67-113.sslip.io',
          token: 'y' * 40,
        ),
      );
      final router = buildRouter(initialLocation: '/');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(store),
            httpClientProvider.overrideWithValue(
              MockClient((req) async {
                requested.add(req.url);
                throw http.ClientException('Connection timed out', req.url);
              }),
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Server not reachable'), findsOneWidget);
      expect(find.text('Tried: 170-23-67-113.sslip.io'), findsOneWidget);
      // Never contacts any other host on its own.
      expect(
        requested.every((u) => u.host == '170-23-67-113.sslip.io'),
        isTrue,
      );
      await tester.tap(find.byKey(const ValueKey('change-server-address')));
      await tester.pumpAndSettle();
      final field = find.byKey(const ValueKey('server-url-field'));
      expect(field, findsOneWidget);
      final editable = tester.widget<EditableText>(
        find.descendant(of: field, matching: find.byType(EditableText)),
      );
      expect(editable.focusNode.hasFocus, isTrue);
      expect(editable.controller.text, 'https://170-23-67-113.sslip.io');
      // Nothing was saved or switched automatically.
      expect(store.current.baseUrl, 'https://170-23-67-113.sslip.io');
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('ErrorPanel without a router still offers retry only', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          savedBaseUrlProvider.overrideWithValue('https://h.example'),
        ],
        child: MaterialApp(
          home: Scaffold(
            body: ErrorPanel(
              error: ApiException('Cannot reach server: timed out'),
              onRetry: () {},
            ),
          ),
        ),
      ),
    );
    expect(find.text('Tried: h.example'), findsOneWidget);
    expect(find.byKey(const ValueKey('change-server-address')), findsNothing);
    expect(find.text('Try again'), findsOneWidget);
  });

  testWidgets('floating nav names all five tabs and labels the selected one', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    var selected = -1;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: Scaffold(
          bottomNavigationBar: NextRoleNavBar(
            selectedIndex: 0,
            onSelected: (i) => selected = i,
          ),
        ),
      ),
    );
    for (final label in ['Home', 'Search', 'Jobs', 'Activity', 'More']) {
      expect(find.bySemanticsLabel(label), findsOneWidget);
      expect(find.text(label), label == 'Home' ? findsOneWidget : findsNothing);
    }
    for (final id in ['Home', 'Search', 'Jobs', 'Runs', 'Menu']) {
      final size = tester.getSize(find.byKey(ValueKey('nav:$id')));
      expect(size.width, greaterThanOrEqualTo(48));
      expect(size.height, greaterThanOrEqualTo(48));
    }
    await tester.tap(find.byKey(const ValueKey('nav:Runs')));
    expect(selected, 3);
    final label = tester.widget<Text>(find.text('Home'));
    expect(label.style?.fontSize, greaterThanOrEqualTo(12));
    expect(label.style?.color, Colors.white);
    handle.dispose();
  });

  testWidgets('router keeps settings reachable via /settings?focus=server', (
    tester,
  ) async {
    final router = buildRouter(initialLocation: '/settings?focus=server');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('server-url-field')), findsOneWidget);
    expect(GoRouter.of(tester.element(find.byType(Scaffold).last)), router);
    await tester.pumpWidget(const SizedBox());
  });

  group('review fixes', () {
    test(
      'a quick second theme toggle is not undone by the first save',
      () async {
        final store = _SlowStore();
        final c = ProviderContainer(
          overrides: [settingsStoreProvider.overrideWithValue(store)],
        );
        addTearDown(c.dispose);
        c.listen(themeModeProvider, (_, _) {});
        await c.read(settingsProvider.future);
        c.read(themeModeProvider.notifier).setMode(ThemeMode.dark);
        await Future<void>.delayed(Duration.zero);
        c.read(themeModeProvider.notifier).setMode(ThemeMode.light);
        await Future<void>.delayed(Duration.zero);
        store.release();
        await Future<void>.delayed(Duration.zero);
        await Future<void>.delayed(Duration.zero);
        expect(c.read(themeModeProvider), ThemeMode.light);
        expect(store.current.themeMode, ThemeMode.light);
      },
    );

    testWidgets('Guardrails send window keeps every weekday', (tester) async {
      _phone(tester);
      await tester.pumpWidget(
        _app(
          const FeatureMenuScreen(),
          client: _client([]),
          status: {
            ..._status,
            'send_window': '09:00-18:00, mon,tue,wed,thu,fri (autopilot.send_window / send_days in the profile)',
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.text('Sending hours'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(
        find.textContaining('9:00 AM to 6:00 PM, Mon to Fri'),
        findsOneWidget,
      );
    });

    testWidgets('bottom nav tabs expose a semantic tap action', (tester) async {
      var selected = -1;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme,
          home: Scaffold(
            bottomNavigationBar: NextRoleNavBar(
              selectedIndex: 0,
              onSelected: (i) => selected = i,
            ),
          ),
        ),
      );
      final jobs = tester.widget<Semantics>(
        find.byKey(const ValueKey('nav:Jobs')),
      );
      expect(jobs.properties.onTap, isNotNull);
      jobs.properties.onTap!();
      expect(selected, 2);
    });

    testWidgets('Home is not "caught up" when review items fail to load', (
      tester,
    ) async {
      _phone(tester);
      await tester.pumpWidget(
        _app(
          const HomeScreen(),
          client: _client([], failQuestions: true),
          noRetry: true,
          failReview: true,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('home-caught-up')), findsNothing);
      expect(
        find.text('Pending review items could not be loaded.'),
        findsOneWidget,
      );
    });
  });
}

/// Holds every save until [release], like a slow keystore write.
class _SlowStore implements SettingsStore {
  ServerSettings current = const ServerSettings();
  final _pending = <Completer<void>>[];

  @override
  Future<ServerSettings> load() async => current;

  @override
  Future<void> save(ServerSettings s) async {
    final done = Completer<void>();
    _pending.add(done);
    await done.future;
    current = s;
  }

  void release() {
    for (final c in _pending) {
      c.complete();
    }
    _pending.clear();
  }
}
