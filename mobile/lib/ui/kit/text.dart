import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import '../theme.dart';

/// A headline whose lines are about equally long, so that no single word is
/// left on the last one. Also with large text.
class NrHeadline extends StatelessWidget {
  const NrHeadline(
    this.text, {
    super.key,
    this.type = NrType.display,
    this.color,
    this.textAlign,
    this.header = true,
  });
  final String text;

  /// `display` once per screen, else `title`.
  final NrType type;
  final Color? color;
  final TextAlign? textAlign;

  /// TalkBack jumps from heading to heading.
  final bool header;

  @override
  Widget build(BuildContext context) => Semantics(
    header: header,
    child: NrBalanced(
      child: Text(
        text,
        textAlign: textAlign,
        style: type.style(color: color ?? NrColors.of(context).text),
      ),
    ),
  );
}

/// Lays the text in [child] out as narrow as it can be without taking one more
/// line.
class NrBalanced extends SingleChildRenderObjectWidget {
  const NrBalanced({super.key, required Widget super.child});

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderBalanced();
}

class _RenderBalanced extends RenderProxyBox {
  BoxConstraints _narrow(BoxConstraints box) {
    final child = this.child!;
    final widest = child.getMaxIntrinsicWidth(double.infinity);
    if (!box.hasBoundedWidth || widest <= box.maxWidth) return box.loosen();
    final height = child.getMaxIntrinsicHeight(box.maxWidth);
    var low = child.getMinIntrinsicWidth(double.infinity).ceilToDouble();
    var high = box.maxWidth;
    // A single very long word already fills the width.
    if (low >= high) return box.loosen();
    while (high - low > 1) {
      final middle = (low + high) / 2;
      if (child.getMaxIntrinsicHeight(middle) > height) {
        low = middle;
      } else {
        high = middle;
      }
    }
    return box.loosen().copyWith(maxWidth: high.ceilToDouble());
  }

  @override
  Size computeDryLayout(BoxConstraints constraints) =>
      constraints.constrain(child!.getDryLayout(_narrow(constraints)));

  @override
  void performLayout() {
    child!.layout(_narrow(constraints), parentUsesSize: true);
    size = constraints.constrain(child!.size);
  }
}
