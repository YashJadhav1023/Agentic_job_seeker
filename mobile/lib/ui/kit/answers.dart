import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nr_kit.dart'
    show NrChoice, nrLargeText, nrTextWidth, nrVeryLargeText;
import 'focus.dart';

/// Answers to choose from, one under the other. Nothing is chosen for the
/// owner: pass an empty [selected] until he has tapped.
class NrAnswers<T> extends StatelessWidget {
  const NrAnswers({
    super.key,
    required this.choices,
    required this.selected,
    required this.onSelected,
    this.multi = false,
  });
  final List<NrChoice<T>> choices;
  final Set<T> selected;

  /// The answer that was tapped. With [multi] it turns on or off. Null while
  /// the answer is being saved.
  final ValueChanged<T>? onSelected;
  final bool multi;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final (i, choice) in choices.indexed) ...[
        if (i > 0) const SizedBox(height: s8),
        NrAnswer(
          key: choice.key,
          label: choice.label,
          detail: choice.detail,
          multi: multi,
          selected: selected.contains(choice.value),
          onTap: onSelected == null ? null : () => onSelected!(choice.value),
        ),
      ],
    ],
  );
}

/// One answer, 56 high, with its mark at the end.
class NrAnswer extends StatelessWidget {
  const NrAnswer({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.detail,
    this.multi = false,
  });
  final String label;
  final String? detail;
  final bool selected;
  final bool multi;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    void tap() {
      HapticFeedback.selectionClick();
      onTap!();
    }

    return Semantics(
      container: true,
      enabled: onTap != null,
      checked: selected,
      inMutuallyExclusiveGroup: !multi,
      label: detail == null ? label : '$label. $detail',
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: NrFocusRing(
        shape: nrShape(NrRadius.control),
        child: Material(
          color: selected ? c.selected : c.card,
          shape: nrShape(
            NrRadius.control,
            side: BorderSide(
              color: selected ? c.selectedEdge : c.controlEdge,
              width: selected ? 2 : 1,
            ),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap == null ? null : tap,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: s56),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: s16,
                  vertical: s8,
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            label,
                            style: NrType.text.style(
                              strong: selected,
                              color: onTap == null && !selected
                                  ? c.text2
                                  : c.text,
                            ),
                          ),
                          if (detail != null)
                            Text(
                              detail!,
                              style: NrType.small.style(color: c.text2),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(width: s12),
                    _Mark(selected: selected, multi: multi),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Mark extends StatelessWidget {
  const _Mark({required this.selected, required this.multi});
  final bool selected;
  final bool multi;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final edge = BorderSide(
      color: selected ? c.selectedEdge : c.controlEdge,
      width: selected && !multi ? 7 : 2,
    );
    return AnimatedContainer(
      duration: NrMotion.toggle.of(context),
      width: 22,
      height: 22,
      alignment: Alignment.center,
      decoration: ShapeDecoration(
        color: selected && multi ? c.button : c.card,
        shape: multi
            ? nrShape(NrRadius.inside(NrRadius.control, 5), side: edge)
            : CircleBorder(side: edge),
      ),
      child: selected && multi
          ? LucideIcon('check', size: 14, color: c.onButton, strokeWidth: 3)
          : null,
    );
  }
}

/// Two or three short choices side by side, such as "Best match" and "Newest".
/// Words that do not fit make it a list of [NrAnswers].
class NrSegments<T> extends StatelessWidget {
  const NrSegments({
    super.key,
    required this.choices,
    required this.selected,
    required this.onSelected,
  });
  final List<NrChoice<T>> choices;
  final T? selected;
  final ValueChanged<T>? onSelected;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final n = choices.length;
      final room = (box.maxWidth - s8 - s4 * (n - 1)) / n;
      final style = NrType.text.style(strong: true);
      // The words decide. The tick comes only where there is room for it.
      final fits = choices.every(
        (c) =>
            c.detail == null &&
            nrTextWidth(context, c.label, style) + s8 <= room,
      );
      final marked = choices.every(
        (c) => nrTextWidth(context, c.label, style) + s24 + s8 <= room,
      );
      if (!fits || n > 3) {
        return NrAnswers<T>(
          choices: choices,
          selected: {?selected},
          onSelected: onSelected,
        );
      }
      final c = NrColors.of(context);
      return DecoratedBox(
        decoration: ShapeDecoration(
          color: c.soft,
          shape: nrShape(NrRadius.card),
        ),
        child: Padding(
          padding: const EdgeInsets.all(s4),
          child: Row(
            spacing: s4,
            children: [
              for (final choice in choices)
                Expanded(
                  child: NrSegment(
                    key: choice.key,
                    label: choice.label,
                    selected: choice.value == selected,
                    onTap: onSelected == null
                        ? null
                        : () => onSelected!(choice.value),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      spacing: s8,
                      children: [
                        if (marked &&
                            (choice.icon != null || choice.value == selected))
                          LucideIcon(
                            choice.icon ?? 'check',
                            size: s16,
                            color: choice.value == selected ? c.link : c.text,
                          ),
                        Text(
                          choice.label,
                          maxLines: 1,
                          style: style.copyWith(
                            color: choice.value == selected ? c.link : c.text,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      );
    },
  );
}

/// One part of a segmented control: 48 high on a soft track of corner 16, so
/// its own corner is 16 - 4.
class NrSegment extends StatelessWidget {
  const NrSegment({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    required this.child,
    this.minHeight = s48,
  });

  /// What TalkBack says.
  final String label;
  final bool selected;
  final VoidCallback? onTap;
  final Widget child;
  final double minHeight;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final corner = NrRadius.inside(NrRadius.card, s4);
    void tap() {
      HapticFeedback.selectionClick();
      onTap!();
    }

    return Semantics(
      container: true,
      button: true,
      selected: selected,
      enabled: onTap != null,
      inMutuallyExclusiveGroup: true,
      label: label,
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: NrFocusRing(
        shape: nrShape(corner),
        child: AnimatedContainer(
          duration: NrMotion.toggle.of(context),
          curve: NrMotion.toggle.curve,
          decoration: ShapeDecoration(
            color: selected ? c.card : c.card.withValues(alpha: 0),
            shape: nrShape(
              corner,
              side: BorderSide(
                color: selected
                    ? c.selectedEdge
                    : c.selectedEdge.withValues(alpha: 0),
                width: 2,
              ),
            ),
          ),
          child: Material(
            type: MaterialType.transparency,
            child: InkWell(
              customBorder: nrShape(corner),
              onTap: onTap == null ? null : tap,
              child: ConstrainedBox(
                constraints: BoxConstraints(minHeight: minHeight),
                child: Padding(
                  padding: EdgeInsets.symmetric(
                    vertical: nrLargeText(context) ? s8 : s4,
                  ),
                  child: Center(heightFactor: 1, child: child),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Chips of different kinds on one line that scrolls, such as the active
/// filters of a list. It reaches the edges of the page; with very large text the
/// chips wrap instead.
class NrChipRow extends StatelessWidget {
  const NrChipRow({super.key, required this.children, this.bleed = s16});
  final List<Widget> children;

  /// Margin of the page that the row scrolls into. 0 inside a card.
  final double bleed;

  @override
  Widget build(BuildContext context) {
    if (nrVeryLargeText(context)) {
      return Wrap(spacing: s8, children: children);
    }
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      clipBehavior: bleed == 0 ? Clip.hardEdge : Clip.none,
      child: Row(
        children: [
          for (final (i, child) in children.indexed) ...[
            if (i > 0) const SizedBox(width: s8),
            child,
          ],
        ],
      ),
    );
  }
}
