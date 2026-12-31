import 'package:flutter/material.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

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
        padding: const EdgeInsets.all(s16),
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
                    dimension: s24,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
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
                    size: s24,
                    color: ink,
                  ),
                const SizedBox(width: s16),
                Expanded(
                  child: Text(text, style: nrType(context, NrType.text)),
                ),
              ],
            ),
            if (actions.isNotEmpty) ...[
              const SizedBox(height: s16),
              Wrap(spacing: s8, runSpacing: s8, children: actions),
            ],
          ],
        ),
      ),
    );
  }
}
