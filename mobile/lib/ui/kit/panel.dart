import 'package:flutter/material.dart';

import '../theme.dart';
import 'line.dart';
import 'skeleton.dart';
import 'text.dart';

enum NrPanelTone {
  normal,

  /// Only for a result the server says is proven.
  confirmed,

  /// "Please check" and "not confirmed".
  needsYou,
}

Color nrPanelColor(BuildContext context, NrPanelTone tone) {
  final c = NrColors.of(context);
  return switch (tone) {
    NrPanelTone.normal => c.panel,
    NrPanelTone.confirmed => c.confirmedSoft,
    NrPanelTone.needsYou => c.needsYouSoft,
  };
}

/// The coloured top with the one sentence of a page. Give it to `NrPage.panel`:
/// it then runs behind the status bar and the header. In a sheet put it first.
class NrPanel extends StatelessWidget {
  const NrPanel({
    super.key,
    this.headline,
    this.line,
    this.text,
    this.children = const [],
    this.tone = NrPanelTone.normal,
    this.top = 0,
    this.maxWidth = 720,
    this.loading = false,
  });

  /// "6 things need you. Applying continues." Once per screen.
  final String? headline;
  final NrLine? line;

  /// One or two sentences under it.
  final String? text;

  /// Under that: [NrLineWords], the one main button, a second one.
  final List<Widget> children;
  final NrPanelTone tone;

  /// Room for what lies over the panel. `NrPage` sets it.
  final double top;
  final double maxWidth;

  /// The words are [nrFake] and show as grey shapes. The line of the N stays:
  /// leave its numbers out.
  final bool loading;

  /// The same panel below a header of this height.
  NrPanel under(double top, double maxWidth) => NrPanel(
    key: key,
    headline: headline,
    line: line,
    text: text,
    tone: tone,
    top: top,
    maxWidth: maxWidth,
    loading: loading,
    children: children,
  );

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    Widget inset(Widget child) => Padding(
      padding: const EdgeInsets.symmetric(horizontal: s16),
      child: child,
    );
    final line = this.line;
    Widget content = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (headline != null) inset(NrHeadline(headline!)),
        if (line != null)
          Padding(
            padding: const EdgeInsetsDirectional.only(end: s16),
            child: line,
          ),
        if (text != null) ...[
          SizedBox(height: line == null ? s8 : s12),
          inset(Text(text!, style: NrType.text.style(color: c.text2))),
        ],
        for (final (i, child) in children.indexed) ...[
          SizedBox(height: i == 0 ? s12 : s8),
          inset(child),
        ],
      ],
    );
    if (loading) content = NrSkeletonOf(child: content);
    return Material(
      color: nrPanelColor(context, tone),
      shape: nrShapeOf(
        const BorderRadius.vertical(bottom: Radius.circular(NrRadius.sheet)),
      ),
      child: Center(
        heightFactor: 1,
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: maxWidth),
          child: Padding(
            padding: EdgeInsets.only(top: top + s4, bottom: s16),
            child: content,
          ),
        ),
      ),
    );
  }
}
