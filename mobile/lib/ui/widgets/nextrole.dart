import 'package:flutter/material.dart';

import '../theme.dart';
import 'lucide_icon.dart';

/// Shared primitives for the workspace and detail screens.
const nrGutter = 16.0;

/// Screen padding used by every tab body (`px-4 pt-3`), leaving room below
/// for the bottom navigation.
const nrScreenPadding = EdgeInsets.fromLTRB(nrGutter, 12, nrGutter, 24);

/// Vertical rhythm between top-level blocks (`space-y-4`).
const nrBlockGap = 16.0;

TextStyle nrText(
  BuildContext context, {
  required double size,
  FontWeight weight = FontWeight.w400,
  Color? color,
  double? height,
  double? letterSpacing,
}) => TextStyle(
  fontFamily: AppTheme.fontFamily,
  fontSize: size,
  fontWeight: weight,
  color: color ?? AppTheme.textOf(context),
  // Chrome lays Plus Jakarta Sans out at ~1.5x for line-height: normal.
  height: height ?? 1.5,
  letterSpacing: letterSpacing ?? (size >= 14 ? -size * .024 : 0),
);

/// `.app-card`: surface, 1px border, radius 22 and the soft shadow.
class NrCard extends StatelessWidget {
  const NrCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.onTap,
    this.color,
    this.borderColor,
    this.leftAccent,
    this.radius = 20,
    this.semanticLabel,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;
  final Color? color;
  final Color? borderColor;

  /// Optional 4px left border (`border-l-4`).
  final Color? leftAccent;
  final double radius;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final border = borderColor ?? AppTheme.borderOf(context);
    final shape = BorderRadius.circular(radius);
    Widget content = Padding(padding: padding, child: child);
    if (leftAccent != null) {
      content = DecoratedBox(
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: leftAccent!, width: 4)),
        ),
        child: content,
      );
    }
    final card = Container(
      decoration: BoxDecoration(
        color: color ?? AppTheme.surfaceOf(context),
        borderRadius: shape,
        border: Border.all(color: border),
        boxShadow: AppTheme.cardShadowOf(context),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: shape,
          onTap: onTap,
          child: ClipRRect(borderRadius: shape, child: content),
        ),
      ),
    );
    if (semanticLabel == null) return card;
    return Semantics(label: semanticLabel, button: onTap != null, child: card);
  }
}

/// `.hero-grad` card with the radial highlight.
class NrHeroCard extends StatelessWidget {
  const NrHeroCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
    this.radius = 20,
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

/// `.btn-primary`: sky to blue gradient with the blue glow.
class NrGradientButton extends StatelessWidget {
  const NrGradientButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.busy = false,
    this.height = 48,
  });

  final String label;
  final VoidCallback? onPressed;
  final String? icon;
  final bool busy;
  final double height;

  @override
  Widget build(BuildContext context) {
    final enabled = onPressed != null && !busy;
    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      label: label,
      onTap: enabled ? onPressed : null,
      child: ExcludeSemantics(
        child: Opacity(
          opacity: enabled ? 1 : 0.6,
          child: Container(
            height: height,
            decoration: BoxDecoration(
              gradient: AppTheme.buttonGradient,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Material(
              type: MaterialType.transparency,
              child: InkWell(
                borderRadius: BorderRadius.circular(12),
                onTap: enabled ? onPressed : null,
                child: Center(
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (busy)
                        const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      else if (icon != null)
                        LucideIcon(icon!, size: 16, color: Colors.white),
                      if (busy || icon != null) const SizedBox(width: 6),
                      Flexible(
                        child: Text(
                          label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: nrText(
                            context,
                            size: 13,
                            weight: FontWeight.w800,
                            color: Colors.white,
                          ),
                        ),
                      ),
                    ],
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

/// `.btn-soft`: primary-soft background with primary text.
class NrSoftButton extends StatelessWidget {
  const NrSoftButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.fontSize = 12,
    this.padding = const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
  });

  final String label;
  final VoidCallback? onPressed;
  final double fontSize;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) => Material(
    color: AppTheme.primarySoftOf(context),
    borderRadius: BorderRadius.circular(12),
    child: InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onPressed,
      child: ConstrainedBox(
        // 44dp minimum touch target for reliable thumb taps.
        constraints: const BoxConstraints(minHeight: 44),
        child: Padding(
          padding: padding,
          child: Center(
            widthFactor: 1,
            child: Text(
              label,
              style: nrText(
                context,
                size: fontSize,
                weight: FontWeight.w700,
                color: AppTheme.primaryTextOf(context),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// `.switch`: 44 x 25 track, 19px knob, gradient when on.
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

  /// Overrides for tracks drawn on the hero gradient.
  final Color? onTrack;
  final Color? offTrack;
  final double scale;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final off =
        offTrack ??
        (AppTheme.isDark(context)
            ? const Color(0xFF334155)
            : const Color(0xFFCBD5E1));
    final disabled = onChanged == null;
    final motion = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : const Duration(milliseconds: 140);
    return Semantics(
      toggled: value,
      enabled: !disabled,
      label: semanticLabel,
      button: true,
      child: Opacity(
        opacity: disabled ? 0.55 : 1,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: disabled ? null : () => onChanged!(!value),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Transform.scale(
              scale: scale,
              child: AnimatedContainer(
                duration: motion,
                width: 44,
                height: 25,
                padding: const EdgeInsets.all(3),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(999),
                  color: value ? onTrack : off,
                  gradient: value && onTrack == null
                      ? AppTheme.buttonGradient
                      : null,
                ),
                child: AnimatedAlign(
                  duration: motion,
                  curve: Curves.easeOut,
                  alignment: value
                      ? Alignment.centerRight
                      : Alignment.centerLeft,
                  child: Container(
                    width: 19,
                    height: 19,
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

/// Small rounded label (`px-2 py-0.5 rounded-full text-[11px] font-bold`).
class NrBadge extends StatelessWidget {
  const NrBadge(
    this.text, {
    super.key,
    required this.background,
    required this.foreground,
    this.fontSize = 11,
    this.padding = const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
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
      style: nrText(
        context,
        size: fontSize,
        weight: FontWeight.w700,
        color: foreground,
      ),
    ),
  );
}

/// Screen title block: optional overline, 21px/800 title, 12px subtitle.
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
                    size: home ? 22 : 25,
                    weight: FontWeight.w800,
                    height: 1.22,
                    letterSpacing: -.95,
                  ),
                ),
              ),
              if (subtitle != null || overline != null) ...[
                const SizedBox(height: 3),
                Text(
                  (overline ?? subtitle)!,
                  style: nrText(
                    context,
                    size: 12,
                    height: 1.42,
                    weight: FontWeight.w500,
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

/// Card / section heading (`text-[14px] font-extrabold`).
class NrSectionTitle extends StatelessWidget {
  const NrSectionTitle(this.title, {super.key, this.trailing, this.size = 15});
  final String title;
  final Widget? trailing;
  final double size;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: Text(
          title,
          style: nrText(context, size: size, weight: FontWeight.w800),
        ),
      ),
      ?trailing,
    ],
  );
}

/// Row on the soft surface (`p-2.5 rounded-xl`, surface-soft background).
class NrSoftRow extends StatelessWidget {
  const NrSoftRow({
    super.key,
    required this.child,
    this.trailing,
    this.color,
    this.onTap,
    this.padding = const EdgeInsets.all(10),
  });

  final Widget child;
  final Widget? trailing;
  final Color? color;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) => Material(
    color: color ?? AppTheme.softOf(context),
    borderRadius: BorderRadius.circular(12),
    child: InkWell(
      borderRadius: BorderRadius.circular(12),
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

/// Rounded square holding an icon (`w-8 h-8 rounded-xl` and friends).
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

/// 6px rounded progress track with a gradient fill.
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
            gradient: LinearGradient(colors: colors),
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

/// Segmented control (`flex p-1 rounded-2xl gap-1`, soft background, the
/// selected segment on the surface colour).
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
      borderRadius: BorderRadius.circular(16),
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
    final fg = on ? Colors.white : AppTheme.textMutedOf(context);
    return Semantics(
      selected: on,
      button: true,
      child: Material(
        key: s.key,
        color: on ? AppTheme.nextRoleBlue : Colors.transparent,
        elevation: 0,
        shadowColor: Colors.transparent,
        borderRadius: BorderRadius.circular(12),
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: () => onChanged(s.value),
          child: Container(
            constraints: const BoxConstraints(minHeight: 44),
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
            decoration: on
                ? BoxDecoration(
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: AppTheme.borderOf(context)),
                  )
                : null,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (s.icon != null) ...[
                  LucideIcon(s.icon!, size: 14, color: fg),
                  const SizedBox(width: 6),
                ],
                Flexible(
                  child: Text(
                    s.label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(
                      context,
                      size: 12.5,
                      weight: FontWeight.w700,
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

/// `.input-field` decoration (radius 14, 1px border, 13px text).
InputDecoration nrInputDecoration(
  BuildContext context, {
  String? hintText,
  Widget? prefixIcon,
  Widget? suffixIcon,
  Color? fillColor,
}) {
  final border = OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: BorderSide(color: AppTheme.fieldBorderOf(context)),
  );
  return InputDecoration(
    isDense: true,
    hintText: hintText,
    hintStyle: nrText(context, size: 13, color: AppTheme.textMutedOf(context)),
    filled: true,
    fillColor: fillColor ?? AppTheme.softOf(context),
    contentPadding: const EdgeInsets.symmetric(horizontal: 13, vertical: 12),
    prefixIcon: prefixIcon,
    suffixIcon: suffixIcon,
    border: border,
    enabledBorder: border,
    focusedBorder: border.copyWith(
      borderSide: BorderSide(color: AppTheme.primarySkyOf(context), width: 1.8),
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
      Paint()..shader = AppTheme.buttonGradient.createShader(bounds),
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
