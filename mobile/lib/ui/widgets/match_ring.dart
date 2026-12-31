import 'package:flutter/material.dart';

import '../theme.dart';
import 'nextrole.dart';

/// Match score of a job row, in a column of its own at the left: 48 wide, 64
/// with large text. A score is a guide, so it never borrows green or red.
class MatchPercent extends StatelessWidget {
  const MatchPercent({super.key, required this.score});
  final num score;

  static Color colorFor(BuildContext context, num score) => score >= 70
      ? AppTheme.primaryTextOf(context)
      : score >= 50
      ? AppTheme.textOf(context)
      : AppTheme.textSecondaryOf(context);

  @override
  Widget build(BuildContext context) {
    final value = score.clamp(0, 100).round();
    return Semantics(
      label: '$value% match',
      excludeSemantics: true,
      child: ConstrainedBox(
        constraints: BoxConstraints(minWidth: nrLargeText(context) ? s64 : s48),
        child: Text(
          '$value%',
          maxLines: 1,
          textAlign: TextAlign.center,
          style: nrType(
            context,
            NrType.title,
            color: colorFor(context, value),
          ).copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
        ),
      ),
    );
  }
}
