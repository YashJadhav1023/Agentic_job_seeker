import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import '../theme.dart';

/// Stands for words that are not known yet in an [NrSkeletonOf]. Only its
/// length counts. It is never painted and never read out.
String nrFake(int letters) =>
    [for (var i = 1; i <= letters; i++) i % 6 == 0 ? ' ' : 'e'].join();

/// The real layout in still grey shapes. Build the same widgets as for real
/// data, with [nrFake] for the words: they are laid out but not painted, so
/// nothing moves when the data arrives.
///
/// ```dart
/// NrSkeletonOf(
///   child: NrGroup(children: [
///     for (var i = 0; i < 3; i++)
///       NrListRow(icon: 'mail', title: nrFake(18), subtitle: nrFake(24)),
///   ]),
/// )
/// ```
class NrSkeletonOf extends StatelessWidget {
  const NrSkeletonOf({super.key, required this.child, this.label = 'Loading'});
  final Widget child;
  final String label;

  /// Inside a skeleton: a part draws no control of its own.
  static bool active(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_BoneScope>() != null;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      container: true,
      label: label,
      child: ExcludeSemantics(
        child: ExcludeFocus(
          child: IgnorePointer(
            child: TickerMode(
              enabled: false,
              child: _BoneScope(
                child: _Skeleton(
                  bone: c.bone,
                  surfaces: {
                    c.card,
                    c.ground,
                    c.panel,
                    c.confirmedSoft,
                    c.needsYouSoft,
                  },
                  child: child,
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _BoneScope extends InheritedWidget {
  const _BoneScope({required super.child});
  @override
  bool updateShouldNotify(_BoneScope old) => false;
}

/// Marks a whole control, such as a button or a switch, that becomes one block
/// in a skeleton. Anywhere else it does nothing.
class NrBone extends SingleChildRenderObjectWidget {
  const NrBone({
    super.key,
    this.shape = const StadiumBorder(),
    this.keep = false,
    super.child,
  });
  final ShapeBorder shape;

  /// Stays as it is, such as the line of the N without its filled part.
  final bool keep;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderBone(shape, keep);

  @override
  void updateRenderObject(BuildContext context, RenderObject renderObject) =>
      (renderObject as _RenderBone)
        ..shape = shape
        ..keep = keep;
}

class _RenderBone extends RenderProxyBox {
  _RenderBone(this.shape, this.keep);
  ShapeBorder shape;
  bool keep;
}

class _Skeleton extends SingleChildRenderObjectWidget {
  const _Skeleton({
    required this.bone,
    required this.surfaces,
    required super.child,
  });
  final Color bone;
  final Set<Color> surfaces;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderSkeleton(bone, surfaces);

  @override
  void updateRenderObject(BuildContext context, _RenderSkeleton renderObject) =>
      renderObject
        ..bone = bone
        ..surfaces = surfaces
        ..markNeedsPaint();
}

/// Walks over what was laid out and paints a block for each line of text, tile
/// and control. Surfaces and hairlines are painted as they are.
class _RenderSkeleton extends RenderProxyBox {
  _RenderSkeleton(this.bone, this.surfaces);
  Color bone;
  Set<Color> surfaces;

  @override
  void paint(PaintingContext context, Offset offset) {
    void visit(RenderObject node) {
      if (node is RenderOffstage && node.offstage) return;
      if (node is! RenderBox) return node.visitChildren(visit);
      if (!node.hasSize || node.size.isEmpty) return;
      // Only moves between this and the node; nothing in the app turns.
      final at = offset + node.localToGlobal(Offset.zero, ancestor: this);
      final rect = at & node.size;
      final canvas = context.canvas;
      void block(ShapeBorder shape, [Rect? area]) => canvas.drawPath(
        shape.getOuterPath(area ?? rect),
        Paint()..color = bone,
      );
      switch (node) {
        case _RenderBone(keep: true):
          return context.paintChild(node, at);
        case _RenderBone(:final shape):
          return block(shape);
        case RenderParagraph():
          return _lines(node, at, canvas);
        case RenderImage():
          return block(nrShape(NrRadius.tile));
        case RenderCustomPaint():
          // Icons say nothing here.
          return node.visitChildren(visit);
        case RenderPhysicalShape(:final color, :final clipper):
          if (color.a > 0) {
            canvas.drawPath(
              (clipper?.getClip(node.size) ?? (Path()..addRect(rect))).shift(
                clipper == null ? Offset.zero : at,
              ),
              Paint()..color = surfaces.contains(color) ? color : bone,
            );
            if (!surfaces.contains(color)) return;
          }
        case RenderDecoratedBox(:final decoration):
          final (color, shape) = switch (decoration) {
            ShapeDecoration(:final color, :final shape) => (color, shape),
            BoxDecoration(:final color, :final borderRadius) => (
              color,
              RoundedRectangleBorder(borderRadius: borderRadius ?? .zero)
                  as ShapeBorder,
            ),
            _ => (null, null),
          };
          if (color != null && color.a > 0 && !surfaces.contains(color)) {
            return block(shape!);
          }
          decoration
              .createBoxPainter(() {})
              .paint(canvas, at, ImageConfiguration(size: node.size));
        default:
      }
      node.visitChildren(visit);
    }

    visitChildren(visit);
  }

  void _lines(RenderParagraph text, Offset at, Canvas canvas) {
    final length = text.text.toPlainText().length;
    if (length == 0) return;
    final rows = <double, Rect>{};
    for (final box in text.getBoxesForSelection(
      TextSelection(baseOffset: 0, extentOffset: length),
    )) {
      final rect = box.toRect();
      rows.update(
        rect.top.roundToDouble(),
        (r) => r.expandToInclude(rect),
        ifAbsent: () => rect,
      );
    }
    for (final row in rows.values) {
      final height = math.max(8.0, row.height * .62);
      final line = Rect.fromLTWH(
        row.left,
        row.center.dy - height / 2,
        row.width,
        height,
      ).shift(at);
      canvas.drawPath(
        nrShape(math.min(NrRadius.tile, height / 2)).getOuterPath(line),
        Paint()..color = bone,
      );
    }
  }

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) =>
      false;
}

/// Shows [skeleton] while [loading], without a flash: it comes only after a
/// short wait, and then stays long enough to be seen.
class NrLoading extends StatefulWidget {
  const NrLoading({
    super.key,
    required this.loading,
    required this.skeleton,
    required this.child,
  });
  final bool loading;
  final Widget skeleton;

  /// Called only when the data is there.
  final WidgetBuilder child;

  @override
  State<NrLoading> createState() => _NrLoadingState();
}

class _NrLoadingState extends State<NrLoading> {
  /// The skeleton is on screen.
  bool _shown = false;

  /// It has not been on screen long enough.
  bool _held = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    if (widget.loading) _wait();
  }

  @override
  void didUpdateWidget(NrLoading old) {
    super.didUpdateWidget(old);
    if (widget.loading == old.loading) return;
    if (widget.loading) {
      if (!_held) _wait();
    } else if (!_held) {
      _timer?.cancel();
      _shown = false;
    }
  }

  void _wait() {
    _timer?.cancel();
    _timer = Timer(NrMotion.boneDelay, () {
      if (!mounted || !widget.loading) return;
      setState(() => _shown = _held = true);
      _timer = Timer(NrMotion.boneHold, () {
        if (!mounted) return;
        setState(() {
          _held = false;
          if (!widget.loading) _shown = false;
        });
      });
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final bones = _shown && (widget.loading || _held);
    return AnimatedSwitcher(
      duration: NrMotion.toggle.fade(context),
      layoutBuilder: (now, before) =>
          Stack(alignment: Alignment.topCenter, children: [...before, ?now]),
      child: bones
          ? KeyedSubtree(key: const ValueKey('bones'), child: widget.skeleton)
          : widget.loading
          // Nothing for a moment, but it keeps the room and is read out.
          ? Visibility(
              key: const ValueKey('wait'),
              visible: false,
              maintainSize: true,
              maintainState: true,
              maintainAnimation: true,
              maintainSemantics: true,
              child: widget.skeleton,
            )
          : KeyedSubtree(
              key: const ValueKey('there'),
              child: widget.child(context),
            ),
    );
  }
}
