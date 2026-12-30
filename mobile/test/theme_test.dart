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
  test('slate and blue theme maintains readable foreground contrast', () {
    final theme = AppTheme.darkTheme;
    final scheme = theme.colorScheme;
    expect(theme.scaffoldBackgroundColor, AppTheme.background);
    expect(scheme.brightness, Brightness.dark);
    for (final surface in [
      AppTheme.background,
      AppTheme.surface,
      AppTheme.card,
      AppTheme.cardElevated,
    ]) {
      for (final foreground in [
        AppTheme.textPrimary,
        AppTheme.textSecondary,
        AppTheme.textMuted,
        AppTheme.primaryLight,
      ]) {
        expect(contrast(foreground, surface), greaterThanOrEqualTo(4.5));
      }
    }
    expect(
      contrast(scheme.onPrimary, scheme.primary),
      greaterThanOrEqualTo(4.5),
    );
    expect(contrast(Colors.white, AppTheme.primary), greaterThanOrEqualTo(4.5));
    expect(
      contrast(scheme.onSecondaryContainer, scheme.secondaryContainer),
      greaterThanOrEqualTo(4.5),
    );
    expect(
      contrast(AppTheme.successLight, AppTheme.successContainer),
      greaterThanOrEqualTo(4.5),
    );
    expect(
      contrast(AppTheme.warningLight, AppTheme.warningContainer),
      greaterThanOrEqualTo(4.5),
    );
    expect(
      contrast(AppTheme.errorLight, AppTheme.errorContainer),
      greaterThanOrEqualTo(4.5),
    );
  });

  testWidgets('text and needs-you colours stay readable in both themes', (
    tester,
  ) async {
    for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
      late BuildContext c;
      await tester.pumpWidget(
        Theme(
          data: theme,
          child: Builder(
            builder: (context) {
              c = context;
              return const SizedBox();
            },
          ),
        ),
      );
      final grounds = [
        AppTheme.bgOf(c),
        AppTheme.surfaceOf(c),
        AppTheme.softOf(c),
      ];
      for (final ground in grounds) {
        for (final ink in [
          AppTheme.textOf(c),
          AppTheme.textSecondaryOf(c),
          AppTheme.textMutedOf(c),
          AppTheme.primaryTextOf(c),
          AppTheme.successOf(c),
          AppTheme.warnOf(c),
          AppTheme.errorOf(c),
        ]) {
          expect(contrast(ink, ground), greaterThanOrEqualTo(4.5));
        }
        expect(
          contrast(AppTheme.fieldBorderOf(c), ground),
          greaterThanOrEqualTo(3),
        );
      }
      for (final tone in NrTone.values) {
        final (fill, ink) = nrToneColors(c, tone);
        expect(contrast(ink, fill), greaterThanOrEqualTo(4.5));
        // Body text also sits on these fills.
        expect(
          contrast(AppTheme.textSecondaryOf(c), fill),
          greaterThanOrEqualTo(4.5),
        );
      }
    }
    expect(
      contrast(AppTheme.onNeedsYou, AppTheme.needsYou),
      greaterThanOrEqualTo(7),
    );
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
            ],
          ),
        ),
      ),
    );
    Color? labelColor(String label) =>
        tester.widget<Text>(find.text(label)).style?.color;
    expect(labelColor('Done'), AppTheme.secondaryLight);
    expect(labelColor('high'), AppTheme.secondaryLight);
    expect(labelColor('Submitted'), AppTheme.successLight);
    expect(labelColor('Failed'), AppTheme.errorLight);
    expect(labelColor('preview'), AppTheme.warningLight);
  });
}
