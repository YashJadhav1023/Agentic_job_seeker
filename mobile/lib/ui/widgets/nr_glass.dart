import 'dart:collection';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

import '../theme.dart';

/// Whether the bars below may be glass: the owner's setting, or a phone that
/// was too slow for it. Without a scope they are.
class NrGlassScope extends InheritedWidget {
  const NrGlassScope({super.key, required this.glass, required super.child});
  final bool glass;

  /// False also while the phone asks for high contrast.
  static bool of(BuildContext context) =>
      (context.dependOnInheritedWidgetOfExactType<NrGlassScope>()?.glass ??
          true) &&
      !MediaQuery.highContrastOf(context);

  @override
  bool updateShouldNotify(NrGlassScope old) => old.glass != glass;
}

/// The edge that meets the content.
enum NrGlassEdge {
  /// Navigation, action bar and sheet: rounded top corners.
  top,

  /// Header.
  bottom,
}

/// Blurred, tinted bar that content slides under, or a solid one where
/// [NrGlassScope] says so. Only for the four bars of the app; never put one
/// over another, and never fade one.
class NrGlass extends StatefulWidget {
  const NrGlass({
    super.key,
    required this.edge,
    required this.tint,
    required this.child,
    this.amount = 1,
  });

  final NrGlassEdge edge;

  /// `glassBar` or `glassSheet` of [NrColors].
  final double tint;

  /// 0 to 1. Only the header changes it; at 0 there is no blur to pay for.
  final double amount;
  final Widget child;

  @override
  State<NrGlass> createState() => _NrGlassState();
}

class _NrGlassState extends State<NrGlass> {
  /// Keeps what is on the bar (an open menu, typed text, the reader's place)
  /// when the blur around it comes and goes.
  final _body = GlobalKey();

  @override
  Widget build(BuildContext context) {
    final NrGlass(:edge, :tint, :amount, :child) = widget;
    final c = NrColors.of(context);
    final glass = NrGlassScope.of(context);
    final onTop = edge == NrGlassEdge.top;
    final radius = onTop
        ? const BorderRadius.vertical(top: Radius.circular(s24))
        : BorderRadius.zero;
    final lineColor = glass ? c.glassEdge : c.controlEdge;
    final line = BorderSide(
      color: lineColor.withValues(alpha: lineColor.a * amount),
    );
    Widget body = CustomPaint(
      key: _body,
      foregroundPainter: _EdgeLine(line.color, onTop),
      child: ColoredBox(
        color: glass
            ? c.glassTint.withValues(alpha: tint * amount)
            : c.card.withValues(alpha: amount),
        child: RepaintBoundary(
          // Without it the ink of a tap is painted under the tint.
          child: Material(type: MaterialType.transparency, child: child),
        ),
      ),
    );
    if (glass && amount > 0) {
      body = BackdropFilter(
        filter: ui.ImageFilter.blur(sigmaX: 16 * amount, sigmaY: 16 * amount),
        child: body,
      );
    }
    return RepaintBoundary(
      child: DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: radius,
          boxShadow: [
            BoxShadow(
              color: c.glassShadow.withValues(alpha: c.glassShadow.a * amount),
              blurRadius: 24,
              // Outside only, so the shadow does not darken the glass.
              blurStyle: BlurStyle.outer,
            ),
          ],
        ),
        // Without the clip the blur covers the whole screen.
        child: ClipRRect(borderRadius: radius, child: body),
      ),
    );
  }
}

/// One line along the edge, following the rounded corners.
class _EdgeLine extends CustomPainter {
  const _EdgeLine(this.color, this.onTop);
  final Color color;
  final bool onTop;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    if (!onTop) {
      final y = size.height - .5;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), paint);
      return;
    }
    const r = s24 - .5;
    canvas.drawPath(
      Path()
        ..moveTo(.5, s24)
        ..arcToPoint(const Offset(s24, .5), radius: const Radius.circular(r))
        ..lineTo(size.width - s24, .5)
        ..arcToPoint(
          Offset(size.width - .5, s24),
          radius: const Radius.circular(r),
        ),
      paint,
    );
  }

  @override
  bool shouldRepaint(_EdgeLine old) => old.color != color || old.onTop != onTop;
}

/// Counts how many of the last scrolling frames took longer to draw than the
/// screen has time for.
class NrFrameMeter {
  static const window = 120;
  static const allowed = 12;

  final _late = Queue<bool>();
  int _count = 0;

  /// True once glass is too much for this phone.
  bool add(Duration raster, Duration budget) {
    final late = raster > budget;
    _late.add(late);
    if (late) _count++;
    if (_late.length > window && _late.removeFirst()) _count--;
    return _count > allowed;
  }
}

/// Watches the drawing time while something below scrolls, and calls [onSlow]
/// once when the phone cannot keep up. Does nothing while [active] is false.
class NrGlassGuard extends StatefulWidget {
  const NrGlassGuard({
    super.key,
    required this.active,
    required this.onSlow,
    required this.child,
  });
  final bool active;
  final VoidCallback onSlow;
  final Widget child;

  @override
  State<NrGlassGuard> createState() => _NrGlassGuardState();
}

class _NrGlassGuardState extends State<NrGlassGuard> {
  var _meter = NrFrameMeter();
  bool _listening = false;

  /// Wall clock times of the scroll, because frame times arrive up to a second
  /// late and also cover frames that were not scrolling.
  int _from = 0;
  int? _to;

  static int _now() => DateTime.now().microsecondsSinceEpoch;

  bool get _active => widget.active && !MediaQuery.highContrastOf(context);

  bool _onScroll(ScrollNotification n) {
    if (n is ScrollStartNotification && _active) {
      _from = _now();
      _to = null;
      _listen(true);
    } else if (n is ScrollEndNotification) {
      _to = _now();
    }
    return false;
  }

  void _listen(bool on) {
    if (on == _listening) return;
    _listening = on;
    if (on) {
      SchedulerBinding.instance.addTimingsCallback(_onTimings);
    } else {
      SchedulerBinding.instance.removeTimingsCallback(_onTimings);
    }
  }

  void _onTimings(List<ui.FrameTiming> timings) {
    if (!mounted) return;
    if (!_active) return _listen(false);
    final rate = View.of(context).display.refreshRate;
    final budget = Duration(microseconds: 1000000 ~/ (rate > 0 ? rate : 60));
    final to = _to;
    for (final t in timings) {
      final at = t.timestampInMicroseconds(ui.FramePhase.rasterFinishWallTime);
      if (at < _from) continue;
      // The scroll is over and its last frames are in.
      if (to != null && at > to) return _listen(false);
      if (_meter.add(t.rasterDuration, budget)) {
        _listen(false);
        widget.onSlow();
        return;
      }
    }
  }

  @override
  void didUpdateWidget(NrGlassGuard old) {
    super.didUpdateWidget(old);
    if (!widget.active) {
      _listen(false);
      _meter = NrFrameMeter();
    }
  }

  @override
  void dispose() {
    _listen(false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      NotificationListener<ScrollNotification>(
        onNotification: _onScroll,
        child: widget.child,
      );
}
