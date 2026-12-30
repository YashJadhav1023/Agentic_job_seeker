import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nr_kit.dart';

export '../theme.dart' show NrColors, NrPalette, NrType;
export 'nr_ambient.dart' show NrLight;
export 'nr_kit.dart';

/// Side margin of every screen.
const nrGutter = s16;

/// Space between two blocks of a page. A pair, such as two tiles, uses [s8].
const nrBlockGap = s16;

/// One of the four text sizes. [strong] is the 600 weight of `text` and
/// `small`; `display` and `title` are always bold.
TextStyle nrType(
  BuildContext context,
  NrType type, {
  bool strong = false,
  Color? color,
}) => type.style(strong: strong, color: color ?? NrColors.of(context).text);

/// What an icon tile is about.
enum NrTint {
  /// Settings, sending and anything that is off.
  neutral,

  /// Jobs, search and applying.
  jobs,

  /// Emails and people.
  people,

  /// Times and automatic mode.
  times,

  /// Profile, resume and saved answers.
  profile,
  failed,
  needsYou,
}

(Color fill, Color ink) nrTintColors(BuildContext context, NrTint tint) {
  final c = NrColors.of(context);
  return switch (tint) {
    NrTint.neutral => (c.soft, c.text2),
    NrTint.jobs => (c.tint1, c.onTint1),
    NrTint.people => (c.tint2, c.onTint2),
    NrTint.times => (c.tint3, c.onTint3),
    NrTint.profile => (c.tint4, c.onTint4),
    NrTint.failed => (c.failedSoft, c.failed),
    NrTint.needsYou => (c.needsYouSoft, c.needsYouText),
  };
}

/// One solid object to read or to tap: `card` fill, hairline edge, corner 16.
/// Never put one inside another. For stacked rows use [NrGroup].
class NrCard extends StatelessWidget {
  const NrCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(s16),
    this.onTap,
    this.color,
    this.borderColor,
    this.semanticLabel,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;

  /// Fill of a block that is not neutral, such as `failedSoft`. It then has no
  /// edge line of its own.
  final Color? color;
  final Color? borderColor;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final shape = BorderRadius.circular(AppTheme.radiusObject);
    final card = Container(
      decoration: AppTheme.cardDecoration(
        context,
        color: color,
        edge: borderColor ?? color,
      ),
      child: ClipRRect(
        borderRadius: shape,
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            borderRadius: shape,
            onTap: onTap,
            child: Padding(padding: padding, child: child),
          ),
        ),
      ),
    );
    if (semanticLabel == null) return card;
    return Semantics(label: semanticLabel, button: onTap != null, child: card);
  }
}

/// Icon in its 40 square.
class NrIconTile extends StatelessWidget {
  const NrIconTile(
    this.icon, {
    super.key,
    this.tint = NrTint.neutral,
    this.bare = false,
    this.background,
    this.foreground,
    this.size = 40,
    this.iconSize = s24,
    this.radius = AppTheme.radiusTile,
  });

  final String icon;
  final NrTint tint;

  /// Only the icon, still 40 wide: for a plain fact such as "Nothing needs
  /// you" or "Server connected".
  final bool bare;

  /// Replace the colours of [tint].
  final Color? background;
  final Color? foreground;
  final double size;
  final double iconSize;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final (fill, ink) = nrTintColors(context, tint);
    return Container(
      width: size,
      height: size,
      decoration: bare
          ? null
          : BoxDecoration(
              color: background ?? fill,
              borderRadius: BorderRadius.circular(radius),
            ),
      alignment: Alignment.center,
      child: LucideIcon(icon, size: iconSize, color: foreground ?? ink),
    );
  }
}

/// The app mark in the colour of the theme. Drawn, so nothing has to load.
class NrBrandMark extends StatelessWidget {
  const NrBrandMark({super.key});

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return CustomPaint(
      size: const Size.square(40),
      painter: _MarkPainter(c.button, c.onButton),
    );
  }
}

class _MarkPainter extends CustomPainter {
  const _MarkPainter(this.fill, this.ink);
  final Color fill;
  final Color ink;

  @override
  void paint(Canvas canvas, Size size) {
    canvas
      ..drawRRect(
        RRect.fromRectAndRadius(
          Offset.zero & size,
          const Radius.circular(AppTheme.radiusTile),
        ),
        Paint()..color = fill,
      )
      // The path is drawn on a 38 grid.
      ..scale(size.width / 38)
      ..drawPath(
        Path()
          ..moveTo(10, 26)
          ..lineTo(10, 13)
          ..lineTo(23, 26)
          ..lineTo(23, 16)
          ..moveTo(18, 15)
          ..lineTo(23, 10)
          ..lineTo(28, 15),
        Paint()
          ..color = ink
          ..strokeWidth = 3.1
          ..style = PaintingStyle.stroke
          ..strokeJoin = StrokeJoin.round
          ..strokeCap = StrokeCap.round,
      );
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.fill != fill || old.ink != ink;
}

/// Switch: 48 x 32 inside a 48 touch area.
class NrSwitch extends StatelessWidget {
  const NrSwitch({
    super.key,
    required this.value,
    required this.onChanged,
    this.semanticLabel,
  });

  final bool value;
  final ValueChanged<bool>? onChanged;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final disabled = onChanged == null;
    final motion = nrMotion(context, 180);
    return Semantics(
      toggled: value,
      enabled: !disabled,
      label: semanticLabel,
      button: true,
      child: Opacity(
        opacity: disabled ? 0.55 : 1,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: disabled
              ? null
              : () {
                  HapticFeedback.selectionClick();
                  onChanged!(!value);
                },
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: s8),
            child: AnimatedContainer(
              duration: motion,
              width: s48,
              height: s32,
              padding: const EdgeInsets.all(s4),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(s16),
                color: value ? c.button : c.controlEdge,
              ),
              child: AnimatedAlign(
                duration: motion,
                curve: Curves.easeOut,
                alignment: value ? Alignment.centerRight : Alignment.centerLeft,
                child: Container(
                  width: s24,
                  height: s24,
                  decoration: BoxDecoration(
                    color: value ? c.onButton : c.card,
                    shape: BoxShape.circle,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The box of a row that can be selected. The row itself is the target and
/// says whether it is selected.
class NrCheck extends StatelessWidget {
  const NrCheck({super.key, required this.value});
  final bool value;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return ExcludeSemantics(
      child: Container(
        width: s24,
        height: s24,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: value ? c.button : c.card,
          borderRadius: BorderRadius.circular(AppTheme.radiusTile),
          border: Border.all(color: value ? c.button : c.controlEdge, width: 2),
        ),
        child: value ? LucideIcon('check', size: s16, color: c.onButton) : null,
      ),
    );
  }
}

/// Section heading without its own block; [NrSection] brings one.
class NrSectionTitle extends StatelessWidget {
  const NrSectionTitle(this.title, {super.key, this.trailing});
  final String title;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: Semantics(
          header: true,
          child: Text(
            title,
            style: nrType(
              context,
              NrType.text,
              strong: true,
              color: NrColors.of(context).text2,
            ),
          ),
        ),
      ),
      ?trailing,
    ],
  );
}

/// Progress bar, 8 high.
class NrProgressBar extends StatelessWidget {
  const NrProgressBar({super.key, required this.value, this.colors = const []});
  final double value;

  /// The last one is used. Leave it out for the colour of the theme.
  final List<Color> colors;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(s4),
    child: Container(
      height: s8,
      color: AppTheme.softOf(context),
      alignment: Alignment.centerLeft,
      child: FractionallySizedBox(
        widthFactor: value.clamp(0.0, 1.0),
        heightFactor: 1,
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(s4),
            color: colors.isEmpty ? AppTheme.primaryOf(context) : colors.last,
          ),
        ),
      ),
    ),
  );
}

/// Outlined form field, 56 high. For search use [NrSearchField].
InputDecoration nrInputDecoration(
  BuildContext context, {
  String? hintText,
  Widget? prefixIcon,
  Widget? suffixIcon,
  Color? fillColor,
}) => InputDecoration(
  hintText: hintText,
  fillColor: fillColor,
  prefixIcon: prefixIcon,
  suffixIcon: suffixIcon,
).applyDefaults(Theme.of(context).inputDecorationTheme);
