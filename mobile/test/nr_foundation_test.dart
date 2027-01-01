import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/nr_glass.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemoryStore implements SettingsStore {
  ServerSettings current = const ServerSettings();

  @override
  Future<ServerSettings> load() async => current;
  @override
  Future<void> save(ServerSettings s) async => current = s;
}

void _phone(WidgetTester tester, [Size size = const Size(390, 844)]) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.view.padding = const FakeViewPadding(top: 32, bottom: 24);
  tester.view.viewPadding = const FakeViewPadding(top: 32, bottom: 24);
  addTearDown(tester.view.reset);
}

int _blurs() => find.byType(BackdropFilter).evaluate().length;

/// Fails when a blurred area lies inside another one.
void _expectNoGlassOnGlass() {
  for (final filter in find.byType(BackdropFilter).evaluate()) {
    expect(filter.findAncestorWidgetOfExactType<BackdropFilter>(), isNull);
  }
}

Widget _page({
  double scale = 1,
  bool contrast = false,
  bool glass = true,
  Widget? header = const NrHeader(title: 'Jobs', back: false),
  List<Widget>? children,
  Widget? bar,
}) => MaterialApp(
  theme: AppTheme.lightTheme,
  builder: (context, child) => MediaQuery(
    data: MediaQuery.of(context)
        .copyWith(highContrast: contrast, textScaler: TextScaler.linear(scale)),
    child: NrGlassScope(glass: glass, child: child!),
  ),
  home: Scaffold(
    extendBody: true,
    bottomNavigationBar: bar,
    body: NrPage(
      header: header,
      children:
          children ??
          [
            for (var i = 0; i < 40; i++)
              SizedBox(
                key: ValueKey('row$i'),
                height: 64,
                child: Text('row $i'),
              ),
          ],
    ),
  ),
);

void main() {
  group('glass', () {
    testWidgets('the header turns to glass once the page has scrolled', (
      tester,
    ) async {
      _phone(tester);
      await tester.pumpWidget(_page());
      expect(_blurs(), 0);
      await tester.drag(find.byType(ListView), const Offset(0, -200));
      await tester.pump();
      expect(_blurs(), 1);
      await tester.tap(find.text('Jobs'));
      await tester.pumpAndSettle();
      expect(_blurs(), 0, reason: 'the name goes back to the top');
    });

    testWidgets('solid with high contrast and when it is switched off', (
      tester,
    ) async {
      _phone(tester);
      const bar = NrActionBar(child: Text('bar'));
      await tester.pumpWidget(_page(bar: bar));
      await tester.drag(find.byType(ListView), const Offset(0, -200));
      await tester.pump();
      expect(_blurs(), 2);
      _expectNoGlassOnGlass();
      await tester.pumpWidget(_page(bar: bar, contrast: true));
      expect(_blurs(), 0);
      await tester.pumpWidget(_page(bar: bar, glass: false));
      expect(_blurs(), 0);
      expect(find.text('bar'), findsOneWidget);
    });

    testWidgets('what is on a bar stays when the blur comes and goes', (
      tester,
    ) async {
      _phone(tester);
      const field = TextField(key: ValueKey('on the bar'));
      Widget page({bool glass = true}) => _page(
        glass: glass,
        header: const NrHeader(
          title: 'Jobs',
          back: false,
          actions: [SizedBox(width: 160, child: field)],
        ),
      );
      await tester.pumpWidget(page());
      await tester.enterText(find.byType(TextField), 'kept');
      final state = tester.state(find.byType(EditableText));
      final list = Scrollable.of(tester.element(find.text('row 3'))).position;
      for (final at in [200.0, 0.0, 200.0]) {
        list.jumpTo(at);
        await tester.pump();
        expect(_blurs(), at == 0 ? 0 : 1);
        expect(tester.state(find.byType(EditableText)), same(state));
      }
      await tester.pumpWidget(page(glass: false));
      expect(_blurs(), 0);
      expect(tester.state(find.byType(EditableText)), same(state));
      expect(find.text('kept'), findsOneWidget);
      expect(
        tester.widget<EditableText>(find.byType(EditableText)).focusNode,
        predicate<FocusNode>((node) => node.hasFocus),
      );
    });

    testWidgets('a sheet in a tab: two blurs at most and no navigation', (
      tester,
    ) async {
      _phone(tester);
      final router = buildRouter(initialLocation: '/menu');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byType(NextRoleNavBar), findsOneWidget);
      final height = tester.getSize(find.byType(NextRoleNavBar)).height;
      final tab = tester.element(find.byType(FeatureMenuScreen));
      expect(
        NextRoleNavBar.heightOf(tester.element(find.byType(NextRoleNavBar))),
        closeTo(height, .5),
        reason: 'the space left under a sheet is the one of the bar',
      );
      final open = showNrSheet<void>(
        tab,
        builder: (_) => const NrSheet(title: 'Sheet', child: Text('Body')),
      );
      await tester.pumpAndSettle();
      expect(find.byType(NextRoleNavBar), findsNothing);
      expect(_blurs(), lessThanOrEqualTo(2));
      _expectNoGlassOnGlass();
      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      await open;
      expect(find.byType(NextRoleNavBar), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('an action bar takes the place of the navigation', (
      tester,
    ) async {
      _phone(tester);
      final router = buildRouter(initialLocation: '/menu');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      final navigator = Navigator.of(
        tester.element(find.byType(FeatureMenuScreen)),
      );
      final done = navigator.push(
        MaterialPageRoute<void>(
          builder: (_) => const Scaffold(
            extendBody: true,
            body: SizedBox(),
            bottomNavigationBar: NrActionBar(child: Text('2 selected')),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byType(NextRoleNavBar), findsNothing);
      expect(tester.getBottomLeft(find.byType(NrActionBar)).dy, 844);
      // Another tab has its navigation, whatever the first one is doing.
      router.go('/runs');
      await tester.pumpAndSettle();
      expect(find.byType(NextRoleNavBar), findsOneWidget);
      router.go('/menu');
      await tester.pumpAndSettle();
      navigator.popUntil((route) => route.isFirst);
      await tester.pumpAndSettle();
      await done;
      expect(find.byType(NextRoleNavBar), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    test('slow frames are counted over the last 120', () {
      const budget = Duration(milliseconds: 16);
      const late = Duration(milliseconds: 20);
      final meter = NrFrameMeter();
      for (var i = 0; i < 12; i++) {
        expect(meter.add(late, budget), isFalse);
      }
      // One too many.
      expect(meter.add(late, budget), isTrue);
      final spread = NrFrameMeter();
      for (var i = 0; i < 2000; i++) {
        // 12 in every 120 are allowed.
        expect(spread.add(i % 10 == 0 ? late : budget, budget), isFalse);
      }
    });
  });

  group('page', () {
    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('nothing starts or stops under a bar at ${scale}x', (
        tester,
      ) async {
        _phone(tester, const Size(320, 712));
        await tester.pumpWidget(
          _page(
            scale: scale,
            header: const NrHeader(
              title: 'A page name of some length',
              hint: 'Tap a job to read it and apply',
              scrolledSubtitle: '12 to apply',
              back: false,
            ),
            bar: const NrActionBar(child: SizedBox(height: 56)),
          ),
        );
        final header = tester.getBottomLeft(find.byType(NrHeader)).dy;
        final first = scale > 1.2
            ? find.text('Tap a job to read it and apply')
            : find.byKey(const ValueKey('row0'));
        // The hint stands where the header keeps room for its second line.
        final room = scale > 1.2 ? (16 * scale).ceilToDouble() : 0;
        expect(tester.getTopLeft(first).dy, header + 8 - room);
        // Twice: the length of a lazy list is a guess until its end is built.
        for (var i = 0; i < 2; i++) {
          await tester.drag(find.byType(ListView), const Offset(0, -9000));
          await tester.pumpAndSettle();
        }
        expect(find.text('12 to apply'), findsOneWidget);
        expect(tester.getBottomLeft(find.byType(NrHeader)).dy, header);
        final bar = tester.getTopLeft(find.byType(NrActionBar)).dy;
        final last = find.byKey(const ValueKey('row39'));
        expect(tester.getBottomLeft(last).dy, lessThanOrEqualTo(bar - 16));
        // Scrolled to from below or above, a row stays clear of both bars.
        await tester.ensureVisible(find.byKey(const ValueKey('row34')));
        await tester.pumpAndSettle();
        final row = tester.getRect(find.byKey(const ValueKey('row34')));
        expect(row.top, greaterThanOrEqualTo(header));
        expect(row.bottom, lessThanOrEqualTo(bar));
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('a field that gets the focus is not left under the header', (
      tester,
    ) async {
      _phone(tester);
      final focus = FocusNode();
      addTearDown(focus.dispose);
      await tester.pumpWidget(
        _page(
          children: [
            const SizedBox(height: 300),
            TextField(focusNode: focus),
            const SizedBox(height: 900),
          ],
        ),
      );
      await tester.drag(find.byType(ListView), const Offset(0, -330));
      await tester.pumpAndSettle();
      final header = tester.getBottomLeft(find.byType(NrHeader)).dy;
      expect(tester.getTopLeft(find.byType(TextField)).dy, lessThan(header));
      focus.requestFocus();
      await tester.pumpAndSettle();
      expect(
        tester.getTopLeft(find.byType(EditableText)).dy,
        greaterThanOrEqualTo(header),
      );
    });
  });

  group('tabs and answers', () {
    Widget tabs(double scale) => _page(
      scale: scale,
      children: [
        NrTabs<int>(
          numbers: true,
          selected: 0,
          onSelected: (_) {},
          items: const [
            NrChipItem(0, 'To apply', count: 12),
            NrChipItem(1, 'Need you', count: 7, needsYou: true),
            NrChipItem(2, 'Applied'),
            NrChipItem(3, 'Skipped', count: 3),
          ],
        ),
      ],
    );

    testWidgets('tabs stand in equal parts and say number and state', (
      tester,
    ) async {
      _phone(tester, const Size(800, 844));
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(tabs(1));
      expect(find.byType(NrChipBar<int>), findsNothing);
      final widths = {
        for (final chip in find.byType(NrChip).evaluate())
          (chip.renderObject! as RenderBox).size.width.round(),
      };
      expect(widths, hasLength(1));
      // 56 in a track with 4 of padding.
      expect(tester.getSize(find.byType(NrChip).first).height, 56);
      expect(
        tester.getSemantics(find.bySemanticsLabel('To apply, 12')),
        isSemantics(isSelected: true, isButton: true),
      );
      // A number that is not known is not a zero.
      expect(find.text('–'), findsOneWidget);
      expect(find.bySemanticsLabel('Applied'), findsOneWidget);
      expect(
        tester.widget<Text>(find.text('7')).style?.color,
        NrColors.morningBlueLight.needsYouText,
      );
      handle.dispose();
    });

    testWidgets('tabs that do not fit scroll instead', (tester) async {
      _phone(tester, const Size(320, 712));
      await tester.pumpWidget(tabs(2));
      expect(find.byType(NrChipBar<int>), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('tabs beside a button do not run under it', (tester) async {
      _phone(tester, const Size(320, 712));
      await tester.pumpWidget(
        _page(
          scale: 2,
          children: [
            Row(
              children: [
                Expanded(
                  child: NrTabs<int>(
                    selected: 0,
                    onSelected: (_) {},
                    items: const [
                      NrChipItem(0, 'Applied'),
                      NrChipItem(1, 'Emails'),
                    ],
                  ),
                ),
                const SizedBox(width: 48, height: 48),
              ],
            ),
          ],
        ),
      );
      final line = tester.widget<SingleChildScrollView>(
        find.descendant(
          of: find.byType(NrChipBar<int>),
          matching: find.byType(SingleChildScrollView),
        ),
      );
      expect(line.clipBehavior, Clip.hardEdge);
    });

    testWidgets('a long chip wraps instead of being cut', (tester) async {
      _phone(tester, const Size(320, 712));
      await tester.pumpWidget(
        _page(
          scale: 2,
          children: [
            Wrap(
              children: [
                NrChip(
                  label: 'Jobs that match my years and one more',
                  onTap: () {},
                ),
              ],
            ),
          ],
        ),
      );
      expect(tester.takeException(), isNull);
      expect(tester.getSize(find.byType(NrChip)).height, greaterThan(64));
    });

    testWidgets('answers use two columns only when every word fits', (
      tester,
    ) async {
      _phone(tester, const Size(800, 844));
      final chosen = <int>[];
      Widget grid(List<String> words, {double scale = 1}) => _page(
        scale: scale,
        children: [
          NrChoiceGrid<int>(
            choices: [for (final (i, word) in words.indexed) NrChoice(i, word)],
            selected: const {1},
            onSelected: chosen.add,
          ),
        ],
      );
      final handle = tester.ensureSemantics();
      double top(String word) => tester.getTopLeft(find.text(word)).dy;
      await tester.pumpWidget(grid(['Yes', 'No']));
      expect(top('Yes'), top('No'));
      expect(
        tester.getSemantics(find.bySemanticsLabel('No')),
        isSemantics(isSelected: true, isInMutuallyExclusiveGroup: true),
      );
      await tester.tap(find.text('Yes'));
      expect(chosen, [0]);
      await tester.pumpWidget(grid(['Yes', 'No'], scale: 2));
      expect(top('No'), greaterThan(top('Yes')));
      final long = 'Only with at least two weeks of notice ' * 2;
      await tester.pumpWidget(grid(['Yes', long]));
      expect(top(long), greaterThan(top('Yes')));
      expect(tester.takeException(), isNull);
      handle.dispose();
    });
  });

  group('look', () {
    test('theme and bars are kept without touching address or code', () async {
      FlutterSecureStorage.setMockInitialValues({
        'base_url': 'https://jobs.example.com',
        'token': 'x' * 40,
        'palette': 'something newer',
      });
      final first = ProviderContainer();
      addTearDown(first.dispose);
      final before = await first.read(settingsProvider.future);
      expect(first.read(paletteProvider), NrPalette.blue);
      expect(first.read(seeThroughBarsProvider), SeeThroughBars.auto);
      first.read(paletteProvider.notifier).setPalette(NrPalette.plum);
      first.read(seeThroughBarsProvider.notifier).setBars(SeeThroughBars.off);
      await pumpEventQueue();

      final again = ProviderContainer();
      addTearDown(again.dispose);
      final after = await again.read(settingsProvider.future);
      expect(again.read(paletteProvider), NrPalette.plum);
      expect(again.read(seeThroughBarsProvider), SeeThroughBars.off);
      expect(after.baseUrl, before.baseUrl);
      expect(after.token, before.token);
      expect(after.themeMode, before.themeMode);
    });

    test('a slow phone never overrules the choice of the owner', () async {
      final c = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
      );
      addTearDown(c.dispose);
      await c.read(settingsProvider.future);
      final bars = c.read(seeThroughBarsProvider.notifier);
      bars.markSlow();
      expect(c.read(seeThroughBarsProvider), SeeThroughBars.slow);
      expect(c.read(seeThroughBarsProvider).glass, isFalse);
      bars
        ..setBars(SeeThroughBars.on)
        ..markSlow();
      expect(c.read(seeThroughBarsProvider), SeeThroughBars.on);
    });

    testWidgets('the whole app takes the chosen theme', (tester) async {
      _phone(tester);
      final router = buildRouter(initialLocation: '/menu');
      addTearDown(router.dispose);
      final container = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(_MemoryStore())],
      );
      addTearDown(container.dispose);
      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      NrColors colors() =>
          NrColors.of(tester.element(find.byType(FeatureMenuScreen)));
      expect(colors(), same(NrColors.morningBlueLight));
      container.read(paletteProvider.notifier).setPalette(NrPalette.plum);
      container.read(themeModeProvider.notifier).setMode(ThemeMode.dark);
      await tester.pumpAndSettle();
      expect(colors().ground, NrColors.plumCreamDark.ground);
      await tester.pumpWidget(const SizedBox());
    });
  });

  test('requests that could not be checked are an error, not "none"', () async {
    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'x' * 40,
      httpClient: MockClient(
        (_) async => http.Response(
          jsonEncode({
            'tool': 'attention_list',
            'is_error': true,
            'result': {'error': 'database is locked'},
          }),
          200,
        ),
      ),
    );
    addTearDown(client.close);
    final c = ProviderContainer(
      retry: (_, _) => null,
      overrides: [clientProvider.overrideWithValue(client)],
    );
    addTearDown(c.dispose);
    c.listen(attentionProvider, (_, _) {});
    await expectLater(
      c.read(attentionProvider.future),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('database is locked'),
        ),
      ),
    );
  });
}
