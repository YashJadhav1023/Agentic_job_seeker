import 'package:flutter/material.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

class NrNavItem {
  const NrNavItem(this.icon, this.label);
  final String icon;
  final String label;
}

/// The five NextRole tabs, in the HTML order with the HTML Lucide icons.
const nextRoleNavItems = <NrNavItem>[
  NrNavItem('house', 'Home'),
  NrNavItem('search', 'Search'),
  NrNavItem('briefcase', 'Jobs'),
  NrNavItem('activity', 'Runs'),
  NrNavItem('layout-grid', 'Menu'),
];

/// Bottom navigation matching the HTML `.bottom-nav`: translucent surface,
/// 1px top border, padding 8 / 8 / 14, 44 x 28 pill, 18px icon and a
/// 10.5px / 700 label. 80px tall plus the bottom system inset.
class NextRoleNavBar extends StatelessWidget {
  const NextRoleNavBar({
    super.key,
    required this.selectedIndex,
    required this.onSelected,
    this.badgeIndexes = const {},
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;

  /// Tabs that show the small amber dot (e.g. Jobs with pending answers).
  final Set<int> badgeIndexes;

  static const height = 80.0;

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.paddingOf(context).bottom;
    return MediaQuery.removePadding(
      context: context,
      removeTop: true,
      child: Container(
        height: height + bottom,
        padding: EdgeInsets.fromLTRB(8, 8, 8, 14 + bottom),
        decoration: BoxDecoration(
          color: AppTheme.surfaceOf(context),
          border: Border(top: BorderSide(color: AppTheme.borderOf(context))),
        ),
        child: Material(
          type: MaterialType.transparency,
          child: MediaQuery.withClampedTextScaling(
            maxScaleFactor: 1.15,
            child: Row(
              children: [
                for (var i = 0; i < nextRoleNavItems.length; i++)
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 1),
                      child: _NavButton(
                        item: nextRoleNavItems[i],
                        selected: i == selectedIndex,
                        badge: badgeIndexes.contains(i),
                        onTap: () => onSelected(i),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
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
    final color = selected
        ? AppTheme.navActiveOf(context)
        : AppTheme.textMutedOf(context);
    return Semantics(
      key: ValueKey('nav:${item.label}'),
      button: true,
      selected: selected,
      label: item.label,
      onTap: onTap,
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 5, horizontal: 2),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              AnimatedContainer(
                duration: MediaQuery.disableAnimationsOf(context)
                    ? Duration.zero
                    : const Duration(milliseconds: 160),
                width: 44,
                height: 28,
                decoration: BoxDecoration(
                  color: selected ? AppTheme.nextRoleBlue : Colors.transparent,
                  borderRadius: BorderRadius.circular(11),
                ),
                child: Stack(
                  alignment: Alignment.center,
                  children: [
                    LucideIcon(
                      item.icon,
                      size: 19,
                      color: selected ? Colors.white : color,
                    ),
                    if (badge)
                      Positioned(
                        top: 3,
                        right: 6,
                        child: Container(
                          width: 8,
                          height: 8,
                          decoration: BoxDecoration(
                            color: AppTheme.warnAccentOf(context),
                            shape: BoxShape.circle,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 3),
              Text(
                item.label,
                maxLines: 1,
                overflow: TextOverflow.clip,
                style: nrText(
                  context,
                  size: 10.5,
                  weight: FontWeight.w700,
                  color: color,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
