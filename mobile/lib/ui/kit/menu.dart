import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import 'keyboard.dart';

/// One line of an [NrMenu]. With [items] it is a real submenu; do not invent
/// one.
class NrMenuItem {
  const NrMenuItem(
    this.label, {
    this.icon,
    this.onTap,
    this.shortcut,
    this.danger = false,
    this.selected = false,
    this.items = const [],
    this.key,
  });
  final String label;
  final String? icon;
  final VoidCallback? onTap;

  /// Seen only with a real keyboard.
  final String? shortcut;
  final bool danger;

  /// Shows a mark at the end.
  final bool selected;
  final List<NrMenuItem> items;
  final Key? key;
}

/// Opens a menu beside the widget of [context]. Its submenu opens under a mouse
/// and stays open while the pointer crosses towards it, and opens with a tap or
/// with the arrow keys as well. On a narrow screen it opens in place.
Future<void> showNrMenu(BuildContext context, List<NrMenuItem> items) {
  final navigator = Navigator.of(context, rootNavigator: true);
  final box = context.findRenderObject()! as RenderBox;
  final at =
      box.localToGlobal(
        Offset.zero,
        ancestor: navigator.context.findRenderObject(),
      ) &
      box.size;
  return navigator.push(
    _MenuRoute(
      at: at,
      items: items,
      themes: InheritedTheme.capture(from: context, to: navigator.context),
      time: NrMotion.menu.fade(context),
      barrierLabel: MaterialLocalizations.of(context).menuDismissLabel,
    ),
  );
}

class _MenuRoute extends PopupRoute<void> {
  _MenuRoute({
    required this.at,
    required this.items,
    required this.themes,
    required this.time,
    required this.barrierLabel,
  });
  final Rect at;
  final List<NrMenuItem> items;
  final CapturedThemes themes;
  final Duration time;

  @override
  final String barrierLabel;
  @override
  Color? get barrierColor => null;
  @override
  bool get barrierDismissible => true;
  @override
  Duration get transitionDuration => time;

  @override
  Widget buildPage(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
  ) {
    final edge = MediaQuery.paddingOf(context);
    return themes.wrap(
      SafeArea(
        minimum: const EdgeInsets.all(s8),
        child: NrMenu(
          items: items,
          at: at.translate(-math.max(edge.left, s8), -math.max(edge.top, s8)),
          onDone: () => navigator?.pop(),
        ),
      ),
    );
  }

  @override
  Widget buildTransitions(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => FadeTransition(
    opacity: animation.drive(CurveTween(curve: NrMotion.menu.curve)),
    child: child,
  );
}

/// The safe triangle: whether a pointer that was at [from] and is at [to] is on
/// its way to a submenu with the near edge [near] to [nearEnd].
bool nrTowards(Offset from, Offset to, Offset near, Offset nearEnd) {
  double side(Offset p, Offset a, Offset b) =>
      (p.dx - b.dx) * (a.dy - b.dy) - (a.dx - b.dx) * (p.dy - b.dy);
  final one = side(to, from, near);
  final two = side(to, near, nearEnd);
  final three = side(to, nearEnd, from);
  final minus = one < 0 || two < 0 || three < 0;
  final plus = one > 0 || two > 0 || three > 0;
  return to != from && !(minus && plus);
}

/// The menu itself. Use [showNrMenu].
class NrMenu extends StatefulWidget {
  const NrMenu({
    super.key,
    required this.items,
    required this.at,
    required this.onDone,
  });
  final List<NrMenuItem> items;

  /// The button it belongs to, in the place where the menu is laid out.
  final Rect at;
  final VoidCallback onDone;

  @override
  State<NrMenu> createState() => _NrMenuState();
}

class _NrMenuState extends State<NrMenu> {
  static const _width = 240.0;
  final _sub = GlobalKey();
  final _rows = <int, GlobalKey>{};
  final _first = FocusNode();
  int? _open;

  /// Where the pointer was when it last stood still or moved away from the
  /// submenu: the tip of the triangle.
  Offset? _tip;
  Offset _now = Offset.zero;
  Timer? _wait;
  int? _next;

  @override
  void dispose() {
    _wait?.cancel();
    _first.dispose();
    super.dispose();
  }

  void _hover(int i, PointerEvent e) {
    _tip ??= e.position;
    _now = e.position;
    if (_open == null || _open == i) {
      _tip = e.position;
      _wait?.cancel();
      _next = null;
      if (_open == null && widget.items[i].items.isNotEmpty) {
        setState(() => _open = i);
      }
      return;
    }
    if (_towards()) {
      _next = i;
      // It may stop on the way. Then it means the line it stands on.
      _wait?.cancel();
      _wait = Timer(NrMotion.menuPatience, _change);
    } else {
      _next = i;
      _change();
    }
  }

  bool _towards() {
    final box = _sub.currentContext?.findRenderObject();
    final tip = _tip;
    if (box is! RenderBox || !box.hasSize || tip == null) return false;
    final area = box.localToGlobal(Offset.zero) & box.size;
    final x = area.left > tip.dx ? area.left : area.right;
    return nrTowards(
      tip,
      _now,
      Offset(x, area.top - s8),
      Offset(x, area.bottom + s8),
    );
  }

  void _change() {
    _wait?.cancel();
    final next = _next;
    if (!mounted || next == null) return;
    _tip = _now;
    _next = null;
    setState(() => _open = widget.items[next].items.isEmpty ? null : next);
  }

  void _choose(NrMenuItem item) {
    widget.onDone();
    item.onTap?.call();
  }

  void _toggle(int i, {bool focus = false}) {
    _wait?.cancel();
    setState(() => _open = _open == i && !focus ? null : i);
    if (focus) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _first.requestFocus();
      });
    }
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final beside = box.maxWidth >= _width * 2 + s16 * 2;
      final width = math.min(_width, box.maxWidth);
      final left = (widget.at.right - width)
          .clamp(0.0, math.max(0.0, box.maxWidth - width))
          .toDouble();
      final line = math.max(
        s48,
        MediaQuery.textScalerOf(context).scale(NrType.text.line) + s16,
      );
      // Under its button, or as high as it must be to be seen whole.
      double top(double wanted, int lines) => wanted
          .clamp(0.0, math.max(0.0, box.maxHeight - lines * line - s16))
          .toDouble();
      final below = top(widget.at.bottom + s4, widget.items.length);
      final more = _open;
      return Stack(
        children: [
          Positioned(
            left: left,
            top: below,
            width: width,
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: box.maxHeight - below),
              child: _Board(
                children: [
                  for (final (i, item) in widget.items.indexed) ...[
                    _Line(
                      key: item.key ?? (_rows[i] ??= GlobalKey()),
                      item: item,
                      open: item.items.isEmpty ? null : _open == i,
                      autofocus: i == 0,
                      onHover: beside ? (e) => _hover(i, e) : null,
                      onTap: item.items.isEmpty
                          ? () => _choose(item)
                          : () => _toggle(i),
                      onRight: item.items.isEmpty
                          ? null
                          : () => _toggle(i, focus: true),
                    ),
                    if (!beside && _open == i)
                      for (final (j, sub) in item.items.indexed)
                        _Line(
                          key: sub.key,
                          item: sub,
                          inset: true,
                          focus: j == 0 ? _first : null,
                          onTap: () => _choose(sub),
                          onLeft: () => _toggle(i),
                        ),
                  ],
                ],
              ),
            ),
          ),
          if (beside && more != null)
            Positioned(
              left: left >= width + s4 ? left - width - s4 : left + width + s4,
              // Level with its line.
              top: top(below + more * line, widget.items[more].items.length),
              width: width,
              child: MouseRegion(
                onEnter: (_) {
                  _wait?.cancel();
                  _next = null;
                },
                child: KeyedSubtree(
                  key: _sub,
                  child: _Board(
                    children: [
                      for (final (j, sub) in widget.items[more].items.indexed)
                        _Line(
                          key: sub.key,
                          item: sub,
                          focus: j == 0 ? _first : null,
                          onTap: () => _choose(sub),
                          onLeft: () {
                            _toggle(more);
                            final row = _rows[more]?.currentContext;
                            if (row != null) Focus.of(row).previousFocus();
                          },
                        ),
                    ],
                  ),
                ),
              ),
            ),
        ],
      );
    },
  );
}

class _Board extends StatelessWidget {
  const _Board({required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      container: true,
      explicitChildNodes: true,
      child: DecoratedBox(
        decoration: AppTheme.cardDecoration(context),
        child: NrClip(
          child: Material(
            color: c.card.withValues(alpha: 0),
            child: SingleChildScrollView(
              primary: false,
              padding: const EdgeInsets.symmetric(vertical: s8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: children,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({
    super.key,
    required this.item,
    required this.onTap,
    this.open,
    this.inset = false,
    this.autofocus = false,
    this.focus,
    this.onHover,
    this.onRight,
    this.onLeft,
  });
  final NrMenuItem item;
  final bool? open;
  final bool inset;
  final bool autofocus;
  final FocusNode? focus;
  final VoidCallback onTap;
  final ValueChanged<PointerEvent>? onHover;
  final VoidCallback? onRight;
  final VoidCallback? onLeft;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final on = item.onTap != null || open != null;
    final ink = !on
        ? c.text2
        : item.danger
        ? c.failed
        : c.text;
    return MouseRegion(
      onEnter: onHover,
      onHover: onHover,
      child: CallbackShortcuts(
        bindings: {
          const SingleActivator(LogicalKeyboardKey.arrowRight): ?onRight,
          const SingleActivator(LogicalKeyboardKey.arrowLeft): ?onLeft,
        },
        child: Semantics(
          container: true,
          button: true,
          enabled: on,
          expanded: open,
          child: Ink(
            color: open == true ? c.soft : null,
            child: InkWell(
              autofocus: autofocus,
              focusNode: focus,
              focusColor: c.selected,
              onTap: on ? onTap : null,
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48),
                child: Padding(
                  padding: EdgeInsetsDirectional.fromSTEB(
                    inset ? s32 : s16,
                    s8,
                    s16,
                    s8,
                  ),
                  child: Row(
                    children: [
                      if (item.icon != null) ...[
                        LucideIcon(item.icon!, size: s24, color: ink),
                        const SizedBox(width: s12),
                      ],
                      Expanded(
                        child: Text(
                          item.label,
                          style: NrType.text.style(color: ink),
                        ),
                      ),
                      if (item.shortcut != null) ...[
                        const SizedBox(width: s8),
                        NrShortcutHint(item.shortcut!),
                      ],
                      if (item.selected)
                        LucideIcon('check', size: s16, color: c.link),
                      if (open != null)
                        LucideIcon('chevron-right', size: s16, color: c.text2),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
