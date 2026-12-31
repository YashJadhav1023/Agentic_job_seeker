import 'dart:math' as math;

import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

double contrast(Color a, Color b) {
  final x = a.computeLuminance();
  final y = b.computeLuminance();
  return (math.max(x, y) + 0.05) / (math.min(x, y) + 0.05);
}

void main() {
  final all = {
    for (final palette in NrPalette.values)
      for (final brightness in Brightness.values)
        '${palette.label} ${brightness.name}': (palette, brightness),
  };

  all.forEach((name, theme) {
    final (palette, brightness) = theme;
    final c = NrColors.forTheme(palette, brightness);

    test('$name: every text colour is readable where it is used', () {
      final data = AppTheme.themeFor(palette, brightness);
      final scheme = data.colorScheme;
      expect(scheme.brightness, brightness);
      expect(data.scaffoldBackgroundColor, c.ground);
      void readable(String what, Color ink, Color fill, [double least = 4.5]) =>
          expect(
            contrast(ink, fill),
            greaterThanOrEqualTo(least),
            reason: what,
          );
      for (final ground in [c.ground, c.card, c.soft]) {
        for (final ink in [
          c.text,
          c.text2,
          c.link,
          c.confirmed,
          c.needsYouText,
          c.failed,
        ]) {
          readable('$ink on $ground', ink, ground);
        }
        readable('control edge', c.controlEdge, ground, 3);
        readable('chosen edge', c.selectedEdge, ground, 3);
      }
      readable('main button', c.onButton, c.button);
      readable('scheme button', scheme.onPrimary, scheme.primary);
      readable(
        'secondary container',
        scheme.onSecondaryContainer,
        scheme.secondaryContainer,
      );
      readable('error', scheme.onError, scheme.error);
      readable('open tab', c.link, c.selected);
      readable('text on chosen', c.text, c.selected);
      readable('needs-you button', c.needsYouOn, c.needsYouFill, 7);
      readable('needs-you block', c.needsYouText, c.needsYouSoft);
      readable('needs-you block text', c.text, c.needsYouSoft);
      readable('failed block', c.failed, c.failedSoft);
      readable('confirmed block', c.confirmed, c.confirmedSoft);
      readable(
        'snack bar action',
        scheme.inversePrimary,
        scheme.inverseSurface,
      );
      readable(
        'snack bar text',
        scheme.onInverseSurface,
        scheme.inverseSurface,
      );
      for (final (fill, ink) in [
        (c.tint1, c.onTint1),
        (c.tint2, c.onTint2),
        (c.tint3, c.onTint3),
        (c.tint4, c.onTint4),
      ]) {
        readable('icon tile', ink, fill);
      }
      // Glass over the worst thing that can pass under it.
      for (final below in [Colors.black, Colors.white]) {
        for (final tint in [c.glassBar, c.glassSheet]) {
          readable(
            'text on glass over $below',
            c.text,
            Color.alphaBlend(c.glassTint.withValues(alpha: tint), below),
          );
        }
      }
    });
  });

  test('a component uses only the four text sizes', () {
    final text = AppTheme.lightTheme.textTheme;
    final sizes = {for (final type in NrType.values) type.size};
    expect(sizes, {28, 20, 16, 13});
    for (final style in [
      text.displayLarge,
      text.displayMedium,
      text.displaySmall,
      text.headlineLarge,
      text.headlineMedium,
      text.headlineSmall,
      text.titleLarge,
      text.titleMedium,
      text.titleSmall,
      text.bodyLarge,
      text.bodyMedium,
      text.bodySmall,
      text.labelLarge,
      text.labelMedium,
      text.labelSmall,
    ]) {
      expect(sizes, contains(style!.fontSize));
    }
  });

  testWidgets('every tone stays readable on its own fill', (tester) async {
    for (final (palette, brightness) in all.values) {
      late BuildContext c;
      await tester.pumpWidget(
        Theme(
          data: AppTheme.themeFor(palette, brightness),
          child: Builder(
            builder: (context) {
              c = context;
              return const SizedBox();
            },
          ),
        ),
      );
      for (final tone in NrTone.values) {
        final (fill, ink) = nrToneColors(c, tone);
        expect(contrast(ink, fill), greaterThanOrEqualTo(4.5));
        // Body text also sits on these fills.
        expect(contrast(AppTheme.textOf(c), fill), greaterThanOrEqualTo(4.5));
      }
    }
  });

  testWidgets('green is reserved for actual positive outcome badges', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme,
        home: const Scaffold(
          body: Column(
            children: [
              StatusChip('ok'),
              StatusChip('high'),
              StatusChip('applied'),
              StatusChip('failed'),
              StatusChip('preview'),
              StatusChip('previewed'),
              StatusChip('form_unconfirmed'),
            ],
          ),
        ),
      ),
    );
    const c = NrColors.morningBlueDark;
    Color? labelColor(String label) =>
        tester.widget<Text>(find.text(label)).style?.color;
    expect(labelColor('Done'), c.text2);
    expect(labelColor('high'), c.text2);
    expect(labelColor('Applied'), c.confirmed);
    expect(labelColor('Failed'), c.failed);
    // Practice is not something the owner has to do, and never a success.
    expect(labelColor('preview'), c.text2);
    expect(labelColor('Practice, not sent'), c.text2);
    expect(labelColor('Check if sent'), c.needsYouText);
  });
}
