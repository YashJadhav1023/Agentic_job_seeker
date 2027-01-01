import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../kit/skeleton.dart';
import '../theme.dart';
import 'lucide_icon.dart';
import 'nr_kit.dart';

export '../kit/kit.dart';
export '../theme.dart'
    show
        NrColors,
        NrDigits,
        NrMotion,
        NrPalette,
        NrRadius,
        NrSpring,
        NrTiming,
        NrType,
        nrEqualDigits,
        nrShape,
        nrStill,
        NrClip;
export 'nr_ambient.dart' show NrLight;
export 'nr_kit.dart';

/// Side margin of every screen.
const nrGutter = s16;

/// Space between two cards of a page. Two groups have [s24], two answers [s8].
const nrBlockGap = s12;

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
/// A part that lies in its corner takes `NrRadius.inside(NrRadius.card, pad)`.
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
    final shape = nrShape(NrRadius.card);
    final card = Container(
      decoration: AppTheme.cardDecoration(
        context,
        color: color,
        edge: borderColor ?? color,
      ),
      child: NrClip(
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            customBorder: shape,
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
          : ShapeDecoration(color: background ?? fill, shape: nrShape(radius)),
      alignment: Alignment.center,
      child: LucideIcon(icon, size: iconSize, color: foreground ?? ink),
    );
  }
}

/// The app mark in the colour of the theme. Drawn, so nothing has to load.
class NrBrandMark extends StatelessWidget {
  const NrBrandMark({super.key, this.size = 40});
  final double size;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return CustomPaint(
      size: Size.square(size),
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
      ..drawPath(
        nrShape(NrRadius.tile).getOuterPath(Offset.zero & size),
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

/// Switch: 52 x 32 inside a 52 x 48 touch area. Off is an outline, on is filled,
/// so the state does not hang on the colour alone.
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
    return Semantics(
      toggled: value,
      enabled: !disabled,
      label: semanticLabel,
      button: true,
      child: Opacity(
        opacity: disabled ? .55 : 1,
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
            child: NrBone(
              child: TweenAnimationBuilder<double>(
                tween: Tween(end: value ? 1 : 0),
                duration: NrMotion.toggle.of(context),
                curve: NrMotion.toggle.curve,
                builder: (context, v, _) => CustomPaint(
                  size: const Size(52, s32),
                  painter: _SwitchPainter(
                    v,
                    c,
                    Directionality.of(context) == TextDirection.rtl,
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

class _SwitchPainter extends CustomPainter {
  const _SwitchPainter(this.v, this.c, this.flip);
  final double v;
  final NrColors c;
  final bool flip;

  @override
  void paint(Canvas canvas, Size size) {
    if (flip) {
      canvas
        ..translate(size.width, 0)
        ..scale(-1, 1);
    }
    final track = RRect.fromRectAndRadius(
      Offset.zero & size,
      const Radius.circular(s16),
    );
    canvas
      ..drawRRect(track, Paint()..color = Color.lerp(c.card, c.button, v)!)
      ..drawRRect(
        track.deflate(1),
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2
          ..color = Color.lerp(c.controlEdge, c.button, v)!,
      )
      ..drawCircle(
        Offset(s16 + (size.width - s32) * v, s16),
        8 + 4 * v,
        Paint()..color = Color.lerp(c.controlEdge, c.onButton, v)!,
      );
  }

  @override
  bool shouldRepaint(_SwitchPainter old) =>
      old.v != v || old.c != c || old.flip != flip;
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
        decoration: ShapeDecoration(
          color: value ? c.button : c.card,
          shape: nrShape(
            NrRadius.tile,
            side: BorderSide(color: value ? c.button : c.controlEdge, width: 2),
          ),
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
  Widget build(BuildContext context) => NrBone(
    child: DecoratedBox(
      decoration: ShapeDecoration(
        color: NrColors.of(context).soft,
        shape: const StadiumBorder(),
      ),
      child: SizedBox(
        height: s8,
        width: double.infinity,
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: value.clamp(0.0, 1.0)),
          duration: NrMotion.line.of(context),
          curve: NrMotion.line.curve,
          builder: (context, v, _) => FractionallySizedBox(
            alignment: AlignmentDirectional.centerStart,
            widthFactor: v,
            heightFactor: 1,
            child: DecoratedBox(
              decoration: ShapeDecoration(
                color: colors.isEmpty
                    ? NrColors.of(context).button
                    : colors.last,
                shape: const StadiumBorder(),
              ),
            ),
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
