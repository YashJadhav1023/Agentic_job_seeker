import 'dart:math' as math;

import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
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
    expect(labelColor('Finished'), AppTheme.secondaryLight);
    expect(labelColor('high'), AppTheme.secondaryLight);
    expect(labelColor('Submitted'), AppTheme.successLight);
    expect(labelColor('Failed'), AppTheme.errorLight);
    expect(labelColor('preview'), AppTheme.warningLight);
  });
}
