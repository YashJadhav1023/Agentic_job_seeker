import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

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

/// Floating bottom navigation: a detached pill whose selected tab carries a
/// filled icon and its label in cobalt. The shell uses `extendBody`, so a tab
/// reads the space it covers from `MediaQuery.padding.bottom`.
class NextRoleNavBar extends StatelessWidget {
  const NextRoleNavBar({
    super.key,
    required this.selectedIndex,
    required this.onSelected,
    this.badgeIndexes = const {},
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;

  /// Tabs that show the apricot "needs you" dot.
  final Set<int> badgeIndexes;

  static const barHeight = 64.0;

  /// Total height above the system inset, margins included.
  static const height = 84.0;

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.paddingOf(context).bottom;
    final ground = AppTheme.bgOf(context);
    return MediaQuery.removePadding(
      context: context,
      removeTop: true,
      child: Container(
        height: height + bottom,
        padding: EdgeInsets.fromLTRB(16, 8, 16, 12 + bottom),
        // Content fades out under the pill instead of colliding with it.
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [ground.withValues(alpha: 0), ground],
          ),
        ),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: AppTheme.navBgOf(context),
                borderRadius: BorderRadius.circular(barHeight / 2),
                border: Border.all(color: AppTheme.borderOf(context)),
                boxShadow: AppTheme.floatShadowOf(context),
              ),
              child: Material(
                type: MaterialType.transparency,
                child: Padding(
                  padding: const EdgeInsets.all(6),
                  child: MediaQuery.withClampedTextScaling(
                    maxScaleFactor: 1.3,
                    child: LayoutBuilder(builder: _items),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _items(BuildContext context, BoxConstraints box) {
    final count = nextRoleNavItems.length;
    final open = math.min(124.0, box.maxWidth - 48 * (count - 1));
    final closed = (box.maxWidth - open) / (count - 1);
    // One position drives every width, so the row always adds up exactly even
    // when a second tap interrupts the slide.
    return TweenAnimationBuilder<double>(
      tween: Tween(end: selectedIndex.toDouble()),
      duration: nrMotion(context, 220),
      curve: Curves.easeOutCubic,
      builder: (context, position, _) => Stack(
        children: [
          Positioned(
            left: position * closed,
            top: 0,
            bottom: 0,
            width: open,
            child: const DecoratedBox(
              decoration: ShapeDecoration(
                color: AppTheme.primary,
                shape: StadiumBorder(),
              ),
            ),
          ),
          Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (var i = 0; i < count; i++)
                Builder(
                  builder: (context) {
                    final openness = math.max(0.0, 1 - (i - position).abs());
                    return SizedBox(
                      width: closed + (open - closed) * openness,
                      child: _NavButton(
                        item: nextRoleNavItems[i],
                        selected: i == selectedIndex,
                        openness: openness,
                        badge: badgeIndexes.contains(i),
                        onTap: () {
                          HapticFeedback.selectionClick();
                          onSelected(i);
                        },
                      ),
                    );
                  },
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _NavButton extends StatelessWidget {
  const _NavButton({
    required this.item,
    required this.selected,
    required this.openness,
    required this.badge,
    required this.onTap,
  });

  final NrNavItem item;
  final bool selected;

  /// 0 is a plain icon, 1 is the open cobalt pill.
  final double openness;
  final bool badge;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final color = Color.lerp(
      AppTheme.textMutedOf(context),
      Colors.white,
      openness,
    )!;
    return Semantics(
      key: ValueKey('nav:${item.id}'),
      button: true,
      selected: selected,
      label: item.label,
      value: badge ? 'Needs you' : null,
      onTap: onTap,
      excludeSemantics: true,
      child: InkWell(
        customBorder: const StadiumBorder(),
        onTap: onTap,
        child: Center(
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Stack(
                    clipBehavior: Clip.none,
                    children: [
                      if (openness > .5)
                        CustomPaint(
                          size: const Size.square(22),
                          painter: _FilledGlyph(item.icon, color),
                        )
                      else
                        LucideIcon(item.icon, size: 22, color: color),
                      if (badge)
                        Positioned(
                          top: -4,
                          right: -5,
                          child: Container(
                            width: 11,
                            height: 11,
                            decoration: BoxDecoration(
                              color: AppTheme.needsYou,
                              shape: BoxShape.circle,
                              border: Border.all(
                                color: Color.lerp(
                                  AppTheme.navBgOf(context),
                                  AppTheme.primary,
                                  openness,
                                )!,
                                width: 2,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                  if (openness > 0)
                    ClipRect(
                      child: Align(
                        alignment: Alignment.centerLeft,
                        widthFactor: openness,
                        child: Padding(
                          padding: const EdgeInsets.only(left: 8),
                          child: Text(
                            item.label,
                            maxLines: 1,
                            style: nrText(
                              context,
                              size: 14,
                              weight: FontWeight.w700,
                              color: color,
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
  }
}

/// Solid versions of the five navigation icons, on the Lucide 24 grid.
class _FilledGlyph extends CustomPainter {
  const _FilledGlyph(this.name, this.color);
  final String name;
  final Color color;

  static const _cut = AppTheme.primary;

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
          ..drawRRect(box(9.4, 13, 5.2, 9, 1.4), Paint()..color = _cut);
      case 'search':
        canvas
          ..drawCircle(const Offset(11, 11), 9, solid)
          ..drawArc(
            Rect.fromCircle(center: const Offset(11, 11), radius: 5),
            math.pi,
            math.pi / 2,
            false,
            line(_cut, 2),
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
          ..drawLine(const Offset(1, 13), const Offset(9, 13), line(_cut, 1.6))
          ..drawLine(
            const Offset(15, 13),
            const Offset(23, 13),
            line(_cut, 1.6),
          );
      case 'activity':
        canvas
          ..drawRRect(box(1.5, 1.5, 21, 21, 6), solid)
          ..drawPath(
            parseSvgPath('M5 12.5h3l2.2-6 3.6 11 2.2-5H19'),
            line(_cut, 2.2),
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
      old.name != name || old.color != color;
}

/// Counts bottom sheets open inside the tab navigators. The shell hides the
/// floating navigation while one is up, because those sheets sit below it.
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
