import 'package:flutter/material.dart';

import '../theme.dart';

/// Shows a 2 dp ring round [child] while it, or something in it, has the focus
/// of a keyboard. Never after a touch.
class NrFocusRing extends StatefulWidget {
  const NrFocusRing({super.key, required this.shape, required this.child});
  final OutlinedBorder shape;
  final Widget child;

  @override
  State<NrFocusRing> createState() => _NrFocusRingState();
}

class _NrFocusRingState extends State<NrFocusRing> {
  bool _focused = false;

  void _mode(FocusHighlightMode mode) {
    if (mounted && _focused) setState(() {});
  }

  @override
  void initState() {
    super.initState();
    FocusManager.instance.addHighlightModeListener(_mode);
  }

  @override
  void dispose() {
    FocusManager.instance.removeHighlightModeListener(_mode);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final show =
        _focused &&
        FocusManager.instance.highlightMode == FocusHighlightMode.traditional;
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      includeSemantics: false,
      onFocusChange: (on) => setState(() => _focused = on),
      child: DecoratedBox(
        position: DecorationPosition.foreground,
        decoration: ShapeDecoration(
          shape: show
              ? widget.shape.copyWith(
                  side: BorderSide(
                    color: NrColors.of(context).text,
                    width: 2,
                    strokeAlign: BorderSide.strokeAlignOutside,
                  ),
                )
              : widget.shape.copyWith(side: BorderSide.none),
        ),
        child: widget.child,
      ),
    );
  }
}

/// A small drawing with a touch area of at least 48 by 48, of which neighbours
/// must not take a part: leave them no less room than this widget asks for.
class NrTarget extends StatelessWidget {
  const NrTarget({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: const BoxConstraints(minWidth: s48, minHeight: s48),
    child: Center(widthFactor: 1, heightFactor: 1, child: child),
  );
}
