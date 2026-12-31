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

  static bool has(String name) =>
      lucideIconData.containsKey(name) || _extraIcons.containsKey(name);

  @override
  Widget build(BuildContext context) {
    final iconTheme = IconTheme.of(context);
    final paint = CustomPaint(
      size: Size.square(size),
      painter: _LucidePainter(
        lucideIconData[name] ?? _extraIcons[name] ?? const [],
        color ?? iconTheme.color ?? Theme.of(context).colorScheme.onSurface,
        fill,
        strokeWidth,
      ),
    );
    return semanticLabel == null
        ? ExcludeSemantics(child: paint)
        : Semantics(label: semanticLabel, child: paint);
  }
}

/// Further Lucide glyphs (ISC License) kept beside the generated set, which is
/// rebuilt from an SVG export that is not part of this repository.
const _extraIcons = <String, List<LucideShape>>{
  'arrow-left': [LucidePath('m12 19-7-7 7-7'), LucidePath('M19 12H5')],
  'arrow-right': [LucidePath('M5 12h14'), LucidePath('m12 5 7 7-7 7')],
  'arrow-up-right': [LucidePath('M7 7h10v10'), LucidePath('M7 17 17 7')],
  'bookmark': [
    LucidePath('m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z'),
  ],
  'chevron-left': [LucidePath('m15 18-6-6 6-6')],
  'chevron-right': [LucidePath('m9 18 6-6-6-6')],
  'circle-help': [
    LucideCircle(12, 12, 10),
    LucidePath('M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3'),
    LucidePath('M12 17h.01'),
  ],
  'copy': [
    LucideRect(8, 8, 14, 14, 2, 2),
    LucidePath('M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2'),
  ],
  'download': [
    LucidePath('M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'),
    LucidePolyline([7, 10, 12, 15, 17, 10]),
    LucideLine(12, 15, 12, 3),
  ],
  'ellipsis': [
    LucideCircle(12, 12, 1),
    LucideCircle(19, 12, 1),
    LucideCircle(5, 12, 1),
  ],
  'ellipsis-vertical': [
    LucideCircle(12, 12, 1),
    LucideCircle(12, 5, 1),
    LucideCircle(12, 19, 1),
  ],
  'external-link': [
    LucidePath('M15 3h6v6'),
    LucidePath('M10 14 21 3'),
    LucidePath('M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6'),
  ],
  'eye': [
    LucidePath(
      'M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0',
    ),
    LucideCircle(12, 12, 3),
  ],
  'filter': [
    LucidePolygon([22, 3, 2, 3, 10, 12.46, 10, 19, 14, 21, 14, 12.46]),
  ],
  'globe': [
    LucideCircle(12, 12, 10),
    LucidePath('M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20'),
    LucidePath('M2 12h20'),
  ],
  'info': [
    LucideCircle(12, 12, 10),
    LucidePath('M12 16v-4'),
    LucidePath('M12 8h.01'),
  ],
  'key': [
    LucidePath(
      'm15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4',
    ),
    LucidePath('m21 2-9.6 9.6'),
    LucideCircle(7.5, 15.5, 5.5),
  ],
  'lock': [
    LucideRect(3, 11, 18, 11, 2, 2),
    LucidePath('M7 11V7a5 5 0 0 1 10 0v4'),
  ],
  'log-out': [
    LucidePath('M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4'),
    LucidePolyline([16, 17, 21, 12, 16, 7]),
    LucideLine(21, 12, 9, 12),
  ],
  'minus': [LucidePath('M5 12h14')],
  'pencil': [
    LucidePath(
      'M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z',
    ),
    LucidePath('m15 5 4 4'),
  ],
  'sliders-horizontal': [
    LucideLine(21, 4, 14, 4),
    LucideLine(10, 4, 3, 4),
    LucideLine(21, 12, 12, 12),
    LucideLine(8, 12, 3, 12),
    LucideLine(21, 20, 16, 20),
    LucideLine(12, 20, 3, 20),
    LucideLine(14, 2, 14, 6),
    LucideLine(8, 10, 8, 14),
    LucideLine(16, 18, 16, 22),
  ],
  'square': [LucideRect(3, 3, 18, 18, 2, 2)],
  'trash-2': [
    LucidePath('M3 6h18'),
    LucidePath('M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6'),
    LucidePath('M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2'),
    LucideLine(10, 11, 10, 17),
    LucideLine(14, 11, 14, 17),
  ],
  'undo-2': [
    LucidePath('M9 14 4 9l5-5'),
    LucidePath('M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11'),
  ],
  'upload': [
    LucidePath('M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'),
    LucidePolyline([17, 8, 12, 3, 7, 8]),
    LucideLine(12, 3, 12, 15),
  ],
  'user': [
    LucidePath('M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2'),
    LucideCircle(12, 7, 4),
  ],
  'wifi': [
    LucidePath('M12 20h.01'),
    LucidePath('M2 8.82a15 15 0 0 1 20 0'),
    LucidePath('M5 12.859a10 10 0 0 1 14 0'),
    LucidePath('M8.5 16.429a5 5 0 0 1 7 0'),
  ],
};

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
    // A stretching parent, such as a dialog's icon slot, must not distort it.
    final side = size.shortestSide;
    canvas.translate((size.width - side) / 2, (size.height - side) / 2);
    canvas.scale(side / 24);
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
