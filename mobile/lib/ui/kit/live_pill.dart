import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import 'focus.dart';
import 'slide.dart';
import 'states.dart';

/// The running task in one small pill at the top of the app. It opens the task
/// and can be swiped away. Facts come from the server; when it was not heard,
/// [lastSeen] is set and the pill no longer claims that anything runs.
class NrLivePill extends StatelessWidget {
  const NrLivePill({
    super.key,
    required this.taskId,
    required this.words,
    required this.spoken,
    required this.onOpen,
    required this.onDismiss,
    this.lastSeen,
    this.needsYou = false,
  });

  /// Swiped away is this task, not the next one.
  final String taskId;

  /// Short: "8 of 15".
  final String words;

  /// "Applying on LinkedIn, 8 of 15 finished".
  final String spoken;
  final VoidCallback onOpen;
  final VoidCallback onDismiss;
  final DateTime? lastSeen;
  final bool needsYou;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final seen = lastSeen;
    final old = seen == null ? null : 'Last seen ${nrClock(context, seen)}';
    final (fill, ink) = needsYou && old == null
        ? (c.needsYouFill, c.needsYouOn)
        : (c.text, c.ground);
    const shape = StadiumBorder();
    return Dismissible(
      key: ValueKey('live-pill-$taskId'),
      resizeDuration: null,
      onDismissed: (_) => onDismiss(),
      child: Semantics(
        container: true,
        button: true,
        label: old == null ? spoken : '$spoken. $old',
        onTap: onOpen,
        onDismiss: onDismiss,
        excludeSemantics: true,
        child: NrFocusRing(
          shape: shape,
          child: Material(
            type: MaterialType.transparency,
            child: InkWell(
              customBorder: shape,
              onTap: onOpen,
              child: NrTarget(
                child: MediaQuery.withClampedTextScaling(
                  maxScaleFactor: 1.5,
                  child: DecoratedBox(
                    decoration: ShapeDecoration(color: fill, shape: shape),
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 36),
                      child: Padding(
                        padding: const EdgeInsetsDirectional.fromSTEB(
                          s12,
                          s8,
                          s16,
                          s8,
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (old != null)
                              LucideIcon('wifi-off', size: s16, color: ink)
                            else if (needsYou)
                              LucideIcon('circle-alert', size: s16, color: ink)
                            else
                              NrRunningRing(size: s16, color: ink),
                            const SizedBox(width: s8),
                            Flexible(
                              child: Text(
                                old ?? words,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: NrType.small.style(
                                  strong: true,
                                  color: ink,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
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

/// Lays [pill] over the whole app, in the middle under the status bar. Only the
/// pill itself takes touches.
class NrLivePillLayer extends StatelessWidget {
  const NrLivePillLayer({super.key, required this.pill, required this.child});
  final NrLivePill? pill;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    return Stack(
      children: [
        Positioned.fill(child: child),
        Positioned(
          top: MediaQuery.paddingOf(context).top + s4,
          // Beside the back arrow and the buttons of a header.
          left: 0,
          right: 0,
          child: Center(
            heightFactor: 1,
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: width * .6),
              child: AnimatedSwitcher(
                duration: NrMotion.page.fade(context),
                child: pill ?? const SizedBox.shrink(),
              ),
            ),
          ),
        ),
      ],
    );
  }
}
