import 'dart:io';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/lucide_icon.dart';
import 'package:agentic_job_seeker/ui/widgets/match_ring.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'field_finder.dart';

void _phone(WidgetTester tester, Size size) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Widget _page(List<Widget> children, {double scale = 1, Widget? header}) =>
    MaterialApp(
      theme: AppTheme.lightTheme,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: Scaffold(
        body: NrPage(header: header, children: children),
      ),
    );

void main() {
  // Real letter widths: the test font is far wider than the app's.
  setUpAll(() async {
    final loader = FontLoader('PlusJakartaSans');
    for (final weight in ['Regular', 'Medium', 'SemiBold', 'Bold']) {
      final bytes = File('assets/fonts/PlusJakartaSans-$weight.ttf')
          .readAsBytesSync();
      loader.addFont(Future.value(ByteData.sublistView(bytes)));
    }
    await loader.load();
  });

  test('sizes, colours and old parts stay in the theme', () {
    final rules = {
      'text size': RegExp(r'\bfontSize\s*:'),
      'text weight': RegExp(r'FontWeight\.w[1-9]00|w800'),
      'colour value': RegExp(r'\bColor\(0x|Color\.from(ARGB|RGBO)'),
      'old value': RegExp(r'\bspace(4|8|12|16|20|24|32)\b|nrText\('),
      'old part': RegExp(
        'NrHeroCard|NrGradientButton|NrSoftButton|NrBadge|NrScreenHeader|'
        'NrSegmented|NrColorHeaderPage|MatchRing|FilterChip',
      ),
      'white': RegExp(r'Colors\.(white|black|grey|blue|red|green|orange)'),
    };
    final found = <String>[];
    for (final file in Directory(
      'lib/ui',
    ).listSync(recursive: true).whereType<File>()) {
      final name = file.uri.pathSegments.last;
      if (!name.endsWith('.dart') ||
          name == 'theme.dart' ||
          name == 'log_view.dart') {
        continue;
      }
      for (final (i, line) in file.readAsLinesSync().indexed) {
        if (line.trimLeft().startsWith('//')) continue;
        for (final MapEntry(key: what, value: rule) in rules.entries) {
          // A scanner needs plain white behind the WhatsApp QR code.
          if (what == 'white' && name == 'whatsapp_screen.dart') continue;
          if (rule.hasMatch(line)) found.add('$name:${i + 1} $what');
        }
      }
    }
    expect(found, isEmpty);
  });

  test('no window cuts its own warning: every one of them scrolls', () {
    final cut = <String>[];
    for (final file in Directory(
      'lib/ui',
    ).listSync(recursive: true).whereType<File>()) {
      final code = file.readAsStringSync();
      for (final start in RegExp(r'\bAlertDialog\(').allMatches(code)) {
        var depth = 1;
        var end = start.end;
        while (depth > 0) {
          depth += switch (code[end++]) { '(' => 1, ')' => -1, _ => 0 };
        }
        final window = code.substring(start.start, end);
        if (!window.contains('scrollable: true') &&
            !window.contains('SingleChildScrollView')) {
          cut.add('${file.path}: ${window.substring(0, 80)}');
        }
      }
    }
    expect(cut, isEmpty);
  });

  testWidgets('a label stands above its field and is read with it', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    await tester.pumpWidget(
      _page([const NrLabelled('Web address', child: TextField())]),
    );
    final field = fieldLabelled('Web address');
    expect(field, findsOneWidget);
    expect(
      tester.getBottomLeft(find.text('Web address')).dy + s8,
      tester.getTopLeft(field).dy,
    );
    // Once, on the field itself.
    expect(find.bySemanticsLabel('Web address'), findsOneWidget);
    expect(
      tester.getSemantics(find.bySemanticsLabel('Web address')),
      isSemantics(isTextField: true, label: 'Web address'),
    );
    semantics.dispose();
  });

  testWidgets('no hairline touches a coloured row', (tester) async {
    for (final (band, lines) in [(null, 2), (0, 1), (1, 0), (2, 1)]) {
      await tester.pumpWidget(
        _page([
          NrGroup(
            band: band,
            children: const [Text('one'), Text('two'), Text('three')],
          ),
        ]),
      );
      expect(find.byType(Divider), findsNWidgets(lines), reason: '$band');
    }
  });

  testWidgets('a row with a time has no arrow, a row without one has', (
    tester,
  ) async {
    double arrows() => find
        .byWidgetPredicate((w) => w is LucideIcon)
        .evaluate()
        .length
        .toDouble();
    await tester.pumpWidget(
      _page([
        NrGroup(
          children: [NrListRow(title: 'Emails', onTap: () {})],
        ),
      ]),
    );
    final withArrow = arrows();
    await tester.pumpWidget(
      _page([
        NrGroup(
          children: [NrListRow(title: 'Emails', meta: '4:45 PM', onTap: () {})],
        ),
      ]),
    );
    expect(arrows(), withArrow - 1);
    expect(find.text('4:45 PM'), findsOneWidget);
  });

  testWidgets('short answers stay in two columns at 320 wide with 1.3x', (
    tester,
  ) async {
    _phone(tester, const Size(320, 712));
    await tester.pumpWidget(
      _page([
        NrGroup(
          children: [
            Padding(
              padding: const EdgeInsets.all(s16),
              child: NrChoiceGrid<String>(
                choices: const [
                  NrChoice('0', 'Immediate'),
                  NrChoice('15', '15 days'),
                ],
                selected: const {'0'},
                onSelected: (_) {},
              ),
            ),
          ],
        ),
      ], scale: 1.3),
    );
    expect(
      tester.getCenter(find.text('Immediate')).dy,
      tester.getCenter(find.text('15 days')).dy,
    );
    // The chosen one keeps its tick, clear of the word's small letters.
    final word = tester.getRect(find.text('Immediate'));
    final tick = tester.getRect(
      find.byWidgetPredicate((w) => w is LucideIcon && w.name == 'check'),
    );
    expect(word.height, lessThan(40), reason: 'on one line');
    expect(tick.bottom, lessThan(word.center.dy));
    expect(tester.takeException(), isNull);
  });

  testWidgets('the second line of a header comes only after scrolling', (
    tester,
  ) async {
    _phone(tester, const Size(320, 712));
    await tester.pumpWidget(
      _page(
        [for (var i = 0; i < 30; i++) SizedBox(height: 64, child: Text('$i'))],
        scale: 1.3,
        header: const NrHeader(
          title: 'Jobs',
          hint: 'Tap a job to read it and apply',
          scrolledSubtitle: '12 to apply',
          back: false,
        ),
      ),
    );
    final height = tester.getSize(find.byType(NrHeader)).height;
    final name = tester.getTopLeft(find.text('Jobs'));
    expect(find.text('12 to apply'), findsNothing);
    await tester.drag(find.byType(ListView), const Offset(0, -400));
    await tester.pumpAndSettle();
    expect(find.text('12 to apply'), findsOneWidget);
    expect(tester.getSize(find.byType(NrHeader)).height, height);
    expect(tester.getTopLeft(find.text('Jobs')), name);
  });

  testWidgets('a word of the title is never broken by two buttons', (
    tester,
  ) async {
    _phone(tester, const Size(320, 712));
    Future<double> lines(String title) async {
      await tester.pumpWidget(
        _page(
          const [Text('page')],
          scale: 2,
          header: NrHeader(
            title: title,
            onBack: () {},
            actions: [
              NrIconButton(icon: 'plus', tooltip: 'Add', onPressed: () {}),
              NrIconButton(
                icon: 'refresh-cw',
                tooltip: 'Refresh',
                onPressed: () {},
              ),
            ],
          ),
        ),
      );
      expect(tester.takeException(), isNull);
      expect(find.byTooltip('Add').hitTestable(), findsOneWidget);
      expect(find.byTooltip('Refresh').hitTestable(), findsOneWidget);
      return tester.getSize(find.text(title)).height / 48;
    }

    expect(await lines('HR contacts'), lessThanOrEqualTo(2));
    expect(await lines('Jobs'), 1);
  });

  testWidgets('a match is read as words', (tester) async {
    final semantics = tester.ensureSemantics();
    await tester.pumpWidget(_page([const MatchPercent(score: 94)]));
    expect(find.bySemanticsLabel('94% match'), findsOneWidget);
    semantics.dispose();
  });

  for (final path in [
    '/settings?focus=server',
    '/settings/resume',
    '/tools/login_platform',
  ]) {
    testWidgets('Back to Home on $path only for the first steps', (
      tester,
    ) async {
      _phone(tester, const Size(390, 1600));
      final back = find.byKey(const ValueKey('back-to-home'));
      Future<void> open(String address) async {
        final router = buildRouter(initialLocation: address);
        addTearDown(router.dispose);
        await tester.pumpWidget(
          ProviderScope(
            key: UniqueKey(),
            overrides: [
              clientProvider.overrideWithValue(
                ApiClient(
                  baseUrl: 'https://example.invalid',
                  token: 'fixture-token',
                  httpClient: MockClient((_) async => http.Response('{}', 200)),
                ),
              ),
            ],
            child: JobSeekerApp(router: router),
          ),
        );
        await tester.pump();
        await tester.pump(const Duration(seconds: 1));
        for (var i = 0; i < 12 && back.evaluate().isEmpty; i++) {
          await tester.drag(
            find.byType(Scrollable).last,
            const Offset(0, -700),
            warnIfMissed: false,
          );
          await tester.pump(const Duration(milliseconds: 300));
        }
      }

      await open(path);
      expect(back, findsNothing);
      await open('$path${path.contains('?') ? '&' : '?'}from=start');
      expect(back, findsOneWidget);
      await tester.ensureVisible(back);
      await tester.pump(const Duration(milliseconds: 300));
      await tester.tap(back);
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 1));
      expect(back.hitTestable(), findsNothing);
      expect(find.text('NextRole'), findsWidgets);
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    });
  }
}
