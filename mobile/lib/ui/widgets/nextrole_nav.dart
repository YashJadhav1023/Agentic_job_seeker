import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';
import 'nr_glass.dart';

class NrNavItem {
  const NrNavItem(this.icon, this.label, {String? id}) : id = id ?? label;
  final String icon;
  final String label;

  /// Stable name used in the `nav:<id>` key when the visible label changes.
  final String id;
}

/// The five NextRole destinations in order.
const nextRoleNavItems = <NrNavItem>[
  NrNavItem('house', 'Home'),
  NrNavItem('search', 'Search'),
  NrNavItem('briefcase', 'Jobs'),
  NrNavItem('activity', 'Activity', id: 'Runs'),
  NrNavItem('layout-grid', 'More', id: 'Menu'),
];

/// Bottom navigation: five equal places on a glass bar over the full width,
/// always with all five names. The open one has a filled icon on a solid pill.
/// The shell uses `extendBody`, so a tab reads the space it covers from
/// `MediaQuery.padding.bottom`.
class NextRoleNavBar extends StatelessWidget {
  const NextRoleNavBar({
    super.key,
    required this.selectedIndex,
    required this.onSelected,
    this.badgeIndexes = const {},
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;

  /// Tabs that show the orange "needs you" dot.
  final Set<int> badgeIndexes;

  /// Height above the system inset, at normal text size.
  static const height = s64;

  static const _maxTextScale = 1.15;

  /// What the bar covers now, system inset included.
  static double heightOf(BuildContext context) =>
      height -
      NrType.small.line +
      NrType.small.line *
          MediaQuery.textScalerOf(context)
              .clamp(maxScaleFactor: _maxTextScale)
              .scale(NrType.small.size) /
          NrType.small.size +
      MediaQuery.paddingOf(context).bottom;

  @override
  Widget build(BuildContext context) => NrGlass(
    edge: NrGlassEdge.top,
    tint: NrColors.of(context).glassBar,
    child: Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.paddingOf(context).bottom),
      child: Center(
        heightFactor: 1,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: height, maxWidth: 720),
          child: MediaQuery.withClampedTextScaling(
            maxScaleFactor: _maxTextScale,
            child: Row(
              children: [
                for (var i = 0; i < nextRoleNavItems.length; i++)
                  Expanded(
                    child: _NavButton(
                      item: nextRoleNavItems[i],
                      selected: i == selectedIndex,
                      badge: badgeIndexes.contains(i),
                      onTap: () {
                        HapticFeedback.selectionClick();
                        onSelected(i);
                      },
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

class _NavButton extends StatelessWidget {
  const _NavButton({
    required this.item,
    required this.selected,
    required this.badge,
    required this.onTap,
  });

  final NrNavItem item;
  final bool selected;
  final bool badge;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      key: ValueKey('nav:${item.id}'),
      button: true,
      selected: selected,
      label: item.label,
      value: badge ? 'Needs you' : null,
      onTap: onTap,
      excludeSemantics: true,
      child: InkResponse(
        onTap: onTap,
        containedInkWell: true,
        highlightShape: BoxShape.rectangle,
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const SizedBox(height: s4),
            AnimatedContainer(
              duration: nrMotion(context, 160),
              width: s64,
              height: s32,
              decoration: ShapeDecoration(
                color: selected ? c.selected : c.selected.withValues(alpha: 0),
                shape: const StadiumBorder(),
              ),
              child: Stack(
                alignment: Alignment.center,
                clipBehavior: Clip.none,
                children: [
                  if (selected)
                    CustomPaint(
                      size: const Size.square(s24),
                      painter: _FilledGlyph(item.icon, c.link, c.selected),
                    )
                  else
                    LucideIcon(item.icon, size: s24, color: c.text),
                  if (badge)
                    const Positioned(top: -2, right: 10, child: NrDot()),
                ],
              ),
            ),
            const SizedBox(height: s4),
            Text(
              item.label,
              maxLines: 1,
              style: nrType(context, NrType.small, strong: true),
            ),
            const SizedBox(height: s8),
          ],
        ),
      ),
    );
  }
}

/// Solid versions of the five navigation icons, on the Lucide 24 grid.
class _FilledGlyph extends CustomPainter {
  const _FilledGlyph(this.name, this.color, this.cut);
  final String name;
  final Color color;

  /// The ground behind the icon, for the lines cut out of it.
  final Color cut;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 24, size.height / 24);
    final solid = Paint()..color = color;
    Paint line(Color c, double width) => Paint()
      ..color = c
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    RRect box(double x, double y, double w, double h, double r) =>
        RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(r));
    switch (name) {
      case 'house':
        final body = parseSvgPath(
          'M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
        );
        canvas
          ..drawPath(body, solid)
          ..drawPath(body, line(color, 2))
          ..drawRRect(box(9.4, 13, 5.2, 9, 1.4), Paint()..color = cut);
      case 'search':
        canvas
          ..drawCircle(const Offset(11, 11), 9, solid)
          ..drawArc(
            Rect.fromCircle(center: const Offset(11, 11), radius: 5),
            math.pi,
            math.pi / 2,
            false,
            line(cut, 2),
          )
          ..drawLine(
            const Offset(17.5, 17.5),
            const Offset(21, 21),
            line(color, 3),
          );
      case 'briefcase':
        canvas
          ..drawPath(
            parseSvgPath('M16 7V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v3'),
            line(color, 2),
          )
          ..drawRRect(box(1, 6, 22, 15, 3), solid)
          ..drawLine(const Offset(1, 13), const Offset(9, 13), line(cut, 1.6))
          ..drawLine(
            const Offset(15, 13),
            const Offset(23, 13),
            line(cut, 1.6),
          );
      case 'activity':
        canvas
          ..drawRRect(box(1.5, 1.5, 21, 21, 6), solid)
          ..drawPath(
            parseSvgPath('M5 12.5h3l2.2-6 3.6 11 2.2-5H19'),
            line(cut, 2.2),
          );
      default:
        for (final (x, y) in const [
          (2.5, 2.5),
          (13.0, 2.5),
          (2.5, 13.0),
          (13.0, 13.0),
        ]) {
          canvas.drawRRect(box(x, y, 8.5, 8.5, 2.4), solid);
        }
    }
  }

  @override
  bool shouldRepaint(_FilledGlyph old) =>
      old.name != name || old.color != color || old.cut != cut;
}

/// Counts the open bottom sheets. The shell takes the navigation bar away while
/// one is up: glass never lies on glass.
class NrSheetObserver extends NavigatorObserver {
  NrSheetObserver(this.open);
  final ValueNotifier<int> open;

  void _add(Route<dynamic>? route, int delta) {
    if (route is! ModalBottomSheetRoute) return;
    void apply() => open.value = math.max(0, open.value + delta);
    // A page change can drop a sheet while the tree is building.
    if (SchedulerBinding.instance.schedulerPhase ==
        SchedulerPhase.persistentCallbacks) {
      SchedulerBinding.instance.addPostFrameCallback((_) => apply());
    } else {
      apply();
    }
  }

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _add(route, 1);

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _add(route, -1);

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _add(route, -1);
}
