import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nr_kit.dart' show NrButton, NrButtonKind, NrLink;
import 'text.dart';

/// The time of day as the phone shows it: "9:05 AM" or "9:05".
String nrClock(BuildContext context, DateTime time) =>
    MaterialLocalizations.of(context).formatTimeOfDay(
      TimeOfDay.fromDateTime(time.toLocal()),
      alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
    );

/// Nothing here, and that is certain: the server answered. After a failed load
/// use [NrFailed], never this.
class NrNothing extends StatelessWidget {
  const NrNothing({
    super.key,
    required this.title,
    required this.message,
    this.actionLabel,
    this.onAction,
    this.actionKey,
    this.secondary,
    this.strong = true,
  });

  /// "No jobs to apply to".
  final String title;

  /// One sentence: why, or what comes next.
  final String message;
  final String? actionLabel;
  final VoidCallback? onAction;
  final Key? actionKey;
  final Widget? secondary;

  /// False when the page already has its one strong button.
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: s24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          NrHeadline(title, type: NrType.title),
          const SizedBox(height: s4),
          Text(message, style: NrType.text.style(color: c.text2)),
          if (actionLabel != null) ...[
            const SizedBox(height: s16),
            NrButton(
              key: actionKey,
              label: actionLabel!,
              onPressed: onAction,
              kind: strong ? NrButtonKind.primary : NrButtonKind.outlined,
              expand: false,
            ),
          ],
          if (secondary != null) ...[const SizedBox(height: s4), secondary!],
        ],
      ),
    );
  }
}

/// A load that failed and has nothing older to show: what happened, what was
/// and was not sent, one next step.
class NrFailed extends StatelessWidget {
  const NrFailed({
    super.key,
    required this.title,
    required this.message,
    required this.onRetry,
    this.sent,
    this.retryLabel = 'Try again',
    this.busy = false,
    this.secondary,
  });

  /// "Could not load your jobs".
  final String title;
  final String message;

  /// "Nothing was sent." Only when that is known.
  final String? sent;
  final VoidCallback? onRetry;
  final String retryLabel;
  final bool busy;
  final Widget? secondary;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      container: true,
      liveRegion: true,
      explicitChildNodes: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: s24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            LucideIcon('circle-alert', size: s24, color: c.failed),
            const SizedBox(height: s8),
            NrHeadline(title, type: NrType.title),
            const SizedBox(height: s4),
            Text(message, style: NrType.text.style(color: c.text2)),
            if (sent != null)
              Text(
                sent!,
                style: NrType.text.style(strong: true, color: c.text),
              ),
            const SizedBox(height: s16),
            NrButton(
              label: retryLabel,
              busy: busy,
              busyLabel: 'Trying again',
              onPressed: onRetry,
              expand: false,
            ),
            if (secondary != null) ...[const SizedBox(height: s4), secondary!],
          ],
        ),
      ),
    );
  }
}

/// When the facts below were true. Quiet while a refresh runs behind them; with
/// [failed] it says so and offers to try again.
class NrAsOf extends StatelessWidget {
  const NrAsOf(
    this.time, {
    super.key,
    this.refreshing = false,
    this.failed = false,
    this.onRetry,
  });
  final DateTime time;
  final bool refreshing;
  final bool failed;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final at = nrClock(context, time);
    final words = failed
        ? 'As of $at. Could not refresh.'
        : refreshing
        ? 'As of $at. Refreshing.'
        : 'As of $at';
    return Semantics(
      container: true,
      liveRegion: failed,
      child: Wrap(
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: s12,
        children: [
          ConstrainedBox(
            constraints: BoxConstraints(minHeight: failed ? s48 : s24),
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              widthFactor: 1,
              heightFactor: 1,
              child: Text(words, style: NrType.small.style(color: c.text2)),
            ),
          ),
          if (failed) NrLink('Try again', onPressed: onRetry),
        ],
      ),
    );
  }
}
