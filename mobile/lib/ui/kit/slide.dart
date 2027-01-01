import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nr_kit.dart' show NrButton, nrLargeText;
import 'keyboard.dart';

/// What the server answered to an [NrSlideToConfirm]. The words are shown as
/// they are, so they must be true.
class NrSlideResult {
  /// It is in the queue. Not "applied": nothing is proven yet.
  const NrSlideResult.queued(this.words) : _end = _End.queued;

  /// The server says it is proven. The only one with green and a tick.
  const NrSlideResult.confirmed(this.words) : _end = _End.confirmed;

  /// Nobody knows whether it went out. The slide stays closed, because a second
  /// one could send it twice.
  const NrSlideResult.notConfirmed([
    this.words = 'Not confirmed. Check before you try again.',
  ]) : _end = _End.notConfirmed;

  /// The server said no and nothing went out. The slide opens again.
  const NrSlideResult.refused(this.words) : _end = _End.refused;

  final String words;
  final _End _end;
}

enum _End { queued, confirmed, notConfirmed, refused }

/// Which of its two forms an [NrSlideToConfirm] takes.
enum NrSlideForm {
  /// A button with TalkBack, a keyboard or large text; else a slide.
  auto,
  slide,
  button,
}

/// The one clear step before something goes out. In the same place it becomes
/// the progress and then the result. No further question follows.
///
/// ```dart
/// NrSlideToConfirm(
///   label: 'Slide to apply',
///   buttonLabel: 'Apply now',
///   workingLabel: 'Sending to the queue',
///   onConfirm: () async {
///     final answer = await client.apply(ids, key: intent);
///     return NrSlideResult.queued('Sent to the queue');
///   },
/// )
/// ```
class NrSlideToConfirm extends StatefulWidget {
  const NrSlideToConfirm({
    super.key,
    required this.label,
    required this.buttonLabel,
    required this.workingLabel,
    required this.onConfirm,
    this.form = NrSlideForm.auto,
    this.buttonKey,
    this.blocked,
  });

  final String label;

  /// Of the button, and what a switch or a screen reader says.
  final String buttonLabel;

  /// While the answer is open. It may change, such as to what runs now.
  final String workingLabel;

  /// Runs once for each confirmation. If it throws, nobody knows what happened,
  /// and the slide says so.
  final Future<NrSlideResult> Function() onConfirm;
  final NrSlideForm form;
  final Key? buttonKey;

  /// Says what is missing and turns the slide off: "Add your resume first".
  final String? blocked;

  @override
  State<NrSlideToConfirm> createState() => _NrSlideToConfirmState();
}

class _NrSlideToConfirmState extends State<NrSlideToConfirm>
    with SingleTickerProviderStateMixin {
  static const _height = s56;
  static const _knob = s48;

  /// Where the knob is, from 0 to 1.
  late final _at = AnimationController(vsync: this);
  bool _dragging = false;
  bool _working = false;
  NrSlideResult? _result;

  @override
  void dispose() {
    _at.dispose();
    super.dispose();
  }

  Future<void> _confirm() async {
    if (_working || widget.blocked != null || _closed) return;
    unawaited(HapticFeedback.mediumImpact());
    setState(() {
      _working = true;
      _result = null;
      _at.value = 1;
    });
    NrSlideResult result;
    try {
      result = await widget.onConfirm();
    } catch (_) {
      result = const NrSlideResult.notConfirmed();
    }
    if (!mounted) return;
    setState(() {
      _working = false;
      _result = result;
    });
    if (result._end == _End.refused) _back();
  }

  bool get _closed => _result != null && _result!._end != _End.refused;

  void _back([double velocity = 0]) => NrSpring.run(
    _at,
    0,
    spring: NrSpring.snap,
    velocity: velocity,
    still: nrStill(context),
  );

  bool _asButton(BuildContext context) => switch (widget.form) {
    NrSlideForm.slide => false,
    NrSlideForm.button => true,
    NrSlideForm.auto =>
      MediaQuery.accessibleNavigationOf(context) ||
          MediaQuery.navigationModeOf(context) == NavigationMode.directional ||
          NrKeyboard.inUseOf(context) ||
          nrLargeText(context),
  };

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final refused = _result?._end == _End.refused ? _result!.words : null;
    final Widget main;
    if (_working || _closed) {
      main = _told(context, c);
    } else if (widget.blocked != null || _asButton(context)) {
      main = NrButton(
        key: widget.buttonKey,
        label: widget.blocked ?? widget.buttonLabel,
        height: _height,
        onPressed: widget.blocked != null ? null : _confirm,
      );
    } else {
      main = _slide(context, c);
    }
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (refused != null)
          Padding(
            padding: const EdgeInsets.only(bottom: s8),
            child: Semantics(
              liveRegion: true,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(top: s4),
                    child: LucideIcon('circle-x', size: s16, color: c.failed),
                  ),
                  const SizedBox(width: s8),
                  Expanded(
                    child: Text(
                      refused,
                      style: NrType.text.style(color: c.failed),
                    ),
                  ),
                ],
              ),
            ),
          ),
        main,
      ],
    );
  }

  /// Progress, then the result, where the slide was.
  Widget _told(BuildContext context, NrColors c) {
    final (fill, ink, icon) = switch (_result?._end) {
      null => (c.selected, c.link, null),
      _End.queued => (c.selected, c.link, 'clock'),
      _End.confirmed => (c.confirmedSoft, c.confirmed, 'check'),
      _End.notConfirmed ||
      _End.refused => (c.needsYouSoft, c.needsYouText, 'circle-alert'),
    };
    final words = _result?.words ?? widget.workingLabel;
    return Semantics(
      container: true,
      liveRegion: true,
      label: words,
      excludeSemantics: true,
      child: TweenAnimationBuilder<Color?>(
        // From the colour of the slide to the one of the answer.
        tween: ColorTween(begin: c.button, end: fill),
        duration: NrMotion.page.fade(context),
        builder: (context, color, child) => DecoratedBox(
          decoration: ShapeDecoration(
            color: color,
            shape: const RoundedRectangleBorder(
              borderRadius: BorderRadius.all(Radius.circular(_height / 2)),
            ),
          ),
          child: child,
        ),
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: _height),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: s24, vertical: s8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (icon == null)
                  NrRunningRing(color: ink)
                else
                  LucideIcon(icon, size: s24, color: ink),
                const SizedBox(width: s12),
                Flexible(
                  child: Text(
                    words,
                    style: NrType.text.style(strong: true, color: ink),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _slide(BuildContext context, NrColors c) {
    final rtl = Directionality.of(context) == TextDirection.rtl;
    return LayoutBuilder(
      builder: (context, box) {
        final way = math.max(1.0, box.maxWidth - _knob - s8);
        bool onKnob(Offset p) {
          final x = rtl ? box.maxWidth - p.dx : p.dx;
          return (x - s4 - _at.value * way - _knob / 2).abs() < s48;
        }

        return Semantics(
          container: true,
          button: true,
          label: widget.buttonLabel,
          onTap: _confirm,
          excludeSemantics: true,
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            excludeFromSemantics: true,
            onHorizontalDragStart: (d) {
              if (!onKnob(d.localPosition)) return;
              _at.stop();
              setState(() => _dragging = true);
            },
            onHorizontalDragUpdate: (d) {
              if (!_dragging) return;
              _at.value += (rtl ? -d.delta.dx : d.delta.dx) / way;
            },
            onHorizontalDragCancel: () {
              if (!_dragging) return;
              setState(() => _dragging = false);
              _back();
            },
            onHorizontalDragEnd: (d) {
              if (!_dragging) return;
              setState(() => _dragging = false);
              final v = d.velocity.pixelsPerSecond.dx * (rtl ? -1 : 1);
              // Until he lets go he can still pull it back.
              _at.value > .9 ? unawaited(_confirm()) : _back(v / way);
            },
            child: SizedBox(
              height: _height,
              child: DecoratedBox(
                decoration: ShapeDecoration(
                  color: c.button,
                  shape: const StadiumBorder(),
                ),
                child: AnimatedBuilder(
                  animation: _at,
                  builder: (context, _) => Stack(
                    children: [
                      Positioned.fill(
                        left: rtl ? s16 : _knob + s8,
                        right: rtl ? _knob + s8 : s16,
                        child: Center(
                          child: Opacity(
                            opacity: (1 - _at.value * 1.6).clamp(0.0, 1.0),
                            child: Text(
                              widget.label,
                              maxLines: 1,
                              style: NrType.text.style(
                                strong: true,
                                color: c.onButton,
                              ),
                            ),
                          ),
                        ),
                      ),
                      PositionedDirectional(
                        start: s4 + _at.value * way,
                        top: s4,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            color: c.onButton,
                            shape: BoxShape.circle,
                          ),
                          child: SizedBox.square(
                            dimension: _knob,
                            child: Center(
                              child: LucideIcon(
                                rtl ? 'arrow-left' : 'arrow-right',
                                size: s24,
                                color: c.button,
                              ),
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// The ring of a task that really runs, and nothing else. With reduced motion a
/// still icon. Words stand beside it.
class NrRunningRing extends StatefulWidget {
  const NrRunningRing({super.key, this.size = 20, this.color});
  final double size;
  final Color? color;

  @override
  State<NrRunningRing> createState() => _NrRunningRingState();
}

class _NrRunningRingState extends State<NrRunningRing>
    with SingleTickerProviderStateMixin {
  late final _turn = AnimationController(vsync: this, duration: NrMotion.ring);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (nrStill(context)) {
      _turn.stop();
    } else if (!_turn.isAnimating) {
      _turn.repeat();
    }
  }

  @override
  void dispose() {
    _turn.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ink = widget.color ?? NrColors.of(context).link;
    if (nrStill(context)) {
      return LucideIcon('loader', size: widget.size, color: ink);
    }
    return ExcludeSemantics(
      child: RepaintBoundary(
        child: RotationTransition(
          turns: _turn,
          child: CustomPaint(
            size: Size.square(widget.size),
            painter: _Arc(ink),
          ),
        ),
      ),
    );
  }
}

class _Arc extends CustomPainter {
  const _Arc(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final pen = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.5
      ..strokeCap = StrokeCap.round;
    final ring = (Offset.zero & size).deflate(2);
    canvas
      ..drawOval(ring, pen..color = color.withValues(alpha: color.a * .28))
      ..drawArc(ring, -math.pi / 2, math.pi * .6, false, pen..color = color);
  }

  @override
  bool shouldRepaint(_Arc old) => old.color != color;
}
