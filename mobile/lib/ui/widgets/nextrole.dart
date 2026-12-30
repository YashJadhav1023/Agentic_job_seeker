import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nr_kit.dart';

export 'nr_kit.dart';

/// Side margin of every screen.
const nrGutter = 20.0;

/// Screen padding for a tab body, leaving room below for the floating
/// navigation. [nrPagePadding] is the exact version for new code.
const nrScreenPadding = EdgeInsets.fromLTRB(nrGutter, 12, nrGutter, 124);

/// Vertical rhythm between top-level blocks.
const nrBlockGap = 20.0;

/// Text style on the app typeface. Nothing renders below 12.
TextStyle nrText(
  BuildContext context, {
  required double size,
  FontWeight weight = FontWeight.w400,
  Color? color,
  double? height,
  double? letterSpacing,
}) {
  final s = size < 12 ? 12.0 : size;
  return TextStyle(
    fontFamily: AppTheme.fontFamily,
    fontSize: s,
    fontWeight: weight,
    color: color ?? AppTheme.textOf(context),
    height: height ?? (s >= 20 ? 1.2 : 1.42),
    letterSpacing: letterSpacing ?? (s >= 20 ? -s * .022 : 0),
  );
}

/// One object you can act on: flat surface, hairline outline, radius 16.
/// Do not nest one inside another; use [NrSection] or [NrGroup] for the rest.
class NrCard extends StatelessWidget {
  const NrCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.onTap,
    this.color,
    this.borderColor,
    this.leftAccent,
    this.radius = AppTheme.radiusObject,
    this.semanticLabel,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;
  final Color? color;
  final Color? borderColor;

  /// Marks the card as emphasised. Drawn as a tonal fill, not a side bar.
  final Color? leftAccent;
  final double radius;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final shape = BorderRadius.circular(radius);
    final accent = leftAccent;
    final fill =
        color ??
        (accent == null
            ? AppTheme.surfaceOf(context)
            : Color.alphaBlend(
                accent.withValues(alpha: .1),
                AppTheme.surfaceOf(context),
              ));
    final card = Container(
      decoration: BoxDecoration(
        color: fill,
        borderRadius: shape,
        border: Border.all(
          color:
              borderColor ??
              (color == null && accent == null
                  ? AppTheme.borderOf(context)
                  : fill),
        ),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: shape,
          onTap: onTap,
          child: ClipRRect(
            borderRadius: shape,
            child: Padding(padding: padding, child: child),
          ),
        ),
      ),
    );
    if (semanticLabel == null) return card;
    return Semantics(label: semanticLabel, button: onTap != null, child: card);
  }
}

/// Confident cobalt field with white content.
class NrHeroCard extends StatelessWidget {
  const NrHeroCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(20),
    this.radius = AppTheme.radiusField,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;

  @override
  Widget build(BuildContext context) => Container(
    decoration: AppTheme.heroDecoration(radius: radius),
    child: Container(
      decoration: AppTheme.heroHighlight(radius: radius),
      padding: padding,
      child: DefaultTextStyle.merge(
        style: const TextStyle(color: Colors.white),
        child: child,
      ),
    ),
  );
}

/// The single primary action of a screen: solid cobalt pill, 52 high.
/// [NrButton] is the same button with the other roles.
class NrGradientButton extends StatelessWidget {
  const NrGradientButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.busy = false,
    this.height = 52,
  });

  final String label;
  final VoidCallback? onPressed;
  final String? icon;
  final bool busy;
  final double height;

  @override
  Widget build(BuildContext context) => NrButton(
    label: label,
    onPressed: onPressed,
    icon: icon,
    busy: busy,
    height: height,
  );
}

/// Quiet inline action on a cobalt tint.
class NrSoftButton extends StatelessWidget {
  const NrSoftButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.fontSize = 13.5,
    this.padding = const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
  });

  final String label;
  final VoidCallback? onPressed;
  final double fontSize;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) => Material(
    color: onPressed == null
        ? AppTheme.softOf(context)
        : AppTheme.primarySoftOf(context),
    shape: const StadiumBorder(),
    child: InkWell(
      customBorder: const StadiumBorder(),
      onTap: onPressed,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48),
        child: Padding(
          padding: padding,
          child: Center(
            widthFactor: 1,
            child: Text(
              label,
              textAlign: TextAlign.center,
              style: nrText(
                context,
                size: fontSize < 13 ? 13 : fontSize,
                weight: FontWeight.w700,
                color: onPressed == null
                    ? AppTheme.textMutedOf(context)
                    : AppTheme.primaryTextOf(context),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Switch: 50 x 30 track inside a 48 high touch target.
class NrSwitch extends StatelessWidget {
  const NrSwitch({
    super.key,
    required this.value,
    required this.onChanged,
    this.onTrack,
    this.offTrack,
    this.scale = 1,
    this.semanticLabel,
  });

  final bool value;
  final ValueChanged<bool>? onChanged;

  /// Overrides for tracks drawn on a cobalt field.
  final Color? onTrack;
  final Color? offTrack;
  final double scale;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final off =
        offTrack ??
        (AppTheme.isDark(context)
            ? const Color(0xFF4A4F5A)
            : const Color(0xFFB9BEC8));
    final disabled = onChanged == null;
    final motion = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : const Duration(milliseconds: 180);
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
            padding: const EdgeInsets.symmetric(vertical: 9),
            child: Transform.scale(
              scale: scale,
              child: AnimatedContainer(
                duration: motion,
                width: 50,
                height: 30,
                padding: const EdgeInsets.all(3),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(999),
                  color: value ? onTrack ?? AppTheme.primary : off,
                ),
                child: AnimatedAlign(
                  duration: motion,
                  curve: Curves.easeOut,
                  alignment: value
                      ? Alignment.centerRight
                      : Alignment.centerLeft,
                  child: Container(
                    width: 24,
                    height: 24,
                    decoration: const BoxDecoration(
                      color: Colors.white,
                      shape: BoxShape.circle,
                    ),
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

/// Small pill label. Prefer [NrStatusPill], which picks its own colours.
class NrBadge extends StatelessWidget {
  const NrBadge(
    this.text, {
    super.key,
    required this.background,
    required this.foreground,
    this.fontSize = 12,
    this.padding = const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
    this.radius = 999,
  });

  final String text;
  final Color background;
  final Color foreground;
  final double fontSize;
  final EdgeInsetsGeometry padding;
  final double radius;

  @override
  Widget build(BuildContext context) => Container(
    padding: padding,
    decoration: BoxDecoration(
      color: background,
      borderRadius: BorderRadius.circular(radius),
    ),
    child: Text(
      text,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: nrText(
        context,
        size: fontSize,
        weight: FontWeight.w700,
        color: foreground,
      ),
    ),
  );
}

/// Large screen title, 28 bold. Leave [subtitle] out unless it says something
/// useful. [overline] switches to the compact Home lockup with the app mark.
class NrScreenHeader extends StatelessWidget {
  const NrScreenHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.overline,
    this.trailing,
  });

  final String title;
  final String? subtitle;
  final String? overline;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final home = overline != null;
    return Row(
      children: [
        if (home) ...[
          const CustomPaint(size: Size.square(38), painter: _BrandMark()),
          const SizedBox(width: 10),
        ],
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Semantics(
                header: true,
                child: Text(
                  title,
                  style: nrText(
                    context,
                    size: home ? 22 : 28,
                    weight: FontWeight.w800,
                  ),
                ),
              ),
              if (subtitle != null || overline != null) ...[
                const SizedBox(height: 3),
                Text(
                  (overline ?? subtitle)!,
                  style: nrText(
                    context,
                    size: 14,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ],
            ],
          ),
        ),
        if (trailing != null) ...[const SizedBox(width: 8), trailing!],
      ],
    );
  }
}

/// Section heading.
class NrSectionTitle extends StatelessWidget {
  const NrSectionTitle(this.title, {super.key, this.trailing, this.size = 18});
  final String title;
  final Widget? trailing;
  final double size;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: Semantics(
          header: true,
          child: Text(
            title,
            style: nrText(
              context,
              size: size,
              weight: FontWeight.w700,
              height: 1.3,
              letterSpacing: -.2,
            ),
          ),
        ),
      ),
      ?trailing,
    ],
  );
}

/// Row on a tonal fill. For stacked rows use [NrGroup] with [NrListRow].
class NrSoftRow extends StatelessWidget {
  const NrSoftRow({
    super.key,
    required this.child,
    this.trailing,
    this.color,
    this.onTap,
    this.padding = const EdgeInsets.all(14),
  });

  final Widget child;
  final Widget? trailing;
  final Color? color;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) => Material(
    color: color ?? AppTheme.softOf(context),
    borderRadius: BorderRadius.circular(AppTheme.radiusObject),
    child: InkWell(
      borderRadius: BorderRadius.circular(AppTheme.radiusObject),
      onTap: onTap,
      child: Padding(
        padding: padding,
        child: Row(
          children: [
            Expanded(child: child),
            if (trailing != null) ...[const SizedBox(width: 8), trailing!],
          ],
        ),
      ),
    ),
  );
}

/// Rounded square holding an icon.
class NrIconTile extends StatelessWidget {
  const NrIconTile(
    this.icon, {
    super.key,
    required this.background,
    required this.foreground,
    this.size = 32,
    this.iconSize = 16,
    this.radius = 12,
  });

  final String icon;
  final Color background;
  final Color foreground;
  final double size;
  final double iconSize;
  final double radius;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      color: background,
      borderRadius: BorderRadius.circular(radius),
    ),
    alignment: Alignment.center,
    child: LucideIcon(icon, size: iconSize, color: foreground),
  );
}

/// Rounded progress track filled with the last of [colors].
class NrProgressBar extends StatelessWidget {
  const NrProgressBar({super.key, required this.value, required this.colors});
  final double value;
  final List<Color> colors;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(999),
    child: Container(
      height: 6,
      color: AppTheme.softOf(context),
      alignment: Alignment.centerLeft,
      child: FractionallySizedBox(
        widthFactor: value.clamp(0.0, 1.0),
        heightFactor: 1,
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(999),
            color: colors.isEmpty ? AppTheme.primaryOf(context) : colors.last,
          ),
        ),
      ),
    ),
  );
}

class NrSegment<T> {
  const NrSegment(this.value, this.label, {this.icon, this.key});
  final T value;
  final String label;
  final String? icon;
  final Key? key;
}

/// Two or three exclusive views of one screen. The selected one is raised onto
/// the surface colour so cobalt stays free for the primary action.
class NrSegmented<T> extends StatelessWidget {
  const NrSegmented({
    super.key,
    required this.segments,
    required this.selected,
    required this.onChanged,
  });

  final List<NrSegment<T>> segments;
  final T selected;
  final ValueChanged<T> onChanged;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(4),
    decoration: BoxDecoration(
      color: AppTheme.softOf(context),
      borderRadius: BorderRadius.circular(999),
    ),
    child: Row(
      children: [
        for (var i = 0; i < segments.length; i++) ...[
          if (i > 0) const SizedBox(width: 4),
          Expanded(child: _segment(context, segments[i])),
        ],
      ],
    ),
  );

  Widget _segment(BuildContext context, NrSegment<T> s) {
    final on = s.value == selected;
    final fg = on ? AppTheme.textOf(context) : AppTheme.textMutedOf(context);
    return Semantics(
      selected: on,
      button: true,
      child: Material(
        key: s.key,
        color: !on
            ? Colors.transparent
            : AppTheme.isDark(context)
            ? const Color(0xFF3A3E47)
            : AppTheme.surfaceOf(context),
        elevation: on ? 1 : 0,
        shadowColor: const Color(0x40000000),
        shape: const StadiumBorder(),
        child: InkWell(
          customBorder: const StadiumBorder(),
          onTap: () => onChanged(s.value),
          child: Container(
            constraints: const BoxConstraints(minHeight: 48),
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (s.icon != null) ...[
                  LucideIcon(
                    s.icon!,
                    size: 16,
                    color: on ? AppTheme.primaryOf(context) : fg,
                  ),
                  const SizedBox(width: 6),
                ],
                Flexible(
                  child: Text(
                    s.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(
                      context,
                      size: 13.5,
                      weight: on ? FontWeight.w700 : FontWeight.w600,
                      color: fg,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Outlined form field. For search use [NrSearchField].
InputDecoration nrInputDecoration(
  BuildContext context, {
  String? hintText,
  Widget? prefixIcon,
  Widget? suffixIcon,
  Color? fillColor,
}) {
  final border = OutlineInputBorder(
    borderRadius: BorderRadius.circular(AppTheme.radiusObject),
    borderSide: BorderSide(color: AppTheme.fieldBorderOf(context)),
  );
  return InputDecoration(
    isDense: true,
    hintText: hintText,
    hintStyle: nrText(
      context,
      size: 14.5,
      color: AppTheme.textMutedOf(context),
    ),
    filled: true,
    fillColor: fillColor ?? AppTheme.surfaceOf(context),
    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
    prefixIcon: prefixIcon,
    suffixIcon: suffixIcon,
    border: border,
    enabledBorder: border,
    focusedBorder: border.copyWith(
      borderSide: BorderSide(color: AppTheme.primaryOf(context), width: 2),
    ),
  );
}

/// Vector version of the app mark for the Home lockup. No asynchronous loading.
class _BrandMark extends CustomPainter {
  const _BrandMark();

  @override
  void paint(Canvas canvas, Size size) {
    final bounds = Offset.zero & size;
    canvas.drawRRect(
      RRect.fromRectAndRadius(bounds, const Radius.circular(10)),
      Paint()..color = AppTheme.primary,
    );
    final stroke = Paint()
      ..color = Colors.white
      ..strokeWidth = 3.1
      ..style = PaintingStyle.stroke
      ..strokeJoin = StrokeJoin.round
      ..strokeCap = StrokeCap.round;
    canvas.drawPath(
      Path()
        ..moveTo(10, 26)
        ..lineTo(10, 13)
        ..lineTo(23, 26)
        ..lineTo(23, 16)
        ..moveTo(18, 15)
        ..lineTo(23, 10)
        ..lineTo(28, 15),
      stroke,
    );
  }

  @override
  bool shouldRepaint(_BrandMark oldDelegate) => false;
}
