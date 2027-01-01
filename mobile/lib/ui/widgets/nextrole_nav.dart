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

/// Bottom navigation: five equal places over the full width, always with all
/// five names. The open one has a pill behind its icon.
/// The shell uses `extendBody`, so a tab reads the space it covers from
/// `MediaQuery.padding.bottom`.
class NextRoleNavBar extends StatelessWidget {
  const NextRoleNavBar({
    super.key,
    required this.selectedIndex,
    required this.onSelected,
    this.badgeIndexes = const {},
    this.counts = const {},
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;

  /// Tabs that show the orange "needs you" dot.
  final Set<int> badgeIndexes;

  /// How many things need the owner in a tab, in place of the dot. Leave a tab
  /// out while its number is unknown.
  final Map<int, int> counts;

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
                      count: counts[i] ?? 0,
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
    required this.count,
    required this.onTap,
  });

  final NrNavItem item;
  final bool selected;
  final bool badge;
  final int count;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    // Grey words need a solid ground.
    final rest = NrGlassScope.of(context) ? c.text : c.text2;
    return Semantics(
      key: ValueKey('nav:${item.id}'),
      button: true,
      selected: selected,
      label: item.label,
      value: count > 0
          ? '$count need you'
          : badge
          ? 'Needs you'
          : null,
      onTap: onTap,
      excludeSemantics: true,
      child: InkResponse(
        onTap: onTap,
        containedInkWell: true,
        highlightShape: BoxShape.rectangle,
        customBorder: nrShape(NrRadius.card),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const SizedBox(height: s4),
            AnimatedContainer(
              duration: NrMotion.toggle.of(context),
              width: 60,
              height: s32,
              decoration: ShapeDecoration(
                color: selected ? c.selected : c.selected.withValues(alpha: 0),
                shape: const StadiumBorder(),
              ),
              child: Stack(
                alignment: Alignment.center,
                clipBehavior: Clip.none,
                children: [
                  LucideIcon(
                    item.icon,
                    size: s24,
                    color: selected ? c.link : rest,
                  ),
                  if (count > 0)
                    Positioned(
                      top: -4,
                      left: 34,
                      child: NrCount(
                        count,
                        ring: NrGlassScope.of(context) ? null : c.card,
                      ),
                    )
                  else if (badge)
                    const Positioned(top: 0, right: 12, child: NrDot()),
                ],
              ),
            ),
            const SizedBox(height: s4),
            Text(
              item.label,
              maxLines: 1,
              style: nrType(
                context,
                NrType.small,
                strong: true,
                color: selected ? c.text : rest,
              ),
            ),
            const SizedBox(height: s8),
          ],
        ),
      ),
    );
  }
}

/// Counts the open bottom sheets. The shell takes a navigation bar of glass away
/// while one is up. A solid one stays on the page, which is set back.
class NrSheetObserver extends NavigatorObserver {
  NrSheetObserver(this.open);
  final ValueNotifier<int> open;

  void _add(Route<dynamic>? route, int delta) {
    if (route is! NrSheetRoute && route is! ModalBottomSheetRoute) return;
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
