import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/notifications/fcm_service.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'search_activity_helpers.dart';
import 'field_finder.dart';

class _MemoryStore implements SettingsStore {
  _MemoryStore([this.current = const ServerSettings()]);
  ServerSettings current;

  @override
  Future<ServerSettings> load() async => current;

  @override
  Future<void> save(ServerSettings s) async {
    current = s;
  }
}

const _connectedStatus = <String, dynamic>{
  'candidate': 'Asha Rao',
  'resume': {'exists': true, 'original_filename': 'Asha_CV.pdf'},
  'missing_profile_fields': [],
  'dry_run_default': true,
  'real_actions_allowed': true,
  'send_window': '09:00-18:00, every day',
  'today': {
    'applications': 2,
    'emails_sent': 1,
    'caps': {'applications': 20, 'emails': 10},
  },
  'autopilot': {'stopped': false, 'cooldowns': {}},
  'login_sessions_saved': {'linkedin': true, 'naukri': false, 'indeed': false},
  'credentials': {'gmail_app_password': false, 'gmail_user': ''},
  'llm': {'provider': 'none', 'ready': false},
  'runs': {'running': [], 'queued': [], 'max_parallel': 4},
};

ApiClient _mockClient({
  String baseUrl = 'https://jobs.example.com',
  String? token,
  Future<http.Response> Function(http.Request req)? handler,
}) => ApiClient(
  baseUrl: baseUrl,
  token: token ?? 't' * 40,
  httpClient: MockClient(
    handler ?? (req) async => http.Response(jsonEncode({}), 200),
  ),
);

void _size(WidgetTester tester, Size size) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  group('A: connection and navigation', () {
    for (final exists in <bool?>[null, false, true]) {
      testWidgets(
        'ATS distinguishes unknown resume status from exists=$exists',
        (tester) async {
          _size(tester, const Size(390, 844));
          await tester.pumpWidget(
            ProviderScope(
              overrides: [
                settingsStoreProvider.overrideWithValue(_MemoryStore()),
                clientProvider.overrideWithValue(_mockClient()),
                statusProvider.overrideWith(
                  (ref) async => {
                    if (exists != null)
                      'resume': {
                        'exists': exists,
                        'original_filename': 'Sample.pdf',
                      },
                  },
                ),
              ],
              child: const MaterialApp(home: SettingsScreen(resumeOnly: true)),
            ),
          );
          await tester.pumpAndSettle();
          expect(
            find.textContaining('Could not verify your saved resume'),
            exists == null ? findsOneWidget : findsNothing,
          );
          expect(
            find.textContaining('No resume on the server yet'),
            exists == false ? findsOneWidget : findsNothing,
          );
          expect(
            find.textContaining('Sample.pdf'),
            exists == true ? findsOneWidget : findsNothing,
          );
        },
      );
    }

    for (final route in ['/settings/profile', '/settings/resume']) {
      testWidgets('unconfigured $route offers setup and Back returns here', (
        tester,
      ) async {
        _size(tester, const Size(390, 844));
        final router = buildRouter(initialLocation: route);
        addTearDown(router.dispose);
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(_MemoryStore()),
            ],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pumpAndSettle();
        final connect = find.byKey(const ValueKey('not-connected-connect'));
        expect(connect, findsOneWidget);
        expect(find.text('Try again'), findsNothing);
        expect(find.textContaining('No resume on the server'), findsNothing);
        await tester.tap(connect);
        await tester.pumpAndSettle();
        expect(find.widgetWithText(NrHeader, 'Settings'), findsOneWidget);
        expect(
          router.routerDelegate.currentConfiguration.last.matchedLocation,
          '/settings',
        );
        await tester.binding.handlePopRoute();
        await tester.pumpAndSettle();
        expect(router.routerDelegate.currentConfiguration.uri.path, route);
        expect(connect, findsOneWidget);
      });
    }

    testWidgets(
      'Home Connect pushes Settings without switching nav to Menu and Back returns Home',
      (tester) async {
        _size(tester, const Size(390, 844));
        final router = buildRouter(initialLocation: '/');
        addTearDown(router.dispose);

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(_MemoryStore()),
            ],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pumpAndSettle();

        expect(
          find.byKey(const ValueKey('not-connected-card')),
          findsOneWidget,
        );
        await tester.tap(find.byKey(const ValueKey('not-connected-connect')));
        await tester.pumpAndSettle();

        expect(find.byType(SettingsScreen), findsOneWidget);
        expect(
          router.routerDelegate.currentConfiguration.last.matchedLocation,
          '/settings',
        );

        await tester.binding.handlePopRoute();
        await tester.pumpAndSettle();

        expect(router.routerDelegate.currentConfiguration.uri.path, '/');
        expect(
          tester
              .widget<Semantics>(find.byKey(const ValueKey('nav:Home')))
              .properties
              .selected,
          isTrue,
        );
        expect(
          tester
              .widget<Semantics>(find.byKey(const ValueKey('nav:Menu')))
              .properties
              .selected,
          isFalse,
        );
        await tester.pumpWidget(const SizedBox());
      },
    );

    testWidgets(
      'all 5 tabs show NotConnectedCard with no spinner, dead retry, New alarm, or search form when disconnected',
      (tester) async {
        _size(tester, const Size(390, 844));
        final router = buildRouter(initialLocation: '/');
        addTearDown(router.dispose);

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(_MemoryStore()),
            ],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pumpAndSettle();

        for (final (route, navKey) in const [
          ('/', 'nav:Home'),
          ('/search', 'nav:Search'),
          ('/jobs', 'nav:Jobs'),
          ('/runs', 'nav:Runs'),
          ('/menu', 'nav:Menu'),
        ]) {
          router.go(route);
          await tester.pumpAndSettle();
          expect(
            find.byKey(const ValueKey('not-connected-card')),
            findsOneWidget,
            reason: route,
          );
          expect(
            find.byType(CircularProgressIndicator),
            findsNothing,
            reason: route,
          );
          expect(find.text('Try again'), findsNothing, reason: route);
          expect(
            find.byKey(const ValueKey('search-form')),
            findsNothing,
            reason: route,
          );
          expect(
            tester
                .widget<Semantics>(find.byKey(ValueKey(navKey)))
                .properties
                .selected,
            isTrue,
            reason: route,
          );
        }

        // Also check Runs -> Schedule when disconnected.
        router.go('/runs');
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('runs-mode:schedule')));
        await tester.pumpAndSettle();
        expect(
          find.byKey(const ValueKey('not-connected-card')),
          findsOneWidget,
        );
        expect(find.byType(CircularProgressIndicator), findsNothing);
        expect(find.text('Try again'), findsNothing);
        expect(find.text('New alarm'), findsNothing);

        // Push Settings from Runs and verify Back returns to Runs.
        await tester.tap(find.byKey(const ValueKey('not-connected-connect')));
        await tester.pumpAndSettle();
        expect(find.byType(SettingsScreen), findsOneWidget);
        await tester.binding.handlePopRoute();
        await tester.pumpAndSettle();
        expect(router.routerDelegate.currentConfiguration.uri.path, '/runs');
        expect(
          tester
              .widget<Semantics>(find.byKey(const ValueKey('nav:Runs')))
              .properties
              .selected,
          isTrue,
        );
        await tester.pumpWidget(const SizedBox());
      },
    );
  });

  group('B & I: Settings polish and Naukri Phone apply', () {
    testWidgets(
      'API Token helper text wraps cleanly, Naukri shows Phone apply with accurate status, and host failure shows safe hint',
      (tester) async {
        _size(tester, const Size(360, 900));
        final store = _MemoryStore(
          ServerSettings(baseUrl: 'https://old.example.com', token: 'x' * 40),
        );
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(store),
              clientProvider.overrideWithValue(
                _mockClient(
                  baseUrl: 'https://old.example.com',
                  token: 'x' * 40,
                ),
              ),
              statusProvider.overrideWith(
                (ref) async =>
                    throw ApiException('Cannot reach server: timed out'),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const SettingsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('settings-server')));
        await tester.pumpAndSettle();

        final tokenField = tester.widget<TextField>(
          fieldLabelled('Access code'),
        );
        expect(tokenField.decoration?.helperMaxLines, greaterThanOrEqualTo(2));
        expect(tokenField.decoration?.helperText, isNotNull);
        expect(
          tokenField.decoration!.helperText!.length,
          lessThanOrEqualTo(55),
        );
        expect(
          find.byKey(const ValueKey('settings-host-hint')),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('settings-host-hint')),
            matching: find.textContaining('old.example.com'),
          ),
          findsOneWidget,
        );
        expect(
          find.textContaining('only sent to a host you confirm'),
          findsOneWidget,
        );

        // Naukri Phone apply badge + accurate sign-in status.
        await tester.pumpWidget(
          ProviderScope(
            key: UniqueKey(),
            overrides: [
              settingsStoreProvider.overrideWithValue(store),
              clientProvider.overrideWithValue(
                _mockClient(
                  baseUrl: 'https://old.example.com',
                  token: 'x' * 40,
                ),
              ),
              statusProvider.overrideWith((ref) async => _connectedStatus),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const SettingsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        final naukriNote = find.descendant(
          of: find.byKey(const ValueKey('settings-naukri')),
          matching: find.text('You finish applying on your phone'),
        );
        await tester.scrollUntilVisible(
          naukriNote,
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(naukriNote, findsOneWidget);
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('settings-linkedin')),
            // A saved sign-in is not proof that it still works.
            matching: find.text('Saved, not checked yet'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('settings-naukri')),
            matching: find.text('Not signed in'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: find.byKey(const ValueKey('settings-indeed')),
            matching: find.text('Not signed in'),
          ),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'changing server host with saved token asks confirmation and never auto-forwards on cancel',
      (tester) async {
        _size(tester, const Size(390, 900));
        final requested = <Uri>[];
        final store = _MemoryStore(
          ServerSettings(baseUrl: 'https://old.example.com', token: 's' * 40),
        );
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(store),
              httpClientProvider.overrideWithValue(
                MockClient((req) async {
                  requested.add(req.url);
                  return http.Response('{}', 200);
                }),
              ),
              statusProvider.overrideWith((ref) async => _connectedStatus),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const SettingsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('settings-server')));
        await tester.pumpAndSettle();
        await tester.enterText(
          find.byKey(const ValueKey('server-url-field')),
          'https://new.example.com',
        );
        await tester.tap(find.text('Test and connect'));
        await tester.pumpAndSettle();

        expect(find.text('Server address changed'), findsOneWidget);
        expect(requested.where((u) => u.host == 'new.example.com'), isEmpty);
        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();
        expect(requested.where((u) => u.host == 'new.example.com'), isEmpty);
        expect(store.current.baseUrl, 'https://old.example.com');
      },
    );

    testWidgets('disconnected account rows are disabled', (tester) async {
      _size(tester, const Size(390, 900));
      await tester.pumpWidget(
        ProviderScope(
          overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const SettingsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.text('Job sites'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('Job sites'), findsOneWidget);
      for (final id in const [
        'linkedin',
        'naukri',
        'indeed',
        'glassdoor',
        'gmail',
        'whatsapp',
        'telegram',
      ]) {
        final row = find.byKey(ValueKey('settings-$id'));
        await tester.scrollUntilVisible(
          row,
          150,
          scrollable: find.byType(Scrollable).first,
        );
        expect(row, findsOneWidget);
        expect(
          tester
              .widget<InkWell>(
                find.descendant(of: row, matching: find.byType(InkWell)),
              )
              .onTap,
          isNull,
        );
        // Nothing is claimed about an account the app cannot check.
        expect(
          find.descendant(of: row, matching: find.text('Linked')),
          findsNothing,
        );
        for (final claim in ['Signed in', 'Saved, not checked yet']) {
          expect(
            find.descendant(of: row, matching: find.text(claim)),
            findsNothing,
          );
        }
      }
      await tester.scrollUntilVisible(
        find.text('AI and search keys'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('AI and search keys'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('account rows fit 320px light and dark', (tester) async {
      _size(tester, const Size(320, 900));
      final store = _MemoryStore(
        ServerSettings(baseUrl: 'https://old.example.com', token: 't' * 40),
      );
      for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
        await tester.pumpWidget(
          ProviderScope(
            key: UniqueKey(),
            overrides: [
              settingsStoreProvider.overrideWithValue(store),
              clientProvider.overrideWithValue(_mockClient()),
              statusProvider.overrideWith((ref) async => _connectedStatus),
            ],
            child: MaterialApp(theme: theme, home: const SettingsScreen()),
          ),
        );
        await tester.pumpAndSettle();
        // One after the other: rows far below the screen are not built.
        for (final words in const [
          'Job sites',
          'LinkedIn',
          'Naukri',
          'You finish applying on your phone',
          'Indeed',
          'Glassdoor',
          'Gmail',
          'WhatsApp',
          'Telegram',
        ]) {
          await tester.scrollUntilVisible(
            find.text(words),
            150,
            scrollable: find.byType(Scrollable).first,
          );
          expect(find.text(words), findsOneWidget);
        }
        expect(tester.takeException(), isNull);
      }
    });
  });

  group('C: Home hero actions and Naukri note', () {
    testWidgets(
      'Home header keeps Start a run and Find jobs with or without questions, without Test Alert',
      (tester) async {
        _size(tester, const Size(390, 844));
        Widget home(int qCount, {bool signedIn = true}) => ProviderScope(
          key: UniqueKey(),
          overrides: [
            clientProvider.overrideWithValue(_mockClient()),
            statusProvider.overrideWith(
              (ref) async => {
                ..._connectedStatus,
                if (!signedIn)
                  'login_sessions_saved': {
                    'linkedin': false,
                    'naukri': false,
                    'indeed': false,
                  },
              },
            ),
            runsProvider.overrideWith((ref) async => const []),
            attentionProvider.overrideWith((ref) async => const []),
            queueProvider.overrideWith(
              (ref) async => {'running': [], 'queued': []},
            ),
            reviewProvider.overrideWith(
              (ref) async => {'counts': {}, 'items': []},
            ),
            memoryVaultProvider.overrideWith((ref) async => const []),
            jobsProvider.overrideWith(
              (ref, f) async => {'jobs': [], 'total': 0},
            ),
            pendingQuestionsProvider.overrideWith(
              (ref) async => [
                for (var i = 0; i < qCount; i++) {'id': i, 'question': 'Q$i'},
              ],
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const HomeScreen(),
          ),
        );

        await tester.pumpWidget(home(2));
        await tester.pumpAndSettle();
        expect(find.text('Test Alert'), findsNothing);
        expect(find.text('Start applying'), findsOneWidget);
        expect(find.text('Find jobs'), findsOneWidget);
        expect(find.text('2 questions for you'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // The step to sign in to a job site says where Naukri and Indeed end.
        await tester.pumpWidget(home(2, signedIn: false));
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.textContaining(
            'With Naukri and Indeed you finish applying on your phone.',
          ),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(tester.takeException(), isNull);

        await tester.pumpWidget(home(0));
        await tester.pumpAndSettle();
        expect(find.text('Only find jobs'), findsOneWidget);
        expect(find.text('Nothing needs you'), findsOneWidget);
        expect(find.text('Test Alert'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets('PhoneAlertsScreen keeps the single Send test alert button', (
      tester,
    ) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              _mockClient(
                handler: (req) async => http.Response(
                  jsonEncode({
                    'ntfy': {'configured': false},
                    'telegram': {'configured': false},
                  }),
                  200,
                ),
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: PhoneAlertsScreen(openUrl: (_) async => true),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Send test alert'), findsOneWidget);
    });
  });

  group('D: Search 3 discovery tabs and WhatsApp gating', () {
    testWidgets(
      'all 3 discovery tabs work and fit 320x640 at text scale 1.5 without overflow; Google Jobs & Glassdoor remain',
      (tester) async {
        _size(tester, const Size(320, 640));
        for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
          await tester.pumpWidget(
            ProviderScope(
              overrides: [
                clientProvider.overrideWithValue(_mockClient()),
                contactsProvider.overrideWith((ref) async => const []),
                whatsappProvider.overrideWith(
                  (ref) async => {'configured': false, 'linked': false},
                ),
              ],
              child: MaterialApp(
                theme: theme,
                builder: (context, child) => MediaQuery(
                  data: MediaQuery.of(context)
                      .copyWith(textScaler: const TextScaler.linear(1.5)),
                  child: child!,
                ),
                home: const GlobalSearchScreen(),
              ),
            ),
          );
          await tester.pumpAndSettle();

          expect(find.text('Boards'), findsOneWidget);
          expect(find.text('Hiring posts'), findsOneWidget);
          expect(find.text('HR emails'), findsOneWidget);
          await openBoardSheet(tester);
          expect(find.text('Company sites'), findsOneWidget);
          expect(find.text('Google Jobs'), findsOneWidget);
          expect(find.text('Glassdoor'), findsOneWidget);
          expect(tester.takeException(), isNull);
          await closeSheet(tester);
          expect(
            find.byKey(const ValueKey('search-mode:career')),
            findsNothing,
          );
          expect(tester.takeException(), isNull);

          await tester.drag(
            find.byKey(const ValueKey('search-form')),
            const Offset(0, 2000),
          );
          await tester.pumpAndSettle();
          await tester.ensureVisible(
            find.byKey(const ValueKey('search-mode:posts')),
          );
          await tester.tap(find.byKey(const ValueKey('search-mode:posts')));
          await tester.pumpAndSettle();
          expect(
            find.byKey(const ValueKey('search-posts-card')),
            findsOneWidget,
          );
          expect(tester.takeException(), isNull);

          await tester.ensureVisible(
            find.byKey(const ValueKey('search-mode:hr')),
          );
          await tester.tap(find.byKey(const ValueKey('search-mode:hr')));
          await tester.pumpAndSettle();
          await tester.scrollUntilVisible(
            find.byKey(const ValueKey('search-hr:whatsapp')),
            100,
            scrollable: find.byType(Scrollable).first,
          );
          expect(find.text('Not set up'), findsOneWidget);
          final waTap = tester.widget<NrListRow>(
            find.byKey(const ValueKey('search-hr:whatsapp')),
          );
          expect(waTap.onTap, isNull);
          expect(tester.takeException(), isNull);
          await tester.pumpWidget(const SizedBox());
        }
      },
    );

    testWidgets(
      'WhatsApp card reflects unlinked and ready Evolution Go states',
      (tester) async {
        Widget screen(Map<String, dynamic> wa) => ProviderScope(
          key: UniqueKey(),
          overrides: [
            clientProvider.overrideWithValue(_mockClient()),
            contactsProvider.overrideWith((ref) async => const []),
            whatsappProvider.overrideWith((ref) async => wa),
          ],
          child: MaterialApp(
            theme: AppTheme.lightTheme,
            home: const GlobalSearchScreen(),
          ),
        );

        await tester.pumpWidget(screen({'configured': true, 'linked': false}));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('search-mode:hr')));
        await tester.pumpAndSettle();
        expect(find.text('Not linked'), findsOneWidget);
        expect(
          tester
              .widget<NrListRow>(find.byKey(const ValueKey('search-hr:whatsapp')))
              .onTap,
          isNotNull,
        );

        await tester.pumpWidget(screen({'configured': true, 'linked': true}));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('search-mode:hr')));
        await tester.pumpAndSettle();
        expect(find.text('Linked'), findsOneWidget);
        expect(
          tester
              .widget<NrListRow>(find.byKey(const ValueKey('search-hr:whatsapp')))
              .onTap,
          isNotNull,
        );
      },
    );
  });

  group('E: Menu cleanup', () {
    testWidgets(
      'Menu shows every feature once and collapses All Tools under Advanced',
      (tester) async {
        _size(tester, const Size(390, 844));
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              settingsStoreProvider.overrideWithValue(_MemoryStore()),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              home: const FeatureMenuScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.textContaining('17 tools'), findsNothing);

        final titles = [
          for (final g in featureGroups.values)
            for (final f in g) f.title,
        ];
        expect(titles, contains('Full Autopilot'));
        expect(titles, isNot(contains('Apply to Jobs')));
        expect(titles, isNot(contains('Company Career Applications')));
        expect(titles, isNot(contains('Company Career Search')));
        expect(titles, isNot(contains('Hiring Posts')));
        expect(titles, isNot(contains('All Tools')));

        // All Tools is under collapsed Advanced.
        final rows = <String>{};
        for (var i = 0; i < 30; i++) {
          for (final title in titles) {
            final row = find.byKey(ValueKey('feature:$title'));
            expect(row.evaluate().length, lessThan(2), reason: title);
            if (row.evaluate().isNotEmpty) rows.add(title);
          }
          await tester.drag(
            find.byType(Scrollable).first,
            const Offset(0, -200),
          );
          await tester.pumpAndSettle();
        }
        expect(rows, titles.toSet());
        final advanced = find.byKey(const ValueKey('menu-advanced-dev'));
        expect(advanced, findsOneWidget);
        expect(find.byKey(const ValueKey('feature:All Tools')), findsNothing);
        await tester.tap(find.text('Advanced'));
        await tester.pumpAndSettle();
        expect(find.byKey(const ValueKey('feature:All Tools')), findsOneWidget);

        // tabHomes routes Pending reviews to /jobs?stage=review.
        expect(
          tabHomesMatching('pending reviews').single.route,
          '/jobs?stage=review',
        );
      },
    );
  });

  group('F & G: Jobs stage labels and unified review navigation', () {
    testWidgets(
      'Jobs renders all 4 exact stage labels without clipping at 320px',
      (tester) async {
        _size(tester, const Size(320, 640));
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(_mockClient()),
              jobsProvider.overrideWith(
                (ref, f) async => {'jobs': const [], 'total': 3},
              ),
              reviewProvider.overrideWith(
                (ref) async => {
                  'counts': {'answer': 2},
                  'items': [],
                },
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.lightTheme,
              builder: (context, child) => MediaQuery(
                data: MediaQuery.of(context)
                    .copyWith(textScaler: const TextScaler.linear(1.5)),
                child: child!,
              ),
              home: const JobsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        for (final (stage, label, count) in const [
          ('to_apply', 'To apply', '3'),
          ('review', 'Need you', '0'),
          ('applied', 'Applied', '3'),
          ('skipped', 'Skipped', '3'),
        ]) {
          final chip = find.byKey(ValueKey('jobs-stage:$stage'));
          await tester.ensureVisible(chip);
          await tester.pumpAndSettle();
          for (final text in [label, count]) {
            expect(
              find
                  .descendant(of: chip, matching: find.text(text))
                  .hitTestable(),
              findsOneWidget,
              reason: '$stage $text',
            );
          }
          final rect = tester.getRect(chip);
          expect(rect.left, greaterThanOrEqualTo(0));
          expect(rect.right, lessThanOrEqualTo(320));
        }
        expect(find.textContaining('Autofilled'), findsNothing);
        expect(find.textContaining('Auto-Applied'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );

    test('reviewLocationFromAlertData uses canonical /jobs?stage=review', () {
      expect(reviewLocationFromAlertData({}), '/jobs?stage=review');
      expect(
        reviewLocationFromAlertData({'job_id': '42'}),
        '/jobs?stage=review&job_id=42',
      );
    });

    testWidgets(
      '/review redirects to /jobs?stage=review preserving job_id and task_id',
      (tester) async {
        _size(tester, const Size(390, 844));
        final router = buildRouter(initialLocation: '/jobs');
        addTearDown(router.dispose);
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(_mockClient()),
              jobsProvider.overrideWith(
                (ref, f) async => {'jobs': const [], 'total': 0},
              ),
              reviewProvider.overrideWith(
                (ref) async => {
                  'counts': {'answer': 1},
                  'items': const [],
                },
              ),
            ],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pumpAndSettle();

        // Jobs tab is already mounted on All. Redirecting /review activates Needs Review.
        router.go('/review?job_id=42&task_id=9');
        await tester.pumpAndSettle();

        final uri = router.routerDelegate.currentConfiguration.uri;
        expect(uri.path, '/jobs');
        expect(uri.queryParameters['stage'], 'review');
        expect(uri.queryParameters['job_id'], '42');
        expect(uri.queryParameters['task_id'], '9');
        expect(find.bySemanticsLabel('Need you, 0'), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      },
    );
  });

  group('H: Runs readable login titles', () {
    test('runTitle maps raw login tool IDs to readable titles', () {
      expect(runTitle('login-indeed'), 'Indeed sign-in');
      expect(runTitle('login_indeed'), 'Indeed sign-in');
      expect(runTitle('login-linkedin'), 'LinkedIn sign-in');
      expect(runTitle('login_linkedin'), 'LinkedIn sign-in');
      expect(runTitle('login-naukri'), 'Naukri sign-in');
      expect(runTitle('login_naukri'), 'Naukri sign-in');
    });
  });
}
