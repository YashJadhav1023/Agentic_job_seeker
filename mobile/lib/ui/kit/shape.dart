import 'dart:math' as math;

import 'package:flutter/material.dart';

/// The corners of the app.
abstract final class NrRadius {
  /// Icon tiles and check boxes.
  static const tile = 8.0;

  /// Answers, fields and tabs.
  static const control = 12.0;

  /// Cards and groups.
  static const card = 16.0;

  /// Top of a sheet and bottom of the panel.
  static const sheet = 24.0;

  /// Corner of something that lies [padding] inside a corner of [outer], so
  /// that both follow the same centre. At least [least]: a part far inside is
  /// no longer seen as nested.
  static double inside(double outer, double padding, {double least = 4}) =>
      math.max(least, outer - padding);
}

/// The one continuous corner of the app. Everything with corners uses it;
/// round ends (buttons, chips) are a `StadiumBorder`.
RoundedSuperellipseBorder nrShape(
  double radius, {
  BorderSide side = BorderSide.none,
}) => RoundedSuperellipseBorder(
  borderRadius: BorderRadius.circular(radius),
  side: side,
);

/// Only the two corners at the bottom, for the panel, or at the top, for a
/// sheet.
RoundedSuperellipseBorder nrShapeOf(
  BorderRadius radius, {
  BorderSide side = BorderSide.none,
}) => RoundedSuperellipseBorder(borderRadius: radius, side: side);

/// Cuts [child] with the continuous corner.
class NrClip extends StatelessWidget {
  const NrClip({super.key, this.radius = NrRadius.card, required this.child});
  final double radius;
  final Widget child;

  @override
  Widget build(BuildContext context) => ClipRSuperellipse(
    borderRadius: BorderRadius.circular(radius),
    child: child,
  );
}
