import 'package:flutter/material.dart';

import '../theme.dart';

/// Compact circular match score indicator for NextRole job cards.
class MatchRing extends StatelessWidget {
  const MatchRing({super.key, required this.score, this.size = 44});
  final num score;
  final double size;

  @override
  Widget build(BuildContext context) {
    final clamped = score.clamp(0, 100).toDouble();
    final progress = clamped / 100.0;
    final dark = Theme.of(context).brightness == Brightness.dark;
    final ringColor = clamped >= 75
        ? (dark ? AppTheme.nextRoleSky : AppTheme.nextRoleBlue)
        : (clamped >= 45
              ? (dark ? AppTheme.warning : const Color(0xFFB45309))
              : (dark ? AppTheme.textMuted : AppTheme.lightTextMuted));
    final trackColor = dark
        ? AppTheme.cardElevated
        : const Color(0xFFE5EBF3);
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          SizedBox(
            width: size,
            height: size,
            child: CircularProgressIndicator(
              value: progress,
              strokeWidth: 3.5,
              backgroundColor: trackColor,
              valueColor: AlwaysStoppedAnimation<Color>(ringColor),
            ),
          ),
          Text(
            '${clamped.round()}',
            style: Theme.of(context).textTheme.labelMedium?.copyWith(
              fontWeight: FontWeight.w700,
              color: ringColor,
            ),
          ),
        ],
      ),
    );
  }
}
