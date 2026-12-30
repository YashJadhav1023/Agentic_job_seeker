import 'package:flutter/material.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

/// Letter tile for an account: its own colour once linked, quiet until then.
/// Decorative, so the account name must stand next to it.
class AccountMark extends StatelessWidget {
  const AccountMark(
    this.letters, {
    super.key,
    required this.color,
    required this.active,
  });
  final String letters;

  /// Dark enough for white text in both themes.
  final Color color;
  final bool active;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Container(
      width: 40,
      height: 40,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: active ? color : AppTheme.bgOf(context),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        letters,
        textScaler: TextScaler.noScaling,
        style: nrText(
          context,
          size: 15,
          weight: FontWeight.w800,
          height: 1,
          color: active ? Colors.white : AppTheme.textMutedOf(context),
        ),
      ),
    ),
  );
}

/// [NrListRow] with a status or action on the right. With large text that
/// part moves under the words, so names are never broken in the middle.
class StatusRow extends StatelessWidget {
  const StatusRow({
    super.key,
    required this.leading,
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.onTap,
  });
  final Widget leading;
  final String title;
  final String subtitle;
  final Widget? trailing;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final trailing = this.trailing;
    if (trailing == null || MediaQuery.textScalerOf(context).scale(10) <= 12) {
      return NrListRow(
        leading: leading,
        title: title,
        subtitle: subtitle,
        subtitleMaxLines: 5,
        trailing: trailing ?? const SizedBox.shrink(),
        onTap: onTap,
      );
    }
    return Material(
      type: MaterialType.transparency,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              leading,
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: nrText(
                        context,
                        size: 15,
                        weight: FontWeight.w600,
                        height: 1.35,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      subtitle,
                      style: nrText(
                        context,
                        size: 13,
                        color: AppTheme.textMutedOf(context),
                      ),
                    ),
                    const SizedBox(height: 8),
                    trailing,
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// What just happened, read aloud when it appears. [busy] swaps the icon for
/// a spinner; [actions] sit under the text.
class NrNotice extends StatelessWidget {
  const NrNotice(
    this.text, {
    super.key,
    required this.tone,
    this.busy = false,
    this.actions = const [],
  });
  final String text;
  final NrTone tone;
  final bool busy;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final (fill, ink) = nrToneColors(context, tone);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (busy)
                  SizedBox.square(
                    dimension: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.4,
                      color: ink,
                    ),
                  )
                else
                  LucideIcon(
                    switch (tone) {
                      NrTone.success => 'circle-check',
                      NrTone.neutral || NrTone.info => 'info',
                      _ => 'circle-alert',
                    },
                    size: 20,
                    color: ink,
                  ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    text,
                    style: nrText(
                      context,
                      size: 14,
                      weight: FontWeight.w500,
                      height: 1.42,
                      color: ink,
                    ),
                  ),
                ),
              ],
            ),
            if (actions.isNotEmpty) ...[
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: actions),
            ],
          ],
        ),
      ),
    );
  }
}
