import 'package:flutter/material.dart';

import 'lucide_icons.g.dart';

/// One primitive of a Lucide icon on its 24 x 24 grid.
sealed class LucideShape {
  const LucideShape();
  void addTo(Path path);
}

class LucidePath extends LucideShape {
  const LucidePath(this.d);
  final String d;
  @override
  void addTo(Path path) => path.addPath(parseSvgPath(d), Offset.zero);
}

class LucideCircle extends LucideShape {
  const LucideCircle(this.cx, this.cy, this.r);
  final double cx, cy, r;
  @override
  void addTo(Path path) =>
      path.addOval(Rect.fromCircle(center: Offset(cx, cy), radius: r));
}

class LucideEllipse extends LucideShape {
  const LucideEllipse(this.cx, this.cy, this.rx, this.ry);
  final double cx, cy, rx, ry;
  @override
  void addTo(Path path) => path.addOval(
    Rect.fromCenter(center: Offset(cx, cy), width: rx * 2, height: ry * 2),
  );
}

class LucideRect extends LucideShape {
  const LucideRect(this.x, this.y, this.w, this.h, this.rx, this.ry);
  final double x, y, w, h, rx, ry;
  @override
  void addTo(Path path) =>
      path.addRRect(RRect.fromRectXY(Rect.fromLTWH(x, y, w, h), rx, ry));
}

class LucideLine extends LucideShape {
  const LucideLine(this.x1, this.y1, this.x2, this.y2);
  final double x1, y1, x2, y2;
  @override
  void addTo(Path path) => path
    ..moveTo(x1, y1)
    ..lineTo(x2, y2);
}

class LucidePolyline extends LucideShape {
  const LucidePolyline(this.points);
  final List<double> points;
  @override
  void addTo(Path path) {
    path.moveTo(points[0], points[1]);
    for (var i = 2; i + 1 < points.length; i += 2) {
      path.lineTo(points[i], points[i + 1]);
    }
  }
}

class LucidePolygon extends LucidePolyline {
  const LucidePolygon(super.points);
  @override
  void addTo(Path path) {
    super.addTo(path);
    path.close();
  }
}

/// Renders a bundled Lucide icon (the icon set used by the NextRole design)
/// as 2px round strokes, exactly like the HTML reference.
class LucideIcon extends StatelessWidget {
  const LucideIcon(
    this.name, {
    super.key,
    this.size = 18,
    this.color,
    this.fill = false,
    this.strokeWidth = 2,
    this.semanticLabel,
  });

  final String name;
  final double size;
  final Color? color;

  /// Also fill the shape (Tailwind `fill-current`).
  final bool fill;
  final double strokeWidth;
  final String? semanticLabel;

  static bool has(String name) => lucideIconData.containsKey(name);

  @override
  Widget build(BuildContext context) {
    final iconTheme = IconTheme.of(context);
    final paint = CustomPaint(
      size: Size.square(size),
      painter: _LucidePainter(
        lucideIconData[name] ?? const [],
        color ?? iconTheme.color ?? const Color(0xFF000000),
        fill,
        strokeWidth,
      ),
    );
    return semanticLabel == null
        ? ExcludeSemantics(child: paint)
        : Semantics(label: semanticLabel, child: paint);
  }
}

final _cache = Map<List<LucideShape>, Path>.identity();

class _LucidePainter extends CustomPainter {
  _LucidePainter(this.shapes, this.color, this.fill, this.strokeWidth);
  final List<LucideShape> shapes;
  final Color color;
  final bool fill;
  final double strokeWidth;

  @override
  void paint(Canvas canvas, Size size) {
    final path = _cache.putIfAbsent(shapes, () {
      final p = Path();
      for (final s in shapes) {
        s.addTo(p);
      }
      return p;
    });
    canvas.save();
    canvas.scale(size.width / 24, size.height / 24);
    if (fill) {
      canvas.drawPath(path, Paint()..color = color);
    }
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = strokeWidth
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..isAntiAlias = true,
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(_LucidePainter old) =>
      old.shapes != shapes ||
      old.color != color ||
      old.fill != fill ||
      old.strokeWidth != strokeWidth;
}

/// Minimal SVG path-data parser (M L H V C S Q T A Z, absolute and relative),
/// sufficient for the Lucide icon set.
Path parseSvgPath(String d) {
  final tokens = RegExp(
    r'[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?',
  ).allMatches(d).map((m) => m.group(0)!).toList();
  final path = Path();
  var i = 0;
  var cmd = '';
  var cx = 0.0, cy = 0.0, sx = 0.0, sy = 0.0;
  double? lcx, lcy; // last control point for S/T
  bool isCmd(String t) => RegExp(r'^[A-Za-z]$').hasMatch(t);
  double n() => double.parse(tokens[i++]);
  // Arc flags may be written without separators ("a1 1 0 0 1 ..." or "011").
  bool flag() {
    final t = tokens[i];
    if (t.length > 1 && (t[0] == '0' || t[0] == '1')) {
      tokens[i] = t.substring(1);
      return t[0] == '1';
    }
    i++;
    return t == '1' || t == '1.';
  }

  while (i < tokens.length) {
    if (isCmd(tokens[i])) {
      cmd = tokens[i++];
    } else if (cmd == 'M') {
      cmd = 'L';
    } else if (cmd == 'm') {
      cmd = 'l';
    }
    final rel = cmd == cmd.toLowerCase();
    final ox = rel ? cx : 0.0, oy = rel ? cy : 0.0;
    switch (cmd.toUpperCase()) {
      case 'M':
        cx = ox + n();
        cy = oy + n();
        sx = cx;
        sy = cy;
        path.moveTo(cx, cy);
        lcx = null;
      case 'L':
        cx = ox + n();
        cy = oy + n();
        path.lineTo(cx, cy);
        lcx = null;
      case 'H':
        cx = ox + n();
        path.lineTo(cx, cy);
        lcx = null;
      case 'V':
        cy = (rel ? cy : 0.0) + n();
        path.lineTo(cx, cy);
        lcx = null;
      case 'C':
        final x1 = ox + n(), y1 = oy + n();
        final x2 = ox + n(), y2 = oy + n();
        cx = ox + n();
        cy = oy + n();
        path.cubicTo(x1, y1, x2, y2, cx, cy);
        lcx = x2;
        lcy = y2;
      case 'S':
        final x1 = lcx == null ? cx : 2 * cx - lcx;
        final y1 = lcy == null || lcx == null ? cy : 2 * cy - lcy;
        final x2 = ox + n(), y2 = oy + n();
        cx = ox + n();
        cy = oy + n();
        path.cubicTo(x1, y1, x2, y2, cx, cy);
        lcx = x2;
        lcy = y2;
      case 'Q':
        final x1 = ox + n(), y1 = oy + n();
        cx = ox + n();
        cy = oy + n();
        path.quadraticBezierTo(x1, y1, cx, cy);
        lcx = x1;
        lcy = y1;
      case 'T':
        final x1 = lcx == null ? cx : 2 * cx - lcx;
        final y1 = lcy == null || lcx == null ? cy : 2 * cy - lcy;
        cx = ox + n();
        cy = oy + n();
        path.quadraticBezierTo(x1, y1, cx, cy);
        lcx = x1;
        lcy = y1;
      case 'A':
        final rx = n(), ry = n(), rot = n();
        final large = flag(), sweep = flag();
        cx = ox + n();
        cy = oy + n();
        path.arcToPoint(
          Offset(cx, cy),
          radius: Radius.elliptical(rx, ry),
          rotation: rot,
          largeArc: large,
          clockwise: sweep,
        );
        lcx = null;
      case 'Z':
        path.close();
        cx = sx;
        cy = sy;
        lcx = null;
      default:
        i++;
    }
  }
  return path;
}
