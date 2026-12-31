// More, Settings, Profile and the screens they open: the look, the honest
// words, and room for large text.
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/documents_screen.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:agentic_job_seeker/ui/screens/pending_questions_screen.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/remote_view_screen.dart';
import 'package:agentic_job_seeker/ui/screens/resume_ats_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/screens/site_logins_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Store implements SettingsStore {
  _Store([this.current = const ServerSettings()]);
  ServerSettings current;

  @override
  Future<ServerSettings> load() async => current;
  @override
  Future<void> save(ServerSettings s) async => current = s;
}

const _accounts = [
  {
    'host': 'linkedin.com',
    'label': 'LinkedIn',
    'kind': 'board',
    'state': 'signed_in',
    'last_signed_in': '2026-12-29T10:00:00Z',
  },
  {'host': 'naukri.com', 'label': 'Naukri', 'kind': 'board', 'state': 'saved'},
  {
    'host': 'indeed.com',
    'label': 'Indeed',
    'kind': 'board',
    'state': 'needs_sign_in',
  },
];

const _question = {
  'id': 3,
  'question': 'What is your notice period?',
  'scope': '',
  'options': ['Immediate', '15 days', '30 days', '60 days'],
  'seen': 6,
};

Map<String, dynamic> _profile({bool missing = false}) => {
  'profile': {
    'applicant': {
      'name': 'Sample Person',
      'email': 'sample@example.com',
      if (!missing) 'phone': '+91 90000 00000',
      'experience_years': 6,
    },
    'safety': {'confirmed_by_user': true, 'dry_run_default': false},
  },
  'yaml': 'applicant:\n  name: Sample Person\n',
};

ApiClient _client({List<http.Request>? sent}) => ApiClient(
  baseUrl: 'https://jobs.example.com',
  token: 'x' * 40,
  httpClient: MockClient((r) async {
    sent?.add(r);
    final path = r.url.path;
    Object body = <String, dynamic>{};
    if (path.endsWith('/site-accounts')) body = {'accounts': _accounts};
    if (path.endsWith('/form-questions')) {
      body = {
        'questions': [_question],
      };
    }
    if (path.endsWith('/profile')) body = _profile();
    if (path.endsWith('/notifications/status')) {
      body = {
        'ntfy': {'configured': false},
        'telegram': {'configured': false},
        'fcm': {'configured': true, 'devices': 1},
      };
    }
    if (path.endsWith('/documents')) {
      body = {
        'documents': [
          for (final (i, tier) in ['auto', 'auto', 'ask', 'blocked'].indexed)
            {
              'doc_type': 'doc$i',
              'tier': tier,
              'label': 'Sample document number $i',
              'description': 'A plain line on what this file is for.',
              'allowed_exts': ['.pdf'],
              'exists': i == 1,
              'filename': 'sample.pdf',
              'size': 2048,
            },
        ],
      };
    }
    return http.Response(
      jsonEncode(body),
      200,
      headers: {'content-type': 'application/json'},
    );
  }),
);

const _idle = {
  'candidate': 'Sample Person',
  'credentials': {
    'gmail_user': 'sample@example.com',
    'gmail_app_password': true,
    'telegram_bot_token': true,
    'telegram_ready': false,
  },
  'login_sessions_saved': {'linkedin': true, 'naukri': true, 'indeed': false},
  'autopilot': {'stopped': false},
  'runs': {'running': <Object>[], 'queued': <Object>[]},
};

Widget _app(
  Widget home, {
  _Store? store,
  ApiClient? client,
  Map<String, dynamic> status = _idle,
  ThemeData? theme,
  double scale = 1,
  bool contrast = false,
}) => ProviderScope(
  retry: (_, _) => null,
  overrides: [
    settingsStoreProvider.overrideWithValue(store ?? _Store()),
    clientProvider.overrideWithValue(client ?? _client()),
    statusProvider.overrideWith((ref) async => status),
  ],
  child: MaterialApp(
    theme: theme ?? AppTheme.lightTheme,
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(
        context,
      ).copyWith(textScaler: TextScaler.linear(scale), highContrast: contrast),
      child: child!,
    ),
    home: home,
  ),
);

void _size(WidgetTester t, Size size) {
  t.view.physicalSize = size;
  t.view.devicePixelRatio = 1;
  addTearDown(t.view.reset);
}

Finder _in(String key, Finder f) =>
    find.descendant(of: find.byKey(ValueKey(key)), matching: f);

/// Sizes of all words on screen; pictures drawn with a font do not count.
List<double> _sizes(WidgetTester t) {
  final sizes = <double>[];
  for (final e in find.byType(RichText).evaluate()) {
    (e.widget as RichText).text.visitChildren((span) {
      final style = span is TextSpan && (span.text ?? '').trim().isNotEmpty
          ? span.style
          : null;
      final icon = (style?.fontFamily ?? '').contains(
        RegExp('icon|lucide', caseSensitive: false),
      );
      if (style?.fontSize != null && !icon) sizes.add(style!.fontSize!);
      return true;
    });
  }
  return sizes;
}

void main() {
  group('Appearance', () {
    testWidgets('theme, Light and Dark, and the bars are chosen and kept', (
      t,
    ) async {
      _size(t, const Size(390, 844));
      final store = _Store();
      await t.pumpWidget(_app(const SettingsScreen(), store: store));
      await t.pumpAndSettle();
      expect(find.text('Morning Blue'), findsOne);
      expect(find.text('Plum and Cream'), findsOne);

      await t.tap(find.byKey(const ValueKey('palette:plum')));
      await t.pumpAndSettle();
      expect(store.current.palette, NrPalette.plum);
      await t.tap(find.byKey(const ValueKey('theme:dark')));
      await t.pumpAndSettle();
      expect(store.current.themeMode, ThemeMode.dark);
      await t.tap(find.byKey(const ValueKey('see-through-bars')));
      await t.pumpAndSettle();
      expect(store.current.seeThroughBars, SeeThroughBars.off);
      await t.tap(find.byKey(const ValueKey('see-through-bars')));
      await t.pumpAndSettle();
      expect(store.current.seeThroughBars, SeeThroughBars.on);
      // The server is not touched by a choice of colour.
      expect(store.current.baseUrl, '');
    });

    testWidgets('says why the bars are solid', (t) async {
      _size(t, const Size(390, 844));
      final slow = _Store(
        const ServerSettings(seeThroughBars: SeeThroughBars.slow),
      );
      await t.pumpWidget(_app(const SettingsScreen(), store: slow));
      await t.pumpAndSettle();
      expect(find.text('Off. This phone was slow with them.'), findsOne);

      await t.pumpWidget(const SizedBox());
      await t.pumpWidget(_app(const SettingsScreen(), contrast: true));
      await t.pumpAndSettle();
      expect(find.text('Solid while high contrast is on'), findsOne);
      await t.tap(find.byKey(const ValueKey('see-through-bars')));
      await t.pumpAndSettle();
      expect(find.text('Solid while high contrast is on'), findsOne);
    });

    testWidgets('the row in More names the look and opens it', (t) async {
      _size(t, const Size(390, 844));
      final router = buildRouter(initialLocation: '/menu');
      addTearDown(router.dispose);
      await t.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(
              _Store(
                const ServerSettings(
                  palette: NrPalette.plum,
                  themeMode: ThemeMode.dark,
                ),
              ),
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await t.pumpAndSettle();
      final row = find.byKey(const ValueKey('menu-appearance'));
      await t.scrollUntilVisible(
        row,
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(
        _in('menu-appearance', find.text('Plum and Cream, dark')),
        findsOne,
      );
      await Scrollable.ensureVisible(t.element(row), alignment: .5);
      await t.pumpAndSettle();
      await t.tap(row);
      await t.pumpAndSettle();
      expect(find.widgetWithText(NrHeader, 'Settings'), findsOne);
      // Appearance is on screen at once, not below a server form.
      expect(
        t.getRect(find.byKey(const ValueKey('palette:plum'))).bottom,
        lessThan(844),
      );
      await t.pumpWidget(const SizedBox());
    });
  });

  group('More', () {
    testWidgets('search opens in view from anywhere on the page', (t) async {
      _size(t, const Size(390, 844));
      await t.pumpWidget(_app(const FeatureMenuScreen()));
      await t.pumpAndSettle();
      await t.drag(find.byType(Scrollable).first, const Offset(0, -900));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('menu-search')));
      await t.pumpAndSettle();
      final field = find.byType(TextField).hitTestable();
      expect(field, findsOne);
      for (final words in ['dark', 'colour', 'theme']) {
        await t.enterText(field, words);
        await t.pumpAndSettle();
        expect(
          find.byKey(const ValueKey('menu-appearance')),
          findsOne,
          reason: words,
        );
      }
      await t.tap(find.byTooltip('Close search'));
      await t.pumpAndSettle();
      expect(find.byType(TextField), findsNothing);
      expect(find.text('Saved form answers'), findsOne);
    });

    testWidgets('the whole warning can be read on a small phone at 2x', (
      t,
    ) async {
      _size(t, const Size(320, 640));
      await t.pumpWidget(
        _app(
          Consumer(
            builder: (context, ref, _) => TextButton(
              onPressed: () => confirmAutomaticModeOff(context, ref),
              child: const Text('go'),
            ),
          ),
          status: {..._idle, 'runs': null},
          scale: 2,
        ),
      );
      await t.pumpAndSettle();
      await t.tap(find.text('go'));
      await t.pumpAndSettle();
      final window = find.byType(AlertDialog);
      final words = find.descendant(
        of: window,
        matching: find.textContaining('Nothing is applied or emailed'),
      );
      expect(words, findsOne);
      await t.drag(
        find.descendant(of: window, matching: find.byType(Scrollable)).first,
        const Offset(0, -2000),
      );
      await t.pumpAndSettle();
      final last = t.getRect(words).bottom;
      expect(find.text('Keep it on').hitTestable(), findsOne);
      expect(find.text('Turn off').hitTestable(), findsOne);
      expect(last, lessThan(t.getRect(find.text('Keep it on')).top));
      expect(t.takeException(), isNull);
    });

    for (final (name, runs, asks) in [
      (
        'work is running',
        {
          'running': [
            {'run_id': 'a', 'state': 'running'},
          ],
          'queued': <Object>[],
        },
        true,
      ),
      ('nobody knows what runs', null, true),
      ('nothing runs', {'running': <Object>[], 'queued': <Object>[]}, false),
    ]) {
      testWidgets('turning automatic mode off when $name', (t) async {
        bool? off;
        await t.pumpWidget(
          _app(
            Consumer(
              builder: (context, ref, _) {
                ref.watch(statusProvider);
                return TextButton(
                  onPressed: () async =>
                      off = await confirmAutomaticModeOff(context, ref),
                  child: const Text('go'),
                );
              },
            ),
            status: {..._idle, 'runs': runs},
          ),
        );
        await t.pumpAndSettle();
        await t.tap(find.text('go'));
        await t.pumpAndSettle();
        if (!asks) {
          expect(off, isTrue);
          expect(find.byType(AlertDialog), findsNothing);
          return;
        }
        expect(off, isNull);
        expect(find.text('Turn off automatic mode?'), findsOne);
        await t.tap(find.text('Keep it on'));
        await t.pumpAndSettle();
        expect(off, isFalse);
        await t.tap(find.text('go'));
        await t.pumpAndSettle();
        await t.tap(find.text('Turn off'));
        await t.pumpAndSettle();
        expect(off, isTrue);
      });
    }
  });

  group('honest states', () {
    testWidgets('only a proven sign-in is green, only a needed one orange', (
      t,
    ) async {
      _size(t, const Size(390, 3000));
      await t.pumpWidget(_app(const SettingsScreen()));
      await t.pumpAndSettle();
      final c = NrColors.of(t.element(find.byType(SettingsScreen)));
      Color? ink(String id, String words) =>
          t.widget<Text>(_in('settings-$id', find.text(words))).style?.color;
      expect(ink('linkedin', 'Signed in'), c.confirmed);
      expect(ink('naukri', 'Saved, not checked yet'), c.text2);
      expect(ink('indeed', 'Sign in again'), c.needsYouText);
      // Telegram has its key but no chat: on, and not working yet.
      expect(ink('telegram', 'On, not linked yet'), c.needsYouText);
      expect(_in('settings-telegram', find.text('Linked')), findsNothing);
    });

    test('words for every state of a sign-in', () {
      final words = {
        for (final s in SiteLoginState.values) s: siteLoginWords(s),
      };
      expect(words[SiteLoginState.signedIn], ('Signed in', NrTone.success));
      expect(
        [
          for (final MapEntry(:key, :value) in words.entries)
            if (value.$2 == NrTone.success) key,
        ],
        [SiteLoginState.signedIn],
      );
      expect(words[SiteLoginState.saved]!.$1, 'Saved, not checked yet');
      expect(
        siteLoginWords(SiteLoginState.needsSignIn, never: true).$1,
        'Not signed in',
      );
    });

    testWidgets('phone alerts do not call an unlinked Telegram on', (t) async {
      _size(t, const Size(390, 1600));
      await t.pumpWidget(_app(const PhoneAlertsScreen()));
      await t.pumpAndSettle();
      expect(
        _in('alert-channel:telegram', find.text('On, not linked yet')),
        findsOne,
      );
      expect(_in('alert-channel:telegram', find.text('Link')), findsOne);
    });
  });

  group('Profile', () {
    testWidgets('section=sending opens at the two switches', (t) async {
      _size(t, const Size(390, 600));
      await t.pumpWidget(
        _app(const ProfileEditorScreen(initialSection: 'sending')),
      );
      await t.pumpAndSettle();
      final first = find.text('Enable live emails and applications');
      expect(first.hitTestable(), findsOne);
      expect(t.getRect(first).top, greaterThan(88), reason: 'below the header');
      expect(
        find.text('Scheduled autopilot sends real applications'),
        findsOne,
      );
    });

    testWidgets('names what is missing; Yes and No stand at the right', (
      t,
    ) async {
      _size(t, const Size(390, 844));
      await t.pumpWidget(_app(const ProfileEditorScreen()));
      await t.pumpAndSettle();
      expect(find.byType(NrNeedsYou), findsOne);
      expect(find.byType(NrProgressBar), findsOne);
      expect(find.byKey(const ValueKey('save-profile')), findsNothing);

      final page = find.text('Education and eligibility');
      await t.scrollUntilVisible(
        page,
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await Scrollable.ensureVisible(t.element(page), alignment: .5);
      await t.pumpAndSettle();
      await t.tap(page);
      await t.pumpAndSettle();
      final choice = find.byKey(const ValueKey('choice:Requires sponsorship?'));
      await Scrollable.ensureVisible(t.element(choice), alignment: .5);
      await t.pumpAndSettle();
      final label = find.descendant(
        of: choice,
        matching: find.text('Requires sponsorship?'),
      );
      final yes = find.descendant(of: choice, matching: find.text('Yes'));
      expect(t.getRect(yes).left, greaterThan(t.getRect(label).right));
      // Save comes with the first change, and goes with Clear.
      final save = find.byKey(const ValueKey('save-profile'));
      expect(save, findsNothing);
      await t.tap(yes);
      await t.pumpAndSettle();
      expect(save, findsOne);
      await t.tap(find.descendant(of: choice, matching: find.text('Clear')));
      await t.pumpAndSettle();
      expect(save, findsNothing);
    });

    testWidgets('one filled button: Save while there is something to save', (
      t,
    ) async {
      _size(t, const Size(390, 844));
      await t.pumpWidget(_app(const ProfileEditorScreen()));
      await t.pumpAndSettle();
      List<NrButtonKind> filled() => [
        for (final b in t.widgetList<NrButton>(find.byType(NrButton)))
          if (const {
            NrButtonKind.primary,
            NrButtonKind.needsYou,
          }.contains(b.kind))
            b.kind,
      ];
      expect(filled(), [NrButtonKind.needsYou]);

      final page = find.text('Contact and location');
      await t.scrollUntilVisible(
        page,
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await Scrollable.ensureVisible(t.element(page), alignment: .5);
      await t.pumpAndSettle();
      await t.tap(page);
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField).first, 'Another Person');
      await t.pumpAndSettle();
      await t.binding.handlePopRoute();
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('save-profile')), findsOne);
      expect(find.byType(NrNeedsYou), findsOne);
      expect(filled(), [NrButtonKind.primary]);
    });

    testWidgets('with large text the answers stand under the question', (
      t,
    ) async {
      _size(t, const Size(320, 712));
      await t.pumpWidget(_app(const ProfileEditorScreen(), scale: 1.3));
      await t.pumpAndSettle();
      final page = find.text('Education and eligibility');
      await t.scrollUntilVisible(
        page,
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await Scrollable.ensureVisible(t.element(page), alignment: .5);
      await t.pumpAndSettle();
      await t.tap(page);
      await t.pumpAndSettle();
      final choice = find.byKey(const ValueKey('choice:Requires sponsorship?'));
      final label = find.descendant(
        of: choice,
        matching: find.text('Requires sponsorship?'),
      );
      final yes = find.descendant(of: choice, matching: find.text('Yes'));
      expect(t.getRect(yes).top, greaterThanOrEqualTo(t.getRect(label).bottom));
    });
  });

  // -----------------------------------------------------------------------
  // Every screen: four sizes of text, and room for large text.

  final screens = <String, Widget Function()>{
    'More': FeatureMenuScreen.new,
    'Settings': SettingsScreen.new,
    'Resume settings': () => const SettingsScreen(resumeOnly: true),
    'Profile': ProfileEditorScreen.new,
    'Saved answers': () => const ProfileEditorScreen(initialSection: 'answers'),
    'Questions': PendingQuestionsScreen.new,
    'Documents': DocumentsScreen.new,
    'Resume score': ResumeAtsScreen.new,
    'Site logins': SiteLoginsScreen.new,
    'Link accounts': LinkAccountScreen.new,
    'Phone alerts': PhoneAlertsScreen.new,
  };
  for (final MapEntry(key: name, value: screen) in screens.entries) {
    testWidgets('$name uses four sizes and at most one large title', (t) async {
      _size(t, const Size(390, 4000));
      await t.pumpWidget(_app(screen()));
      await t.pumpAndSettle();
      final sizes = _sizes(t);
      expect(sizes, isNotEmpty);
      expect(sizes.toSet().difference({28, 20, 16, 13}), isEmpty);
      expect(sizes.where((s) => s == 28).length, lessThanOrEqualTo(1));
      await t.pumpWidget(const SizedBox());
    });

    for (final (scale, palette, brightness) in [
      (1.3, NrPalette.blue, Brightness.light),
      (1.3, NrPalette.plum, Brightness.dark),
      (2.0, NrPalette.blue, Brightness.dark),
      (2.0, NrPalette.plum, Brightness.light),
    ]) {
      testWidgets(
        '$name fits 320 wide at $scale (${palette.name} ${brightness.name})',
        (t) async {
          _size(t, const Size(320, 712));
          await t.pumpWidget(
            _app(
              screen(),
              scale: scale,
              theme: AppTheme.themeFor(palette, brightness),
            ),
          );
          await t.pumpAndSettle();
          expect(t.takeException(), isNull);
          // All the way down, so that every row has been laid out.
          for (var i = 0; i < 12; i++) {
            await t.drag(
              find.byType(Scrollable).first,
              const Offset(0, -500),
              warnIfMissed: false,
            );
            await t.pump();
          }
          await t.pumpAndSettle();
          expect(t.takeException(), isNull);
          await t.pumpWidget(const SizedBox());
        },
      );
    }
  }

  testWidgets('Remote view keeps its buttons at 320 wide with large text', (
    t,
  ) async {
    for (final scale in [1.3, 2.0]) {
      _size(t, const Size(320, 712));
      await t.pumpWidget(
        _app(
          const RemoteViewScreen(attentionId: 9, kind: 'login'),
          scale: scale,
        ),
      );
      await t.pump(const Duration(milliseconds: 50));
      await t.pump(const Duration(milliseconds: 50));
      expect(t.takeException(), isNull);
      for (final words in ['Skip job', "I'm done"]) {
        expect(find.text(words).hitTestable(), findsOne, reason: '$scale');
      }
      await t.pumpWidget(const SizedBox());
      await t.pump(const Duration(seconds: 1));
    }
  });
}
