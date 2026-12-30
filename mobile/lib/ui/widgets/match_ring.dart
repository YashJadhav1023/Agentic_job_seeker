import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme.dart';
import 'nextrole.dart';

/// Match score as a bare figure for a list row; heavier when it is worth
/// opening first. A score is a guide, so it never borrows green or red.
class MatchPercent extends StatelessWidget {
  const MatchPercent({super.key, required this.score});
  final num score;

  @override
  Widget build(BuildContext context) {
    final value = score.clamp(0, 100).round();
    return Semantics(
      label: 'Match score $value percent',
      excludeSemantics: true,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minWidth: 48),
        child: Text(
          '$value%',
          maxLines: 1,
          textAlign: TextAlign.center,
          style: nrText(
            context,
            size: 15,
            weight: value >= 50 ? FontWeight.w800 : FontWeight.w600,
            height: 1.3,
            color: value >= 70
                ? AppTheme.primaryTextOf(context)
                : value >= 50
                ? AppTheme.textOf(context)
                : AppTheme.textMutedOf(context),
          ).copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
        ),
      ),
    );
  }
}

/// Circular match score: cobalt from 50, quiet grey below, `NN%` inside.
class MatchRing extends StatelessWidget {
  const MatchRing({super.key, required this.score, this.size = 44});
  final num score;
  final double size;

  @override
  Widget build(BuildContext context) {
    final clamped = score.clamp(0, 100).toDouble();
    final ringColor = clamped >= 50
        ? AppTheme.primaryOf(context)
        : AppTheme.textMutedOf(context);
    return Semantics(
      label: 'Match score ${clamped.round()} percent',
      excludeSemantics: true,
      child: SizedBox(
        width: size,
        height: size,
        child: CustomPaint(
          painter: _RingPainter(
            progress: clamped / 100,
            color: ringColor,
            track: AppTheme.softOf(context),
            stroke: 4.2 * size / 44,
          ),
          child: Center(
            child: Text(
              '${clamped.round()}%',
              maxLines: 1,
              textScaler: TextScaler.noScaling,
              style: TextStyle(
                fontFamily: AppTheme.fontFamily,
                fontSize: 12 * size / 44,
                fontWeight: FontWeight.w800,
                color: AppTheme.textOf(context),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter({
    required this.progress,
    required this.color,
    required this.track,
    required this.stroke,
  });
  final double progress;
  final Color color;
  final Color track;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    // r = 18 on the 44 grid, like the SVG.
    final radius = size.width * 18 / 44;
    final center = size.center(Offset.zero);
    final base = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..color = track;
    canvas.drawCircle(center, radius, base);
    if (progress <= 0) return;
    canvas.drawArc(
      Rect.fromCircle(center: center, radius: radius),
      -math.pi / 2,
      2 * math.pi * progress,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..strokeCap = StrokeCap.round
        ..color = color,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.progress != progress ||
      old.color != color ||
      old.track != track ||
      old.stroke != stroke;
}
