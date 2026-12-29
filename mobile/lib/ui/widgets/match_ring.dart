import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme.dart';

/// Circular match score (the HTML `matchRing`): 44px, 4.2 stroke on the soft
/// surface track, green from 95 and sky below, `NN%` in the text colour.
class MatchRing extends StatelessWidget {
  const MatchRing({super.key, required this.score, this.size = 44});
  final num score;
  final double size;

  @override
  Widget build(BuildContext context) {
    final clamped = score.clamp(0, 100).toDouble();
    final ringColor = clamped >= 80
        ? AppTheme.successOf(context)
        : clamped >= 60
        ? AppTheme.primaryOf(context)
        : AppTheme.warnOf(context);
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
                fontSize: 10.5 * size / 44,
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
