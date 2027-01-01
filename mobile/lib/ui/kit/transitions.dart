import 'dart:ui' show lerpDouble;

import 'package:flutter/material.dart';

import '../theme.dart';

/// The movement between pages: a short fade with 8 of travel. A page that was
/// opened with [nrOpenFrom] grows out of the row that was tapped, and goes back
/// into it. While the owner swipes back on Android 14 and newer, the page
/// follows the finger ([PredictiveBackPageTransitionsBuilder]).
class NrPageTransitionsBuilder extends PageTransitionsBuilder {
  const NrPageTransitionsBuilder();

  static const _predictive = PredictiveBackPageTransitionsBuilder();

  @override
  Duration get transitionDuration => NrMotion.page.full;

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) {
    final still = nrStill(context);
    final swiping = route.popGestureInProgress && !still;
    // The swipe has its own movement. Only one of the two may run.
    return _predictive.buildTransitions(
      route,
      context,
      swiping ? animation : kAlwaysCompleteAnimation,
      swiping ? secondaryAnimation : kAlwaysDismissedAnimation,
      swiping
          ? child
          : _NrPageMotion(
              animation: animation,
              from: _NrOrigin.of(route),
              still: still,
              child: child,
            ),
    );
  }
}

class _NrPageMotion extends StatelessWidget {
  const _NrPageMotion({
    required this.animation,
    required this.from,
    required this.still,
    required this.child,
  });
  final Animation<double> animation;
  final Rect? from;
  final bool still;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (still) {
      // At most 100 of the 200 ms, and nothing moves.
      return FadeTransition(
        opacity: animation.drive(CurveTween(curve: const Interval(.5, 1))),
        child: child,
      );
    }
    final t = animation.drive(CurveTween(curve: NrMotion.page.curve));
    final from = this.from;
    if (from != null) return _Container(from: from, t: t, child: child);
    return FadeTransition(
      opacity: t,
      child: AnimatedBuilder(
        animation: t,
        builder: (context, child) => Transform.translate(
          offset: Offset(0, NrMotion.pageTravel * (1 - t.value)),
          child: child,
        ),
        child: child,
      ),
    );
  }
}

/// The row becomes the page: one surface that grows, while the page fades in
/// on it.
class _Container extends StatelessWidget {
  const _Container({required this.from, required this.t, required this.child});
  final Rect from;
  final Animation<double> t;
  final Widget child;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) => AnimatedBuilder(
      animation: t,
      child: RepaintBoundary(child: child),
      builder: (context, child) {
        final v = t.value;
        final full = Offset.zero & box.biggest;
        final now = Rect.lerp(from, full, v)!;
        return Stack(
          children: [
            Positioned.fromRect(
              rect: now,
              child: NrClip(
                radius: lerpDouble(NrRadius.card, 0, v)!,
                child: ColoredBox(
                  color: NrColors.of(context).card,
                  child: OverflowBox(
                    alignment: Alignment.topLeft,
                    minWidth: full.width,
                    maxWidth: full.width,
                    minHeight: full.height,
                    maxHeight: full.height,
                    child: Transform.scale(
                      alignment: Alignment.topLeft,
                      scale: now.width / full.width,
                      child: Opacity(
                        opacity: const Interval(.2, .8).transform(v),
                        child: child,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    ),
  );
}

/// Where a page came from. Kept with its route, for the way back.
abstract final class _NrOrigin {
  static final _of = Expando<Rect>();
  static final _seen = Expando<bool>();
  static Rect? _next;

  static Rect? of(PageRoute<dynamic> route) {
    if (_seen[route] != true) {
      _seen[route] = true;
      final next = _next;
      if (next != null && !route.isFirst) {
        _next = null;
        final box = route.navigator?.context.findRenderObject();
        if (box is RenderBox && box.attached) {
          _of[route] = box.globalToLocal(next.topLeft) & next.size;
        }
      }
    }
    return _of[route];
  }
}

/// Opens a page out of the row that was tapped. [row] is the context of the
/// row or card itself; [open] pushes the page, also through go_router:
/// `nrOpenFrom(context, () => context.push('/runs/7'))`.
T nrOpenFrom<T>(BuildContext row, T Function() open) {
  final box = row.findRenderObject();
  _NrOrigin._next = box is RenderBox && box.attached && box.hasSize
      ? box.localToGlobal(Offset.zero) & box.size
      : null;
  // Only the page that opens now may take it.
  WidgetsBinding.instance.addPostFrameCallback(
    (_) => WidgetsBinding.instance.addPostFrameCallback(
      (_) => _NrOrigin._next = null,
    ),
  );
  return open();
}

/// The open tab, with a short fade through when it changes. All tabs stay
/// built, so a tab is there before the tap. Give it the children of a
/// `StatefulShellRoute` (`navigatorContainerBuilder`).
class NrTabStack extends StatefulWidget {
  const NrTabStack({super.key, required this.index, required this.children});
  final int index;
  final List<Widget> children;

  @override
  State<NrTabStack> createState() => _NrTabStackState();
}

class _NrTabStackState extends State<NrTabStack>
    with SingleTickerProviderStateMixin {
  late final _in = AnimationController(
    vsync: this,
    duration: NrMotion.menu.full,
    value: 1,
  );

  @override
  void didUpdateWidget(NrTabStack old) {
    super.didUpdateWidget(old);
    if (old.index == widget.index) return;
    if (nrStill(context)) {
      _in.value = 1;
    } else {
      _in.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _in.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(
    fit: StackFit.expand,
    children: [
      for (final (i, child) in widget.children.indexed)
        Offstage(
          offstage: i != widget.index,
          child: TickerMode(
            enabled: i == widget.index,
            child: FadeTransition(
              opacity: i == widget.index
                  ? _in.drive(CurveTween(curve: NrMotion.menu.curve))
                  : kAlwaysCompleteAnimation,
              child: child,
            ),
          ),
        ),
    ],
  );
}
