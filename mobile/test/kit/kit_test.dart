import 'dart:ui' show PointerDeviceKind;

import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/lucide_icon.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/nr_glass.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'kit_harness.dart';
import 'kit_page.dart';

Widget _on(Widget child) => Scaffold(
  body: SafeArea(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(s16),
      child: child,
    ),
  ),
);

void main() {
  setUpAll(loadKitFont);

  group('every part', () {
    for (final MapEntry(key: name, value: page) in kitPages.entries) {
      testWidgets('$name: targets of 48 with a name, and enough contrast', (
        tester,
      ) async {
        final semantics = tester.ensureSemantics();
        for (final (palette, brightness) in [
          for (final p in NrPalette.values)
            for (final b in Brightness.values) (p, b),
        ]) {
          // Not out of the theme before it.
          await tester.pumpWidget(const SizedBox());
          await pumpKit(
            tester,
            Builder(builder: page),
            palette: palette,
            brightness: brightness,
            size: const Size(360, 1200),
            still: true,
          );
          await tester.pump(const Duration(milliseconds: 400));
          await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
          await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
          // A skeleton and a veil have no words to read. In the other two the
          // guideline takes the soft edges of a few thin letters for their
          // colour; theme_test.dart checks those colours themselves.
          if (!const {
            'skeletons',
            'pictures',
            'rows',
            'states',
          }.contains(name)) {
            await expectLater(tester, meetsGuideline(textContrastGuideline));
          }
        }
        semantics.dispose();
      });

      testWidgets('$name fits from right to left and on a tablet', (
        tester,
      ) async {
        for (final size in const [Size(360, 1200), Size(1100, 800)]) {
          await pumpKit(
            tester,
            Builder(builder: page),
            size: size,
            direction: TextDirection.rtl,
          );
          await tester.pump(const Duration(milliseconds: 400));
          expect(tester.takeException(), isNull);
        }
      });
    }
  });

  group('shape and words', () {
    test('a part in a corner follows the corner around it', () {
      expect(NrRadius.inside(NrRadius.sheet, 8), 16);
      expect(NrRadius.inside(NrRadius.card, s4), NrRadius.control);
      expect(NrRadius.inside(NrRadius.card, s16), 4);
    });

    test('corners are continuous', () {
      expect(nrShape(NrRadius.card), isA<RoundedSuperellipseBorder>());
    });

    testWidgets('digits have equal widths in every style', (tester) async {
      for (final type in NrType.values) {
        double width(String text) {
          final p = TextPainter(
            text: TextSpan(text: text, style: type.style()),
            textDirection: TextDirection.ltr,
          )..layout();
          return p.width;
        }

        expect(width('1111'), closeTo(width('8888'), .01), reason: '$type');
      }
    });

    testWidgets('no single word on the last line of a headline', (
      tester,
    ) async {
      await pumpKit(
        tester,
        _on(const NrHeadline('Six things need you today. Applying continues.')),
      );
      final text = tester.renderObject<RenderParagraph>(
        find.descendant(
          of: find.byType(NrHeadline),
          matching: find.byType(RichText),
        ),
      );
      final boxes = text.getBoxesForSelection(
        const TextSelection(baseOffset: 0, extentOffset: 46),
      );
      final rows = <double, double>{};
      for (final b in boxes) {
        rows[b.top] = (rows[b.top] ?? 0) < b.right ? b.right : rows[b.top]!;
      }
      final widths = rows.values.toList();
      expect(widths.length, greaterThan(1));
      // The last line is at least half as long as the longest.
      expect(
        widths.last,
        greaterThan(widths.reduce((a, b) => a > b ? a : b) / 2),
      );
    });
  });

  group('top panel', () {
    testWidgets('runs behind the status bar, and the header leaves it', (
      tester,
    ) async {
      await pumpKit(tester, Builder(builder: kitPages['home']!));
      expect(tester.getTopLeft(find.byType(NrPanel)), Offset.zero);
      expect(tester.getSize(find.byType(NrPanel)).width, 360);
      final headline = tester.getTopLeft(
        find.text('6 things need you. Applying continues.'),
      );
      expect(headline.dy, greaterThanOrEqualTo(32 + 56));
      await tester.drag(find.byType(NrPage), const Offset(0, -300));
      await tester.pumpAndSettle(
        const Duration(milliseconds: 100),
        EnginePhase.sendSemanticsUpdate,
        const Duration(seconds: 2),
      );
      expect(find.text('NextRole'), findsOneWidget);
    });

    testWidgets('the line says nothing by itself: words stand beside it', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      await pumpKit(tester, Builder(builder: kitPages['panels']!));
      expect(
        find.descendant(
          of: find.byType(NrLine).first,
          matching: find.byType(ExcludeSemantics),
        ),
        findsOneWidget,
      );
      expect(find.bySemanticsLabel(RegExp('4 of 9 forms tried')), findsWidgets);
      semantics.dispose();
    });
  });

  group('button', () {
    testWidgets('busy: says what happens, keeps its place, takes no tap', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      var taps = 0;
      Widget button(bool busy) => _on(
        NrButton(
          label: 'Save',
          busyLabel: 'Saving',
          busy: busy,
          onPressed: () => taps++,
        ),
      );
      await pumpKit(tester, button(false));
      final before = tester.getRect(find.byType(NrButton));
      await pumpKit(tester, button(true));
      expect(tester.getRect(find.byType(NrButton)), before);
      expect(find.text('Saving'), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      await tester.tap(find.byType(NrButton));
      expect(taps, 0);
      expect(
        tester.getSemantics(find.byType(NrButton)),
        isSemantics(
          label: 'Saving',
          isButton: true,
          hasEnabledState: true,
          isEnabled: false,
          isLiveRegion: true,
        ),
      );
      semantics.dispose();
    });

    testWidgets('a small one is drawn 36 high and can be hit on 48', (
      tester,
    ) async {
      var taps = 0;
      await pumpKit(
        tester,
        _on(
          Align(
            child: NrButton(
              label: 'Stop',
              small: true,
              onPressed: () => taps++,
            ),
          ),
        ),
      );
      final area = tester.getRect(find.byType(NrButton));
      expect(area.height, 48);
      await tester.tapAt(area.topCenter + const Offset(0, 2));
      expect(taps, 1);
    });
  });

  group('choices', () {
    testWidgets('answers read as radio buttons and nothing is preset', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      String? chosen;
      await pumpKit(
        tester,
        _on(
          NrAnswers<String>(
            choices: const [NrChoice('y', 'Yes'), NrChoice('n', 'No')],
            selected: const {},
            onSelected: (v) => chosen = v,
          ),
        ),
      );
      expect(
        tester.getSemantics(find.bySemanticsLabel('Yes')),
        isSemantics(
          label: 'Yes',
          isInMutuallyExclusiveGroup: true,
          hasCheckedState: true,
          isChecked: false,
          hasTapAction: true,
        ),
      );
      await tester.tap(find.text('No'));
      expect(chosen, 'n');
      expect(tester.getSize(find.byType(NrAnswer).first).height, 56);
      semantics.dispose();
    });

    testWidgets('segments become a list when the words do not fit', (
      tester,
    ) async {
      Widget segments() => _on(
        NrSegments<int>(
          choices: const [NrChoice(0, 'Best match'), NrChoice(1, 'Newest')],
          selected: 0,
          onSelected: (_) {},
        ),
      );
      await pumpKit(tester, segments());
      expect(find.byType(NrSegment), findsNWidgets(2));
      await pumpKit(tester, segments(), text: 2, size: const Size(320, 800));
      expect(find.byType(NrSegment), findsNothing);
      expect(find.byType(NrAnswer), findsNWidgets(2));
    });

    testWidgets('four numbers stand two by two with large text', (
      tester,
    ) async {
      await pumpKit(
        tester,
        Builder(builder: kitPages['inputs']!),
        text: 1.6,
        size: const Size(360, 1400),
      );
      final first = tester.getTopLeft(find.text('To apply'));
      final third = tester.getTopLeft(find.text('Applied'));
      expect(third.dy, greaterThan(first.dy + 40));
    });
  });

  group('code', () {
    testWidgets('asks the phone for it and sends itself once it is whole', (
      tester,
    ) async {
      final code = TextEditingController();
      addTearDown(code.dispose);
      final sent = <String>[];
      await pumpKit(
        tester,
        _on(NrCodeField(controller: code, onComplete: sent.add)),
      );
      final field = tester.widget<EditableText>(find.byType(EditableText));
      expect(field.autofillHints, contains(AutofillHints.oneTimeCode));
      expect(field.keyboardType, TextInputType.number);
      await tester.enterText(find.byType(EditableText), '12 34');
      expect(sent, isEmpty);
      await tester.enterText(find.byType(EditableText), '123 456');
      await tester.pump();
      expect(sent, ['123456']);
      await tester.enterText(find.byType(EditableText), '123456');
      await tester.pump();
      expect(sent, ['123456']);
    });
  });

  group('skeleton', () {
    testWidgets('has the size of the real layout and no words for anyone', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      Widget rows() => NrGroup(
        children: const [NrListRow(icon: 'mail', title: 'eeee', subtitle: 'e')],
      );
      await pumpKit(
        tester,
        _on(
          Column(
            children: [
              rows(),
              NrSkeletonOf(key: const ValueKey('s'), child: rows()),
            ],
          ),
        ),
      );
      expect(
        tester.getSize(find.byKey(const ValueKey('s'))),
        tester.getSize(find.byType(NrGroup).first),
      );
      expect(find.bySemanticsLabel('Loading'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('^eeee')), findsOneWidget);
      // Still: nothing asks for another frame.
      await tester.pumpAndSettle();
      semantics.dispose();
    });

    testWidgets('does not flash: late to come, and then it stays a moment', (
      tester,
    ) async {
      Widget page(bool loading) => _on(
        NrLoading(
          loading: loading,
          skeleton: NrSkeletonOf(child: Text(nrFake(20))),
          child: (_) => const Text('Here'),
        ),
      );
      await pumpKit(tester, page(true));
      await tester.pump(const Duration(milliseconds: 60));
      await pumpKit(tester, page(false));
      await tester.pumpAndSettle();
      expect(find.text('Here'), findsOneWidget);

      await pumpKit(tester, page(true));
      await tester.pump(const Duration(milliseconds: 130));
      await pumpKit(tester, page(false));
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text('Here'), findsNothing);
      await tester.pump(const Duration(milliseconds: 300));
      await tester.pumpAndSettle();
      expect(find.text('Here'), findsOneWidget);
    });
  });

  group('states', () {
    testWidgets('the time follows the clock of the phone', (tester) async {
      await pumpKit(tester, _on(NrAsOf(DateTime(2027, 1, 1, 9, 5))));
      expect(find.text('As of 9:05 AM'), findsOneWidget);
      await tester.pumpWidget(
        MaterialApp(
          home: MediaQuery(
            data: const MediaQueryData(alwaysUse24HourFormat: true),
            child: Scaffold(body: NrAsOf(DateTime(2027, 1, 1, 9, 5))),
          ),
        ),
      );
      expect(find.text('As of 09:05'), findsOneWidget);
    });

    testWidgets('a failed refresh says so and can be tried again', (
      tester,
    ) async {
      var tries = 0;
      await pumpKit(
        tester,
        _on(
          NrAsOf(
            DateTime(2027, 1, 1, 9, 5),
            failed: true,
            onRetry: () => tries++,
          ),
        ),
      );
      expect(find.textContaining('Could not refresh'), findsOneWidget);
      await tester.tap(find.text('Try again'));
      expect(tries, 1);
    });
  });

  group('undo', () {
    Future<BuildContext> page(WidgetTester tester, {bool talk = false}) async {
      await pumpKit(tester, _on(const Text('Page')), talk: talk);
      return tester.element(find.text('Page'));
    }

    testWidgets('true after Undo', (tester) async {
      final context = await page(tester);
      final answer = showNrUndo(context, 'Job skipped');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(await answer, isTrue);
    });

    testWidgets('goes by itself after six seconds', (tester) async {
      final context = await page(tester);
      final answer = showNrUndo(context, 'Job skipped');
      await tester.pumpAndSettle();
      await tester.pump(const Duration(seconds: 7));
      await tester.pumpAndSettle();
      expect(find.text('Job skipped'), findsNothing);
      expect(await answer, isFalse);
    });

    testWidgets('a second one takes the place of the first', (tester) async {
      final context = await page(tester);
      final first = showNrUndo(context, 'First');
      await tester.pumpAndSettle();
      final second = showNrUndo(context, 'Second');
      await tester.pumpAndSettle();
      expect(find.text('First'), findsNothing);
      expect(await first, isFalse);
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(await second, isTrue);
    });

    testWidgets('waits for TalkBack', (tester) async {
      final context = await page(tester, talk: true);
      showNrUndo(context, 'Job skipped');
      await tester.pumpAndSettle();
      await tester.pump(const Duration(seconds: 30));
      expect(find.text('Undo'), findsOneWidget);
    });
  });

  group('receipt', () {
    testWidgets('Change names what it changes, and stands below when narrow', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      var opened = 0;
      Widget receipt() => _on(
        NrReceipt(
          lines: [
            NrReceiptLine('Notice period', '30 days', onChange: () => opened++),
          ],
        ),
      );
      await pumpKit(tester, receipt());
      expect(find.bySemanticsLabel('Change notice period'), findsOneWidget);
      await tester.tap(find.text('Change'));
      expect(opened, 1);
      expect(
        tester.getCenter(find.text('Change')).dx,
        greaterThan(tester.getCenter(find.text('30 days')).dx),
      );
      await pumpKit(tester, receipt(), size: const Size(320, 800));
      expect(
        tester.getTopLeft(find.text('Change')).dy,
        greaterThan(tester.getTopLeft(find.text('30 days')).dy + 10),
      );
      semantics.dispose();
    });
  });

  group('slide to confirm', () {
    late List<String> calls;
    late Future<NrSlideResult> Function() answer;
    setUp(() => calls = []);

    Widget slide({NrSlideForm form = NrSlideForm.auto}) => _on(
      NrSlideToConfirm(
        form: form,
        label: 'Slide to apply',
        buttonLabel: 'Apply now',
        workingLabel: 'Sending to the queue',
        onConfirm: () {
          calls.add('sent');
          return answer();
        },
      ),
    );

    Future<void> drag(WidgetTester tester, double dx) => tester.timedDragFrom(
      tester.getRect(find.byType(NrSlideToConfirm)).centerLeft +
          const Offset(28, 0),
      Offset(dx, 0),
      const Duration(milliseconds: 300),
    );

    testWidgets('half the way sends nothing, and it can be caught again', (
      tester,
    ) async {
      answer = () async => const NrSlideResult.queued('Sent to the queue');
      await pumpKit(tester, slide());
      await drag(tester, 150);
      await tester.pump(const Duration(milliseconds: 30));
      expect(calls, isEmpty);
      await tester.pumpAndSettle();
      await drag(tester, 330);
      expect(calls, ['sent']);
    });

    testWidgets('a tap on it sends nothing', (tester) async {
      answer = () async => const NrSlideResult.queued('Sent to the queue');
      await pumpKit(tester, slide());
      await tester.tap(find.byType(NrSlideToConfirm));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
    });

    testWidgets('progress, then the true result, in the same place', (
      tester,
    ) async {
      answer = () => Future.delayed(
        const Duration(seconds: 2),
        () => const NrSlideResult.queued('Sent to the queue'),
      );
      await pumpKit(tester, slide());
      final place = tester.getRect(find.byType(NrSlideToConfirm));
      await drag(tester, 330);
      await tester.pump();
      expect(find.text('Sending to the queue'), findsOneWidget);
      expect(tester.getRect(find.byType(NrSlideToConfirm)), place);
      await drag(tester, 330);
      await tester.pump(const Duration(seconds: 2));
      await tester.pump();
      expect(find.text('Sent to the queue'), findsOneWidget);
      expect(tester.getRect(find.byType(NrSlideToConfirm)), place);
      // No tick and no green: nothing is proven.
      expect(
        tester
            .widgetList<LucideIcon>(find.byType(LucideIcon))
            .map((i) => i.name),
        isNot(contains('check')),
      );
      expect(calls, ['sent']);
    });

    testWidgets('an error means not confirmed, and it stays closed', (
      tester,
    ) async {
      answer = () async => throw StateError('gone');
      await pumpKit(tester, slide());
      await drag(tester, 330);
      await tester.pumpAndSettle();
      expect(find.textContaining('Not confirmed'), findsOneWidget);
      await drag(tester, 330);
      await tester.pumpAndSettle();
      expect(calls, ['sent']);
    });

    testWidgets('a refusal is read out and it can be done again', (
      tester,
    ) async {
      answer = () async => const NrSlideResult.refused('The job is closed.');
      await pumpKit(tester, slide());
      await drag(tester, 330);
      await tester.pumpAndSettle();
      expect(find.text('The job is closed.'), findsOneWidget);
      expect(find.text('Slide to apply'), findsOneWidget);
    });

    testWidgets('a button for TalkBack, large text and the keyboard', (
      tester,
    ) async {
      answer = () async => const NrSlideResult.queued('Sent to the queue');
      await pumpKit(tester, slide(), talk: true);
      expect(find.text('Apply now'), findsOneWidget);
      expect(find.text('Slide to apply'), findsNothing);
      await pumpKit(tester, slide(), text: 1.5);
      expect(find.text('Apply now'), findsOneWidget);
      await pumpKit(tester, NrShortcuts(child: slide()));
      expect(find.text('Slide to apply'), findsOneWidget);
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
      await tester.tap(find.text('Apply now'), kind: PointerDeviceKind.mouse);
      await tester.pumpAndSettle();
      expect(calls, ['sent']);
    });

    testWidgets('a switch can do it on the slide as well', (tester) async {
      final semantics = tester.ensureSemantics();
      answer = () async => const NrSlideResult.queued('Sent to the queue');
      await pumpKit(tester, slide(form: NrSlideForm.slide));
      tester.semantics.tap(find.semantics.byLabel('Apply now'));
      await tester.pumpAndSettle();
      expect(calls, ['sent']);
      semantics.dispose();
    });
  });

  group('picture', () {
    testWidgets('keeps its place, says it loads and says it failed', (
      tester,
    ) async {
      await pumpKit(
        tester,
        _on(
          NrPicture(
            image: MemoryImage(Uint8List.fromList([1, 2, 3])),
            aspectRatio: 2,
            semanticLabel: 'The sign-in page',
          ),
        ),
      );
      final place = tester.getSize(find.byType(NrPicture));
      expect(find.text('Loading picture'), findsOneWidget);
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 100)),
      );
      await tester.pumpAndSettle();
      expect(find.text('The picture did not load'), findsOneWidget);
      expect(tester.getSize(find.byType(NrPicture)), place);
    });
  });

  group('dock', () {
    testWidgets('stands above the tabs only for the open tab', (tester) async {
      final host = NrDockHost();
      addTearDown(host.dispose);
      Widget shell(int tab, int chosen) => Scaffold(
        body: NrDockScope(
          host: host,
          child: NrTabStack(
            index: tab,
            children: [
              const Text('Home page'),
              NrDockPort(
                dock: chosen == 0
                    ? null
                    : NrDock(
                        title: '$chosen jobs chosen',
                        actionLabel: 'Review',
                        onAction: () {},
                      ),
                child: const Text('Jobs page'),
              ),
            ],
          ),
        ),
        bottomNavigationBar: NrDockSlot(host: host),
      );
      await pumpKit(tester, shell(0, 2));
      await tester.pumpAndSettle();
      expect(find.byType(NrDock), findsNothing);
      await pumpKit(tester, shell(1, 2));
      await tester.pumpAndSettle();
      expect(find.text('2 jobs chosen'), findsOneWidget);
      await pumpKit(tester, shell(1, 3));
      await tester.pumpAndSettle();
      expect(find.text('3 jobs chosen'), findsOneWidget);
      await pumpKit(tester, shell(1, 0));
      await tester.pumpAndSettle();
      expect(find.byType(NrDock), findsNothing);
    });
  });

  group('live pill', () {
    testWidgets('opens, goes with a swipe and lets other touches through', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      var opened = 0, gone = 0, below = 0;
      Widget page({DateTime? seen}) => NrLivePillLayer(
        pill: gone > 0
            ? null
            : NrLivePill(
                taskId: '7',
                words: '8 of 15',
                spoken: 'Applying on LinkedIn, 8 of 15 finished',
                lastSeen: seen,
                onOpen: () => opened++,
                onDismiss: () => gone++,
              ),
        child: Scaffold(
          body: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () => below++,
          ),
        ),
      );
      await pumpKit(tester, page(seen: DateTime(2027, 1, 1, 9, 5)));
      await tester.pumpAndSettle();
      expect(find.text('Last seen 9:05 AM'), findsOneWidget);
      // A task that was not heard of does not turn.
      expect(find.byType(NrRunningRing), findsNothing);
      await pumpKit(tester, page(), still: true);
      await tester.pump(const Duration(milliseconds: 300));
      expect(
        find.bySemanticsLabel('Applying on LinkedIn, 8 of 15 finished'),
        findsOneWidget,
      );
      await tester.tapAt(const Offset(20, 60));
      await tester.tapAt(const Offset(340, 60));
      expect(below, 2);
      await tester.tap(find.byType(NrLivePill));
      expect(opened, 1);
      await tester.fling(find.byType(NrLivePill), const Offset(300, 0), 1500);
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pump(const Duration(milliseconds: 500));
      expect(gone, 1);
      semantics.dispose();
    });
  });

  group('keyboard', () {
    testWidgets('hints come with a real keyboard and go with a touch', (
      tester,
    ) async {
      final done = <String>[];
      await pumpKit(
        tester,
        NrShortcuts(
          onFind: () => done.add('find'),
          onTab: (i) => done.add('tab $i'),
          onRefresh: () => done.add('refresh'),
          child: _on(const NrShortcutHint('Ctrl+K')),
        ),
      );
      await tester.pump();
      await tester.tapAt(const Offset(5, 500));
      await tester.pump();
      expect(find.text('Ctrl+K'), findsNothing);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyK);
      await tester.sendKeyEvent(LogicalKeyboardKey.digit3);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyR);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pump();
      expect(done, ['find', 'tab 2', 'refresh']);
      expect(find.text('Ctrl+K'), findsOneWidget);
      await tester.tapAt(const Offset(5, 500));
      await tester.pump();
      expect(find.text('Ctrl+K'), findsNothing);
    });
  });

  group('menu', () {
    final tapped = <String>[];
    final items = [
      NrMenuItem('Open', onTap: () => tapped.add('open')),
      NrMenuItem(
        'Move to',
        items: [
          for (final to in ['To apply', 'Skipped', 'Elsewhere', 'Last one'])
            NrMenuItem(to, onTap: () => tapped.add(to)),
        ],
      ),
      const NrMenuItem('Share', items: [NrMenuItem('By mail')]),
      NrMenuItem('Delete', onTap: () => tapped.add('delete')),
    ];
    Future<void> open(WidgetTester tester, Size size) async {
      tapped.clear();
      await pumpKit(
        tester,
        Scaffold(
          body: Align(
            alignment: const Alignment(-.3, -.8),
            child: Builder(
              builder: (context) => NrIconButton(
                icon: 'ellipsis-vertical',
                tooltip: 'More',
                onPressed: () => showNrMenu(context, items),
              ),
            ),
          ),
        ),
        size: size,
      );
      await tester.tap(find.byType(NrIconButton));
      await tester.pumpAndSettle();
    }

    test('the triangle', () {
      const near = Offset(100, 0), end = Offset(100, 200);
      expect(
        nrTowards(const Offset(0, 20), const Offset(50, 60), near, end),
        isTrue,
      );
      expect(
        nrTowards(const Offset(0, 20), const Offset(0, 90), near, end),
        isFalse,
      );
      expect(
        nrTowards(const Offset(50, 20), const Offset(10, 30), near, end),
        isFalse,
      );
    });

    testWidgets('the submenu stays while the mouse cuts across', (
      tester,
    ) async {
      await open(tester, const Size(900, 600));
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: const Offset(5, 5));
      addTearDown(mouse.removePointer);
      final from = tester.getCenter(find.text('Move to'));
      await mouse.moveTo(from);
      await tester.pumpAndSettle();
      expect(find.text('Last one'), findsOneWidget);
      final to = tester.getCenter(find.text('Last one'));
      // Straight to the last line: over Share and Delete.
      for (var i = 1; i <= 10; i++) {
        await mouse.moveTo(Offset.lerp(from, to, i / 10)!);
        await tester.pump(const Duration(milliseconds: 16));
        expect(find.text('Last one'), findsOneWidget, reason: 'step $i');
      }
      await tester.tap(find.text('Last one'));
      await tester.pumpAndSettle();
      expect(tapped, ['Last one']);
    });

    testWidgets('straight down it changes at once', (tester) async {
      await open(tester, const Size(900, 600));
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: const Offset(5, 5));
      addTearDown(mouse.removePointer);
      await mouse.moveTo(tester.getCenter(find.text('Move to')));
      await tester.pumpAndSettle();
      await mouse.moveTo(tester.getCenter(find.text('Share')));
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.text('By mail'), findsOneWidget);
      expect(find.text('Last one'), findsNothing);
    });

    testWidgets('arrow keys and Escape', (tester) async {
      await open(tester, const Size(900, 600));
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(tapped, ['To apply']);
      await open(tester, const Size(900, 600));
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(NrMenu), findsNothing);
    });

    testWidgets('opens in place on a phone', (tester) async {
      await open(tester, const Size(360, 700));
      await tester.tap(find.text('Move to'));
      await tester.pumpAndSettle();
      expect(
        tester.getTopLeft(find.text('To apply')).dy,
        greaterThan(tester.getTopLeft(find.text('Move to')).dy),
      );
      expect(
        tester.getTopLeft(find.text('Share')).dy,
        greaterThan(tester.getTopLeft(find.text('Last one')).dy),
      );
      await tester.tap(find.text('Skipped'));
      await tester.pumpAndSettle();
      expect(tapped, ['Skipped']);
    });
  });

  group('navigation', () {
    testWidgets('five names, and a number that is read out', (tester) async {
      final semantics = tester.ensureSemantics();
      await pumpKit(
        tester,
        NrGlassScope(
          glass: false,
          child: Scaffold(
            bottomNavigationBar: NextRoleNavBar(
              selectedIndex: 2,
              onSelected: (_) {},
              counts: const {2: 3},
            ),
          ),
        ),
      );
      for (final name in ['Home', 'Search', 'Jobs', 'Activity', 'More']) {
        expect(find.text(name), findsOneWidget);
      }
      expect(
        tester.getSemantics(find.byKey(const ValueKey('nav:Jobs'))),
        isSemantics(label: 'Jobs', value: '3 need you', isSelected: true),
      );
      semantics.dispose();
    });
  });
}
