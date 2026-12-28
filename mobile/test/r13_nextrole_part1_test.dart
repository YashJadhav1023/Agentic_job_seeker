import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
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

  testWidgets('each live mode label stays on one line on narrow Home', (tester) async {
    _phone(tester);
    tester.view.physicalSize = const Size(320, 900);
    await tester.pumpWidget(_app(
      MediaQuery(
        data: const MediaQueryData(size: Size(320, 900), textScaler: TextScaler.linear(1.3)),
        child: const HomeScreen(),
      ),
      client: _client([]),
      status: {
        ..._status,
        'dry_run_default': false,
        'scheduler': {
          'thread_running': true,
          'autopilot': {'every_hours': 2, 'next_at': '2026-12-24T18:57:00+05:30'},
        },
      },
    ));
    await tester.pumpAndSettle();
    final label = find.textContaining('Saved sign-ins');
    final paragraph = tester.renderObject<RenderParagraph>(
      find.descendant(of: label, matching: find.byType(RichText)),
    );
    final rendered = tester.widget<Text>(label);
    const mode = 'Live\u00a0sends\u00a0on';
    final matches = mode.allMatches(rendered.data!).toList();
    expect(matches, hasLength(1));
    expect(rendered.semanticsLabel, contains('Live sends on'));
    for (final match in matches) {
      final boxes = paragraph.getBoxesForSelection(
        TextSelection(baseOffset: match.start, extentOffset: match.end),
      );
      expect(boxes.map((box) => box.top).toSet(), hasLength(1));
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('Home shows the NextRole layout from real state', (tester) async {
    _phone(tester);
    final calls = <String>[];
    await tester.pumpWidget(_app(const HomeScreen(), client: _client(calls)));
    await tester.pumpAndSettle();

    expect(find.text('NextRole'), findsOneWidget);
    expect(find.textContaining('Hi Asha'), findsOneWidget);
    expect(find.text('Autopilot · Status unavailable'), findsOneWidget);
    expect(
      find.textContaining('Saved sign-ins · LinkedIn & Naukri · Default · Preview'),
      findsOneWidget,
    );
    expect(find.text('Run Cycle'), findsOneWidget);
    // Test alerts have one home: Settings -> Phone alerts.
    expect(find.text('Test Alert'), findsNothing);
    // Daily caps come from hub_status today/caps.
    expect(find.text('Applied today'), findsOneWidget);
    expect(find.text('18%'), findsOneWidget); // 7 / 40
    expect(find.text('HR emails'), findsOneWidget);
    expect(find.text('25%'), findsOneWidget); // 3 / 12
    // One-time setup and memory vault use the server's data.
    expect(find.text('One-time setup'), findsOneWidget);
    expect(find.text('2 / 3 Ready'), findsOneWidget);
    expect(find.text('1. Resume uploaded (Asha_CV.pdf)'), findsOneWidget);
    expect(
      find.text('2. LinkedIn & Naukri linked · add Indeed'),
      findsOneWidget,
    );
    expect(find.text('3. Saved form answers (2 saved)'), findsOneWidget);
    // Pending card shows review count; hero stays Search Jobs.
    expect(find.text('Search Jobs'), findsOneWidget);
    expect(find.text('All caught up'), findsOneWidget);
    // Legacy quick links moved to Menu.
    expect(find.text('Quick actions'), findsNothing);
    expect(tester.takeException(), isNull);

    // The test alert has one home (Settings -> Phone alerts), not Home.
    expect(find.byKey(const ValueKey('home-test-alert')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('home-autopilot-toggle')));
    await tester.pumpAndSettle();
    expect(calls, contains('POST /api/v1/tools/autopilot_stop'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Home shows paused state, missing caps and all-clear honestly', (
    tester,
  ) async {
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
    expect(find.text('Autopilot · Paused'), findsOneWidget);
    expect(find.textContaining('STOP is on'), findsOneWidget);
    expect(find.text('1. Upload your resume'), findsOneWidget);
    expect(find.text('0 / 3 Ready'), findsOneWidget);
    expect(find.textContaining('no daily cap'), findsNWidgets(2));
    expect(find.text('All caught up'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Menu shows vault, resume, guardrails and grouped tools', (
    tester,
  ) async {
    _phone(tester);
    final calls = <String>[];
    await tester.pumpWidget(
      _app(const FeatureMenuScreen(), client: _client(calls)),
    );
    await tester.pumpAndSettle();
    expect(find.text('Menu & Memory'), findsOneWidget);
    expect(find.text('Saved form answers'), findsOneWidget);
    expect(find.text('AI Memory Vault'), findsNothing);
    expect(find.text('2 saved'), findsOneWidget);
    expect(find.text('Notice period?'), findsOneWidget);
    expect(find.text('30 days'), findsOneWidget);
    expect(find.text('Seen 4×'), findsOneWidget);
    expect(find.text('Asha_CV.pdf'), findsOneWidget);
    expect(find.text('Sync Naukri'), findsOneWidget);
    expect(find.text('Safety Guardrails'), findsOneWidget);
    expect(find.text('09:00-18:00'), findsOneWidget);
    expect(find.text('1 blocked'), findsOneWidget);
    final listScroll = find.descendant(
      of: find.byType(ListView),
      matching: find.byWidgetPredicate(
        (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
      ),
    );
    await tester.scrollUntilVisible(
      find.text('Features'),
      100,
      scrollable: listScroll,
    );
    await tester.pumpAndSettle();
    expect(find.text('Features'), findsOneWidget);
    expect(find.text('$featureCount Features'), findsOneWidget);
    // First group open, others collapsed until tapped.
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('feature:Full Autopilot')),
      100,
      scrollable: listScroll,
    );
    expect(
      find.byKey(const ValueKey('feature:Full Autopilot')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('feature:Recruiter Inbox')), findsNothing);
    final hrGroup = find.text('HR contacts & email');
    await tester.scrollUntilVisible(
      hrGroup,
      100,
      scrollable: listScroll,
    );
    await tester.tap(hrGroup);
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('feature:Recruiter Inbox')),
      findsOneWidget,
    );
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
    for (final gone in const ['/schedule', '/contacts', '/whatsapp', '/review']) {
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

  testWidgets('bottom nav matches the HTML: 5 tabs, 44x28 pill, 80px', (
    tester,
  ) async {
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
    expect(tester.getSize(find.byType(NextRoleNavBar)).height, 80);
    for (final label in ['Home', 'Search', 'Jobs', 'Runs', 'Menu']) {
      expect(find.text(label), findsOneWidget);
    }
    final pill = find.byWidgetPredicate(
      (w) =>
          w is AnimatedContainer &&
          w.constraints?.maxWidth == 44 &&
          w.constraints?.maxHeight == 28,
    );
    expect(pill, findsNWidgets(5));
    await tester.tap(find.text('Runs'));
    expect(selected, 3);
    final label = tester.widget<Text>(find.text('Home'));
    expect(label.style?.fontSize, 10.5);
    expect(label.style?.fontWeight, FontWeight.w700);
    expect(label.style?.color, AppTheme.nextRoleBlue);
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
      expect(find.text('09:00-18:00 · mon-fri'), findsOneWidget);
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
      expect(find.text('Pending review items could not be loaded.'), findsOneWidget);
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
