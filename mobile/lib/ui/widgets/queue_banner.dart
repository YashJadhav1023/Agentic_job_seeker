import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../screens/runs_screen.dart' show runTitle;
import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';
import 'polling_helper.dart';

/// Shows the server's actual queue while this screen is visible.
class QueueBanner extends ConsumerStatefulWidget {
  const QueueBanner({
    super.key,
    this.onTap,
    this.inCard = false,
    this.shownRunning = 0,
    this.shownWaiting = 0,
  });
  final VoidCallback? onTap;

  /// One line with a hairline above it, at the end of the card that already
  /// tells about [shownRunning] and [shownWaiting] of these tasks.
  final bool inCard;
  final int shownRunning;
  final int shownWaiting;

  @override
  ConsumerState<QueueBanner> createState() => _QueueBannerState();
}

class _QueueBannerState extends ConsumerState<QueueBanner>
    with WidgetsBindingObserver {
  late final AdaptivePoller _poller;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _poller = AdaptivePoller(
      onPoll: () {
        if (mounted &&
            ref.read(clientProvider) != null &&
            !ref.read(queueProvider).isLoading) {
          ref.invalidate(queueProvider);
        }
      },
    )..start();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _poller.handleLifecycle(state);

  @override
  void dispose() {
    _poller.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    _poller.setVisible(TickerMode.valuesOf(context).enabled);
    final queue = ref.watch(queueProvider).value;
    final running = queue?['running'] as List? ?? const [];
    final waiting = queue?['queued'] as List? ?? const [];
    _poller.setActive(running.isNotEmpty || waiting.isNotEmpty);
    if (queue == null) return const SizedBox.shrink();
    if (running.isEmpty && waiting.isEmpty) return const SizedBox.shrink();
    final capacity = queue['max_parallel'] as num?;
    final limit = capacity != null && capacity > 0 && waiting.isNotEmpty
        ? 'Up to $capacity can run at once.'
        : '';
    void open() => widget.onTap != null ? widget.onTap!() : context.go('/runs');
    if (widget.inCard) return _line(context, running, waiting, limit, open);

    // Older servers list plain run ids here, which say nothing to a reader.
    final kinds = {
      for (final run in running)
        if (run is Map && '${run['kind'] ?? ''}'.isNotEmpty)
          runTitle('${run['kind']}'),
    };
    final waitingLabel = '${waiting.length} waiting';
    return Padding(
      padding: const EdgeInsets.only(top: nrBlockGap),
      child: NrGroup(
        children: [
          NrListRow(
            icon: 'activity',
            tint: NrTint.jobs,
            title: running.isEmpty
                ? waitingLabel
                : '${running.length} running now'
                      '${waiting.isEmpty ? '' : ', $waitingLabel'}',
            subtitle: [
              if (kinds.isNotEmpty) '${kinds.join(', ')}.',
              'Open Activity to follow along.',
              if (limit.isNotEmpty) limit,
            ].join(' '),
            onTap: open,
          ),
        ],
      ),
    );
  }

  Widget _line(
    BuildContext context,
    List running,
    List waiting,
    String limit,
    VoidCallback open,
  ) {
    final more = math.max(0, running.length - widget.shownRunning);
    final wait = math.max(0, waiting.length - widget.shownWaiting);
    if (more == 0 && wait == 0) return const SizedBox.shrink();
    final text = [
      [
        if (more > 0) '$more more ${more == 1 ? 'is' : 'are'} running',
        if (wait > 0) '$wait waiting to start',
      ].join(', '),
      if (limit.isNotEmpty) limit,
    ].join('. ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Divider(),
        InkWell(
          onTap: open,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: s48),
            child: Padding(
              padding: const EdgeInsets.symmetric(
                horizontal: s16,
                vertical: s8,
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Text(text, style: nrType(context, NrType.small)),
                  ),
                  const SizedBox(width: s8),
                  LucideIcon(
                    'chevron-right',
                    size: s16,
                    color: NrColors.of(context).text2,
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}
