import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';

import 'kit_harness.dart';
import 'kit_page.dart';

/// Renders every shared part. To look at the pictures:
/// `flutter test test/kit/kit_pictures_test.dart --dart-define=KIT_PICTURES=<folder>`
void main() {
  setUpAll(loadKitFont);

  const looks = [
    (NrPalette.blue, Brightness.light, 'blue-light'),
    (NrPalette.blue, Brightness.dark, 'blue-dark'),
    (NrPalette.plum, Brightness.light, 'plum-light'),
    (NrPalette.plum, Brightness.dark, 'plum-dark'),
  ];

  for (final (palette, brightness, look) in looks) {
    for (final MapEntry(key: name, value: page) in kitPages.entries) {
      testWidgets('$name in $look', (tester) async {
        await pumpKit(
          tester,
          Builder(builder: page),
          palette: palette,
          brightness: brightness,
          size: name == 'home' ? const Size(360, 800) : const Size(360, 1180),
        );
        await tester.pump(const Duration(milliseconds: 400));
        for (final result in [
          'Sent to the queue',
          'Applied at 9:41',
          'Not confirmed. Check before you try again.',
          'The job is closed. Nothing was sent.',
        ]) {
          final slide = find.byKey(ValueKey(result));
          if (slide.evaluate().isEmpty) continue;
          await tester.timedDragFrom(
            tester.getRect(slide).centerLeft + const Offset(28, 0),
            const Offset(330, 0),
            const Duration(milliseconds: 200),
          );
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 400));
        }
        expect(tester.takeException(), isNull);
        await kitShot(tester, '$name-$look');
      });

      testWidgets('$name at 320 dp and 200 % text in $look', (tester) async {
        await pumpKit(
          tester,
          Builder(builder: page),
          palette: palette,
          brightness: brightness,
          size: const Size(320, 1600),
          text: 2,
          still: true,
        );
        await tester.pump(const Duration(milliseconds: 400));
        expect(tester.takeException(), isNull);
        if (palette == NrPalette.blue && brightness == Brightness.light) {
          await kitShot(tester, '$name-large');
        }
      });
    }

    testWidgets('sheet over a page in $look', (tester) async {
      // Real shadows, as on the phone.
      debugDisableShadows = false;
      await pumpKit(
        tester,
        Builder(builder: kitPages['home']!),
        palette: palette,
        brightness: brightness,
      );
      showNrSheet<void>(
        tester.element(find.byType(NrPage)),
        builder: (context) => kitSheet(context),
      );
      await tester.pump();
      for (var i = 0; i < 20; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(tester.takeException(), isNull);
      await tester.pump();
      await kitShot(tester, 'sheet-$look');
      debugDisableShadows = true;
    });

    testWidgets('menu in $look', (tester) async {
      await pumpKit(
        tester,
        Scaffold(
          body: Align(
            alignment: const Alignment(-.2, -.8),
            child: Builder(
              builder: (context) => NrIconButton(
                icon: 'ellipsis-vertical',
                tooltip: 'More',
                onPressed: () => showNrMenu(context, kitMenu),
              ),
            ),
          ),
        ),
        palette: palette,
        brightness: brightness,
        size: const Size(900, 500),
      );
      await tester.tap(find.byType(NrIconButton));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Move to'));
      await tester.pumpAndSettle();
      await kitShot(tester, 'menu-$look');
    });

    testWidgets('undo and live pill in $look', (tester) async {
      await pumpKit(
        tester,
        kitShell(
          pill: NrLivePill(
            taskId: '7',
            words: '8 of 15',
            spoken: 'Applying on LinkedIn, 8 of 15 finished',
            onOpen: () {},
            onDismiss: () {},
          ),
          child: NrPage(
            header: const NrHeader(title: 'Jobs'),
            children: const [NrHeadline('128 jobs match your profile')],
          ),
        ),
        palette: palette,
        brightness: brightness,
      );
      showNrUndo(tester.element(find.byType(NrPage)), 'Job skipped');
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      await kitShot(tester, 'undo-$look');
      await tester.pumpWidget(const SizedBox());
    });
  }
}
