import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'kit_harness.dart';
import 'kit_page.dart';

/// What Android sends while a finger swipes back.
Future<void> _back(WidgetTester tester, String method, [double? progress]) =>
    tester.binding.defaultBinaryMessenger.handlePlatformMessage(
      SystemChannels.backGesture.name,
      const StandardMethodCodec().encodeMethodCall(
        MethodCall(method, switch (progress) {
          null => null,
          final p => {
            'touchOffset': [p * 200, 400.0],
            'progress': p,
            'swipeEdge': 0,
          },
        }),
      ),
      (_) {},
    );

void main() {
  setUpAll(loadKitFont);
  setUp(NrDrafts.clear);

  late int below;
  Widget page() => Scaffold(
    body: Builder(
      builder: (context) => GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () => below++,
        child: const SizedBox.expand(child: Text('The page')),
      ),
    ),
  );

  Future<void> open(
    WidgetTester tester, {
    NrDraft? draft,
    bool dismissible = true,
    bool still = false,
    double text = 1,
    Size size = const Size(360, 800),
    Widget Function(Widget)? around,
  }) async {
    below = 0;
    await pumpKit(
      tester,
      page(),
      around: around,
      still: still,
      text: text,
      size: size,
    );
    showNrSheet<void>(
      tester.element(find.text('The page')),
      isDismissible: dismissible,
      builder: (context) => kitSheet(context, draft: draft),
    );
    await tester.pumpAndSettle();
  }

  double top(WidgetTester tester) => tester.getTopLeft(find.byType(NrSheet)).dy;
  final title = find.text('Check, then apply');

  testWidgets('a swipe down from its top closes it', (tester) async {
    await open(tester);
    await tester.fling(title, const Offset(0, 250), 1500);
    await tester.pumpAndSettle();
    expect(find.byType(NrSheet), findsNothing);
  });

  testWidgets('follows the finger, and comes back after a short pull', (
    tester,
  ) async {
    await open(tester);
    final rest = top(tester);
    final finger = await tester.startGesture(tester.getCenter(title));
    await finger.moveBy(const Offset(0, 30));
    await finger.moveBy(const Offset(0, 60));
    await tester.pump();
    expect(top(tester), closeTo(rest + 60, 31));
    final pulled = top(tester);
    await finger.moveBy(const Offset(0, -40));
    await tester.pump();
    expect(top(tester), closeTo(pulled - 40, 1));
    await tester.pump(const Duration(milliseconds: 200));
    await finger.up();
    await tester.pumpAndSettle();
    expect(top(tester), closeTo(rest, .5));
  });

  testWidgets('can be caught while it still opens', (tester) async {
    below = 0;
    await pumpKit(tester, page());
    showNrSheet<void>(tester.element(find.text('The page')), builder: kitSheet);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 16));
    await tester.pump(const Duration(milliseconds: 60));
    final finger = await tester.startGesture(
      tester.getTopLeft(find.byType(NrSheet)) + const Offset(100, 30),
    );
    await tester.pump();
    final held = top(tester);
    await tester.pump(const Duration(milliseconds: 200));
    expect(top(tester), held);
    await finger.moveBy(const Offset(0, 200));
    await finger.moveBy(const Offset(0, 200));
    await finger.up();
    await tester.pumpAndSettle();
    expect(find.byType(NrSheet), findsNothing);
  });

  testWidgets('the page below takes touches while the sheet still leaves', (
    tester,
  ) async {
    await open(tester);
    await tester.tap(find.byTooltip('Close'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 30));
    await tester.tapAt(const Offset(180, 60));
    expect(below, 1);
    await tester.pumpAndSettle();
  });

  testWidgets('the text scrolls first, and at its top it moves the sheet', (
    tester,
  ) async {
    await open(tester, size: const Size(360, 500));
    final rest = top(tester);
    final list = find.descendant(
      of: find.byType(NrSheet),
      matching: find.byType(SingleChildScrollView),
    );
    await tester.drag(list.first, const Offset(0, -80));
    await tester.pumpAndSettle();
    expect(top(tester), rest);
    await tester.fling(list.first, const Offset(0, 60), 300);
    await tester.pumpAndSettle();
    expect(find.byType(NrSheet), findsOneWidget);
    await tester.fling(list.first, const Offset(0, 300), 1800);
    await tester.pumpAndSettle();
    expect(find.byType(NrSheet), findsNothing);
  });

  testWidgets('closes with a tap outside, with Escape and with back', (
    tester,
  ) async {
    for (final close in <Future<void> Function()>[
      () => tester.tapAt(const Offset(180, 20)),
      () => tester.sendKeyEvent(LogicalKeyboardKey.escape),
      () => tester.binding.handlePopRoute(),
    ]) {
      await open(tester);
      await close();
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsNothing);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('one that must be answered cannot be pulled or tapped away', (
    tester,
  ) async {
    await open(tester, dismissible: false);
    await tester.tapAt(const Offset(180, 20));
    await tester.fling(title, const Offset(0, 300), 2000);
    await tester.pumpAndSettle();
    expect(find.byType(NrSheet), findsOneWidget);
  });

  group('back swipe of Android', () {
    testWidgets('shows the way, and letting go closes', (tester) async {
      await open(tester);
      final rest = top(tester);
      await _back(tester, 'startBackGesture', 0);
      await _back(tester, 'updateBackGestureProgress', .5);
      await tester.pump();
      expect(top(tester), greaterThan(rest + 20));
      await _back(tester, 'commitBackGesture');
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsNothing);
      expect(find.text('The page'), findsOneWidget);
    });

    testWidgets('a swipe that is taken back leaves it open', (tester) async {
      await open(tester);
      final rest = top(tester);
      await _back(tester, 'startBackGesture', 0);
      await _back(tester, 'updateBackGestureProgress', .7);
      await tester.pump();
      await _back(tester, 'cancelBackGesture');
      await tester.pumpAndSettle();
      expect(top(tester), closeTo(rest, .5));
    });
  });

  group('page behind', () {
    Finder behind() => find.byWidgetPredicate(
      (w) =>
          w is Transform &&
          w.transform.storage[0] < 1 &&
          w.transform.storage[0] > .9,
    );

    testWidgets('stands back, tied to the sheet', (tester) async {
      await open(tester);
      expect(behind(), findsOneWidget);
      final finger = await tester.startGesture(tester.getCenter(title));
      await finger.moveBy(const Offset(0, 30));
      await finger.moveBy(const Offset(0, 200));
      await tester.pump();
      final scale = tester.widget<Transform>(behind()).transform.storage[0];
      expect(scale, inExclusiveRange(.945, 1));
      await finger.up();
      await tester.pumpAndSettle();
    });

    testWidgets('stays with reduced motion and on a slow phone', (
      tester,
    ) async {
      await open(tester, still: true);
      expect(behind(), findsNothing);
      expect(find.byType(NrSheet), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await open(
        tester,
        around: (child) => NrDepthScope(enabled: false, child: child),
      );
      expect(behind(), findsNothing);
    });
  });

  group('typed text', () {
    late TextEditingController note;
    setUp(() => note = TextEditingController());
    tearDown(() => note.dispose());
    NrDraft draft() => NrDraft(id: 'note:1', controller: note);
    Future<void> type(WidgetTester tester, String text) async {
      await tester.enterText(find.byKey(const ValueKey('note')), text);
      await tester.pump();
    }

    testWidgets('a swipe down asks once, and Keep brings it back later', (
      tester,
    ) async {
      await open(tester, draft: draft());
      await type(tester, 'I can start in March');
      await tester.fling(title, const Offset(0, 300), 2000);
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsOneWidget);
      expect(find.text('Keep what you typed for next time?'), findsOneWidget);
      // Still one sheet, no window over it.
      expect(find.byType(Dialog), findsNothing);
      await tester.tap(find.byKey(const ValueKey('draft-keep')));
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsNothing);
      await tester.pumpWidget(const SizedBox());

      note.clear();
      NrDrafts.keep('note:1', 'I can start in March');
      await open(tester, draft: draft());
      expect(note.text, 'I can start in March');
    });

    testWidgets('Drop forgets it', (tester) async {
      await open(tester, draft: draft());
      await type(tester, 'Something');
      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('draft-drop')));
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsNothing);
      expect(NrDrafts.read('note:1'), isNull);
    });

    testWidgets('nothing typed asks nothing', (tester) async {
      await open(tester, draft: draft());
      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      expect(find.byType(NrSheet), findsNothing);
    });

    testWidgets('going on typing takes the question away', (tester) async {
      await open(tester, draft: draft());
      await type(tester, 'One');
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.text('Keep what you typed for next time?'), findsOneWidget);
      await type(tester, 'One more');
      expect(find.text('Keep what you typed for next time?'), findsNothing);
    });
  });

  testWidgets('fits with 200 % text at 320 dp and over the keyboard', (
    tester,
  ) async {
    final note = TextEditingController();
    addTearDown(note.dispose);
    await open(
      tester,
      text: 2,
      size: const Size(320, 640),
      draft: NrDraft(id: 'n', controller: note),
    );
    expect(tester.takeException(), isNull);
    tester.view.viewInsets = const FakeViewPadding(bottom: 500);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.enterText(find.byKey(const ValueKey('note')), 'x');
    await tester.pump();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.byKey(const ValueKey('draft-keep')), findsOneWidget);
  });

  testWidgets('reads as one named place', (tester) async {
    final semantics = tester.ensureSemantics();
    await open(tester);
    expect(find.semantics.byLabel('The page'), findsNothing);
    expect(
      tester.getSemantics(title),
      isSemantics(isHeader: true, label: 'Check, then apply'),
    );
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    semantics.dispose();
  });

  group('pages', () {
    Widget first() => Scaffold(
      body: Column(
        children: [
          const SizedBox(height: 200),
          Builder(
            builder: (context) => NrListRow(
              title: 'Open it',
              onTap: () => nrOpenFrom(
                context,
                () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const Scaffold(body: Text('Second page')),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );

    testWidgets('a row grows into its page and the way can be turned', (
      tester,
    ) async {
      await pumpKit(tester, first());
      await tester.tap(find.text('Open it'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 40));
      final half = tester.getSize(find.byType(NrClip).last);
      expect(half.height, inExclusiveRange(60, 800));
      // Back before it has arrived.
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.text('Second page'), findsNothing);
      await tester.tap(find.text('Open it'));
      await tester.pumpAndSettle();
      expect(find.text('Second page'), findsOneWidget);
    });

    testWidgets('the back swipe of Android moves the page', (tester) async {
      await pumpKit(tester, first());
      await tester.tap(find.text('Open it'));
      await tester.pumpAndSettle();
      await _back(tester, 'startBackGesture', 0);
      await _back(tester, 'updateBackGestureProgress', .5);
      await tester.pump();
      expect(find.text('Open it'), findsOneWidget);
      await _back(tester, 'commitBackGesture');
      await tester.pumpAndSettle();
      expect(find.text('Second page'), findsNothing);
    }, variant: TargetPlatformVariant.only(TargetPlatform.android));

    testWidgets('reduced motion only fades', (tester) async {
      await pumpKit(tester, first(), still: true);
      await tester.tap(find.text('Open it'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 110));
      expect(tester.getSize(find.text('Second page')).height, greaterThan(0));
      expect(tester.getTopLeft(find.text('Second page')).dy, 0);
      await tester.pumpAndSettle();
    });
  });
}
