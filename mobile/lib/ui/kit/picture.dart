import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';

/// Blurs [child] and says why, such as the last picture of a live page with
/// "Reconnecting". Old content stays recognisable but never looks current.
class NrVeil extends StatelessWidget {
  const NrVeil({
    super.key,
    required this.on,
    required this.child,
    this.label = 'Loading',
  });
  final bool on;
  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) => TweenAnimationBuilder<double>(
    tween: Tween(end: on ? 1 : 0),
    duration: NrMotion.page.fade(context),
    curve: NrMotion.page.curve,
    child: child,
    builder: (context, v, child) => Stack(
      fit: StackFit.passthrough,
      children: [
        ClipRect(
          child: ImageFiltered(
            enabled: v > 0,
            imageFilter: ui.ImageFilter.blur(
              sigmaX: 12 * v,
              sigmaY: 12 * v,
              tileMode: TileMode.clamp,
            ),
            child: child,
          ),
        ),
        if (v > 0)
          Positioned.fill(
            child: Center(
              child: Opacity(opacity: v, child: _Word(label)),
            ),
          ),
      ],
    ),
  );
}

class _Word extends StatelessWidget {
  const _Word(this.label);
  final String label;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      liveRegion: true,
      child: DecoratedBox(
        decoration: ShapeDecoration(
          color: c.card,
          shape: nrShape(NrRadius.control),
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s12),
          child: Text(
            label,
            textAlign: TextAlign.center,
            style: NrType.text.style(strong: true, color: c.text),
          ),
        ),
      ),
    );
  }
}

/// A picture that keeps its place while it loads: [before] blurred (an older or
/// smaller version), else a still area with words. A failed load says so.
class NrPicture extends StatelessWidget {
  const NrPicture({
    super.key,
    required this.image,
    required this.aspectRatio,
    required this.semanticLabel,
    this.before,
    this.loadingLabel = 'Loading picture',
    this.failedLabel = 'The picture did not load',
    this.fit = BoxFit.cover,
    this.radius = NrRadius.control,
  });
  final ImageProvider image;

  /// Width by height, so that nothing jumps when the picture is there.
  final double aspectRatio;
  final String semanticLabel;
  final ImageProvider? before;
  final String loadingLabel;
  final String failedLabel;
  final BoxFit fit;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final before = this.before;
    Widget waiting(String words, {String? icon}) => Stack(
      fit: StackFit.expand,
      children: [
        ColoredBox(color: c.soft),
        if (before != null)
          ClipRect(
            child: ImageFiltered(
              imageFilter: ui.ImageFilter.blur(
                sigmaX: 12,
                sigmaY: 12,
                tileMode: TileMode.clamp,
              ),
              child: Image(
                image: before,
                fit: fit,
                excludeFromSemantics: true,
                errorBuilder: (_, _, _) => const SizedBox.expand(),
              ),
            ),
          ),
        Center(
          child: Padding(
            padding: const EdgeInsets.all(s12),
            child: before != null
                ? _Word(words)
                : Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (icon != null) ...[
                        LucideIcon(icon, size: s24, color: c.text2),
                        const SizedBox(height: s8),
                      ],
                      Text(
                        words,
                        textAlign: TextAlign.center,
                        style: NrType.small.style(color: c.text2),
                      ),
                    ],
                  ),
          ),
        ),
      ],
    );
    return NrClip(
      radius: radius,
      child: AspectRatio(
        aspectRatio: aspectRatio,
        child: Image(
          image: image,
          fit: fit,
          semanticLabel: semanticLabel,
          gaplessPlayback: true,
          frameBuilder: (context, child, frame, atOnce) => atOnce
              ? child
              : AnimatedSwitcher(
                  duration: NrMotion.page.fade(context),
                  layoutBuilder: (now, old) =>
                      Stack(fit: StackFit.expand, children: [...old, ?now]),
                  child: frame == null
                      ? KeyedSubtree(
                          key: const ValueKey('waiting'),
                          child: waiting(loadingLabel),
                        )
                      : KeyedSubtree(
                          key: const ValueKey('picture'),
                          child: child,
                        ),
                ),
          errorBuilder: (_, _, _) => waiting(failedLabel, icon: 'circle-alert'),
        ),
      ),
    );
  }
}
