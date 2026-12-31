import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../theme.dart';

/// Which light a page has.
enum NrLight {
  /// Plain ground.
  none,

  /// Every page except Home.
  page,

  /// Home.
  home,

  /// Home while a task runs: the same light, grown.
  running,
}

/// Still light from a window above the top left corner, painted behind a page.
/// Decoration only: whatever it shows is also said in words.
class NrAmbient extends StatefulWidget {
  const NrAmbient({super.key, required this.light});
  final NrLight light;

  @override
  State<NrAmbient> createState() => _NrAmbientState();
}

class _NrAmbientState extends State<NrAmbient>
    with SingleTickerProviderStateMixin {
  late final _grow = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 800),
    value: _target,
  );
  late final _curve = CurvedAnimation(parent: _grow, curve: Curves.easeInOut);

  double get _target => widget.light == NrLight.running ? 1 : 0;

  @override
  void didUpdateWidget(NrAmbient old) {
    super.didUpdateWidget(old);
    if (old.light == widget.light) return;
    // Out of sight there is nothing to watch: the new state is simply there.
    if (TickerMode.valuesOf(context).enabled) {
      _grow.animateTo(_target);
    } else {
      _grow.value = _target;
    }
  }

  @override
  void dispose() {
    _curve.dispose();
    _grow.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (widget.light == NrLight.none || MediaQuery.highContrastOf(context)) {
      return const SizedBox.expand();
    }
    return ExcludeSemantics(
      child: RepaintBoundary(
        child: CustomPaint(
          size: Size.infinite,
          painter: _LightPainter(
            NrColors.of(context),
            home: widget.light != NrLight.page,
            // With "Remove animations" on, the light never changes.
            running: MediaQuery.disableAnimationsOf(context)
                ? const AlwaysStoppedAnimation(0)
                : _curve,
          ),
        ),
      ),
    );
  }
}

/// Centre (x as a share of the width) and reach of a lamp, in dp.
typedef _Lamp = ({double x, double y, double rx, double ry});

class _LightPainter extends CustomPainter {
  _LightPainter(this.colors, {required this.home, required this.running})
    : super(repaint: running);
  final NrColors colors;
  final bool home;
  final Animation<double> running;

  static const _homeKey = (x: .1, y: -24.0, rx: 400.0, ry: 336.0);
  static const _homeFill = (x: 1.04, y: -8.0, rx: 320.0, ry: 280.0);
  static const _runKey = (x: .1, y: -24.0, rx: 440.0, ry: 384.0);
  static const _runFill = (x: 1.04, y: -8.0, rx: 360.0, ry: 320.0);
  static const _pageKey = (x: 0.0, y: -16.0, rx: 320.0, ry: 240.0);
  static const _pageFill = (x: 1.0, y: -24.0, rx: 280.0, ry: 200.0);
  static const _core = (x: .18, y: 0.0, rx: 152.0, ry: 112.0);

  static const _stops = [0.0, .3, .6, .82, 1.0];
  static const _shares = [1.0, .62, .26, .07, 0.0];

  @override
  void paint(Canvas canvas, Size size) {
    canvas.clipRect(Offset.zero & size);
    final c = colors;
    final t = home ? running.value : 0.0;
    final strength = home
        ? c.lightHome + (c.lightRunning - c.lightHome) * t
        : c.lightPage;
    _Lamp between(_Lamp a, _Lamp b) => (
      x: a.x,
      y: a.y,
      rx: a.rx + (b.rx - a.rx) * t,
      ry: a.ry + (b.ry - a.ry) * t,
    );
    void lamp(
      _Lamp l,
      Color color,
      double strength, [
      List<double> stops = _stops,
      List<double> shares = _shares,
    ]) {
      canvas
        ..save()
        ..translate(l.x * size.width, l.y)
        ..scale(l.rx, l.ry)
        ..drawCircle(
          Offset.zero,
          1,
          Paint()
            ..shader = ui.Gradient.radial(Offset.zero, 1, [
              for (final share in shares)
                color.withValues(alpha: strength * share),
            ], stops),
        )
        ..restore();
    }

    lamp(
      home ? between(_homeFill, _runFill) : _pageFill,
      c.lightFill,
      strength * .7,
    );
    lamp(home ? between(_homeKey, _runKey) : _pageKey, c.lightKey, strength);
    if (home && c.lightCore > 0) {
      // A white centre, so that it looks like light and not like a banner.
      lamp(
        _core,
        NrColors.lightCentre,
        c.lightCore,
        const [0, .45, 1],
        const [1, .5, 0],
      );
    }
  }

  @override
  bool shouldRepaint(_LightPainter old) =>
      old.colors != colors || old.home != home || old.running != running;
}
