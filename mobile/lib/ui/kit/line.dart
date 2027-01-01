import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme.dart';
import 'skeleton.dart';

/// What the line of the N says. Words beside it must say the same.
enum NrLineState {
  /// The filled part follows the real count.
  working,

  /// Dashes: nothing is sent.
  practice,

  /// Full, green, with a tick. Only when the server says it is proven.
  confirmed,

  /// A gap before the orange arrow: please check.
  notConfirmed,

  /// Two bars: automatic mode is off.
  off,
}

/// The sign of the app: a line that ends in the rising arrow of its logo. The
/// screen reader skips it, so put an [NrLineWords] or a sentence beside it.
class NrLine extends StatefulWidget {
  const NrLine(
    this.state, {
    super.key,
    this.done,
    this.total,
    this.bleed = true,
    this.draw = false,
  });

  final NrLineState state;

  /// Finished and planned, as the server counts them. Null when one of them is
  /// not known: then nothing is filled.
  final int? done;
  final int? total;

  /// Starts at the edge of the screen, in the panel. False: a round start.
  final bool bleed;

  /// Draws itself up once, for a proven result that is opened the first time.
  final bool draw;

  double get _share {
    final done = this.done, total = this.total;
    if (done == null || total == null || total <= 0) return 0;
    return (done / total).clamp(0.0, 1.0);
  }

  @override
  State<NrLine> createState() => _NrLineState();
}

class _NrLineState extends State<NrLine> with SingleTickerProviderStateMixin {
  late final _fill = AnimationController.unbounded(
    vsync: this,
    value: widget._share,
  );

  @override
  void initState() {
    super.initState();
    if (widget.draw) _fill.value = 0;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!widget.draw || _fill.isAnimating || _fill.value != 0) return;
    if (nrStill(context)) {
      _fill.value = 1;
    } else {
      const m = NrMotion.lineConfirmed;
      _fill.animateTo(1, duration: m.full, curve: m.curve);
    }
  }

  @override
  void didUpdateWidget(NrLine old) {
    super.didUpdateWidget(old);
    if (widget.draw || old._share == widget._share) return;
    if (nrStill(context)) {
      _fill.value = widget._share;
    } else {
      const m = NrMotion.line;
      _fill.animateTo(widget._share, duration: m.full, curve: m.curve);
    }
  }

  @override
  void dispose() {
    _fill.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: NrBone(
      keep: true,
      child: CustomPaint(
        size: Size(
          double.infinity,
          widget.state == NrLineState.confirmed ? s56 : 40,
        ),
        painter: _LinePainter(
          state: widget.state,
          fill: _fill,
          draw: widget.draw,
          bleed: widget.bleed,
          colors: NrColors.of(context),
          flip: Directionality.of(context) == TextDirection.rtl,
        ),
      ),
    ),
  );
}

class _LinePainter extends CustomPainter {
  _LinePainter({
    required this.state,
    required this.fill,
    required this.draw,
    required this.bleed,
    required this.colors,
    required this.flip,
  }) : super(repaint: fill);
  final NrLineState state;
  final Animation<double> fill;
  final bool draw;
  final bool bleed;
  final NrColors colors;
  final bool flip;

  static const _w = 6.0;
  static const _bend = 14.0;

  @override
  void paint(Canvas canvas, Size size) {
    if (flip) {
      canvas
        ..translate(size.width, 0)
        ..scale(-1, 1);
    }
    canvas.clipRect(Offset.zero & size);
    final y = size.height - _w / 2;
    // The arrow head is 20 wide and its strokes are 6.
    final x = size.width - 13;
    final turn = math.max(0.0, x - _bend);
    // Starts outside, so that its round end is not seen at the edge.
    final start = bleed ? -_w : _w / 2;
    Paint pen(Color color) => Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = _w
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    Path way(double top) => Path()
      ..moveTo(start, y)
      ..lineTo(turn, y)
      ..arcToPoint(
        Offset(x, y - _bend),
        radius: const Radius.circular(_bend),
        clockwise: false,
      )
      ..lineTo(x, top);
    final tip = y - 32;
    final head = Path()
      ..moveTo(x - 9, tip + 9)
      ..lineTo(x, tip)
      ..lineTo(x + 9, tip + 9);

    switch (state) {
      case NrLineState.working:
        canvas
          ..drawPath(way(tip), pen(colors.rise))
          ..drawPath(head, pen(colors.rise));
        final v = fill.value;
        if (v >= 1) {
          canvas
            ..drawPath(way(tip), pen(colors.button))
            ..drawPath(head, pen(colors.button));
        } else if (v > 0) {
          canvas.drawLine(
            Offset(start, y),
            Offset(math.max(_w, turn * v - _w / 2), y),
            pen(colors.button),
          );
        }
      case NrLineState.practice:
        final line = way(tip + 4).computeMetrics().single;
        final until = turn * fill.value;
        for (var at = bleed ? 0.0 : 3.0; at < line.length; at += 20) {
          final ink = at + 6 <= until ? colors.button : colors.rise;
          canvas.drawPath(
            line.extractPath(at, math.min(at + 12, line.length)),
            pen(ink)..strokeCap = StrokeCap.butt,
          );
        }
        canvas.drawPath(head, pen(colors.rise));
      case NrLineState.confirmed:
        final line = way(size.height - 40).computeMetrics().single;
        final v = draw ? fill.value.clamp(0.0, 1.0) : 1.0;
        canvas.drawPath(
          line.extractPath(0, line.length * v),
          pen(colors.confirmed),
        );
        if (v > .96) {
          final centre = Offset(x, 14);
          canvas
            ..drawCircle(centre, 14, Paint()..color = colors.confirmed)
            ..drawPath(
              Path()
                ..moveTo(x - 5.5, 14.5)
                ..lineTo(x - 1.5, 18.5)
                ..lineTo(x + 6, 10),
              pen(colors.confirmedSoft)..strokeWidth = 2.5,
            );
        }
      case NrLineState.notConfirmed:
        canvas
          ..drawLine(Offset(start, y), Offset(turn - 27, y), pen(colors.button))
          ..drawPath(
            Path()
              ..moveTo(turn - 4, y)
              ..lineTo(turn, y)
              ..arcToPoint(
                Offset(x, y - _bend),
                radius: const Radius.circular(_bend),
                clockwise: false,
              )
              ..lineTo(x, tip),
            pen(colors.needsYouMark),
          )
          ..drawPath(head, pen(colors.needsYouMark));
      case NrLineState.off:
        canvas.drawLine(Offset(start, y), Offset(x - 26, y), pen(colors.rise));
        for (final bar in [x - 10, x + 3]) {
          canvas.drawLine(
            Offset(bar, y - 16),
            Offset(bar, y),
            pen(colors.controlEdge),
          );
        }
    }
  }

  @override
  bool shouldRepaint(_LinePainter old) =>
      old.state != state ||
      old.colors != colors ||
      old.draw != draw ||
      old.bleed != bleed ||
      old.flip != flip;
}

/// The words under the line: what it shows, where, and what can be done.
class NrLineWords extends StatelessWidget {
  const NrLineWords({
    super.key,
    required this.title,
    this.detail,
    this.link,
    this.onLink,
    this.action,
  });

  /// "8 of 15 finished", "Nothing goes out".
  final String title;

  /// "LinkedIn, since 9:12".
  final String? detail;

  /// "See progress". The whole text is then the target.
  final String? link;
  final VoidCallback? onLink;

  /// A small button at the end, such as Stop. Under the words with large text.
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final large = MediaQuery.textScalerOf(context).scale(10) > 12;
    final small = NrType.small.style(color: c.text2);
    final words = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title, style: NrType.text.style(strong: true, color: c.text)),
        if (detail != null || link != null)
          Text.rich(
            TextSpan(
              style: small,
              children: [
                if (detail != null) TextSpan(text: detail),
                if (link != null) ...[
                  if (detail != null) const TextSpan(text: '. '),
                  TextSpan(
                    text: link,
                    style: NrType.small.style(strong: true, color: c.link),
                  ),
                ],
              ],
            ),
          ),
      ],
    );
    final tappable = onLink == null
        ? words
        : Semantics(
            button: true,
            child: InkWell(
              onTap: onLink,
              customBorder: nrShape(NrRadius.tile),
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48),
                child: Align(
                  alignment: AlignmentDirectional.centerStart,
                  heightFactor: 1,
                  child: words,
                ),
              ),
            ),
          );
    final action = this.action;
    if (action == null) return tappable;
    if (large) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          tappable,
          const SizedBox(height: s8),
          action,
        ],
      );
    }
    return Row(
      children: [
        Expanded(child: tappable),
        const SizedBox(width: s12),
        action,
      ],
    );
  }
}
