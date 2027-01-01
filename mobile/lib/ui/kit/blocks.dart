import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nr_kit.dart' show NrTone;
import 'text.dart';

/// A block for the one thing on a page that is stopped or needs the owner: a
/// sign-in with a time limit, a paused service, a broken step. The sentence
/// says what happened, [NrButton]s what he can do.
class NrBlock extends StatelessWidget {
  const NrBlock({
    super.key,
    required this.title,
    this.message,
    this.emphasis,
    this.tone = NrTone.needsYou,
    this.icon,
    this.child,
    this.actions = const [],
    this.overline,
    this.titleType = NrType.title,
  });

  final String title;
  final String? message;

  /// The part of [message] that matters most, in the colour of the tone and at
  /// its end: "8 min left".
  final String? emphasis;

  /// `needsYou` only when the owner must act, `danger` only for a real
  /// failure, else `neutral`.
  final NrTone tone;
  final String? icon;
  final Widget? child;

  /// The main one first. One under the other.
  final List<Widget> actions;

  /// Kept for old calls: a widget above the title.
  final Widget? overline;
  final NrType titleType;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final (fill, ink) = switch (tone) {
      NrTone.needsYou => (c.needsYouSoft, c.needsYouText),
      NrTone.danger => (c.failedSoft, c.failed),
      NrTone.success => (c.confirmedSoft, c.confirmed),
      NrTone.neutral || NrTone.info => (c.soft, c.link),
    };
    final words = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        NrHeadline(title, type: titleType),
        if (message != null || emphasis != null) ...[
          const SizedBox(height: s4),
          Text.rich(
            TextSpan(
              style: NrType.text.style(color: c.text),
              children: [
                if (message != null) TextSpan(text: message),
                if (emphasis != null) ...[
                  if (message != null) const TextSpan(text: ' '),
                  TextSpan(
                    text: emphasis,
                    style: NrType.text.style(strong: true, color: ink),
                  ),
                ],
              ],
            ),
          ),
        ],
      ],
    );
    return DecoratedBox(
      decoration: ShapeDecoration(color: fill, shape: nrShape(NrRadius.card)),
      child: Padding(
        padding: const EdgeInsets.all(s16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (overline != null) ...[overline!, const SizedBox(height: s8)],
            if (icon == null)
              words
            else
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  LucideIcon(icon!, size: s24, color: ink),
                  const SizedBox(width: s12),
                  Expanded(child: words),
                ],
              ),
            if (child != null) ...[const SizedBox(height: s12), child!],
            for (final (i, action) in actions.indexed) ...[
              SizedBox(height: i == 0 ? s16 : s4),
              action,
            ],
          ],
        ),
      ),
    );
  }
}

/// A quiet remark: what an answer is used for, what a form can still ask.
class NrNote extends StatelessWidget {
  const NrNote({
    super.key,
    this.title,
    required this.message,
    this.icon = 'info',
    this.tone = NrTone.neutral,
    this.action,
  });
  final String? title;
  final String message;
  final String icon;
  final NrTone tone;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final (fill, ink) = switch (tone) {
      NrTone.needsYou => (c.needsYouSoft, c.needsYouText),
      NrTone.danger => (c.failedSoft, c.failed),
      NrTone.success => (c.confirmedSoft, c.confirmed),
      NrTone.neutral || NrTone.info => (c.soft, c.link),
    };
    return DecoratedBox(
      decoration: ShapeDecoration(
        color: fill,
        shape: nrShape(NrRadius.control),
      ),
      child: Padding(
        padding: const EdgeInsets.all(s12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            LucideIcon(icon, size: s24, color: ink),
            const SizedBox(width: s12),
            Expanded(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (title != null)
                    Text(
                      title!,
                      style: NrType.text.style(strong: true, color: c.text),
                    ),
                  Padding(
                    padding: EdgeInsets.symmetric(
                      vertical: title == null ? s4 : 0,
                    ),
                    child: Text(
                      message,
                      style: NrType.small.style(color: c.text2),
                    ),
                  ),
                  if (action != null) ...[const SizedBox(height: s4), action!],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The sentence above a button that sends something for good. It is never left
/// out and never shortened.
class NrWarning extends StatelessWidget {
  const NrWarning(this.text, {super.key, this.strong, this.icon = 'send'});

  /// "This sends a real application."
  final String text;

  /// "You cannot take it back."
  final String? strong;
  final String icon;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return MergeSemantics(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          LucideIcon(icon, size: s24, color: c.link),
          const SizedBox(width: s12),
          Expanded(
            child: Text.rich(
              TextSpan(
                style: NrType.text.style(color: c.text),
                children: [
                  TextSpan(text: text),
                  if (strong != null)
                    TextSpan(
                      text: ' $strong',
                      style: NrType.text.style(strong: true, color: c.text),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
