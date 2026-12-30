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
  const QueueBanner({super.key, this.onTap});
  final VoidCallback? onTap;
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
    // Older servers list plain run ids here, which say nothing to a reader.
    final kinds = {
      for (final run in running)
        if (run is Map && '${run['kind'] ?? ''}'.isNotEmpty)
          runTitle('${run['kind']}'),
    };
    final waitingLabel = '${waiting.length} waiting';
    final ink = AppTheme.primaryTextOf(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: AppTheme.primarySoftOf(context),
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: widget.onTap ?? () => context.go('/runs'),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
            child: Row(
              children: [
                LucideIcon('activity', size: 21, color: ink),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        running.isEmpty
                            ? waitingLabel
                            : '${running.length} running now'
                                  '${waiting.isEmpty ? '' : ', $waitingLabel'}',
                        style: nrText(
                          context,
                          size: 15,
                          weight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        [
                          if (kinds.isNotEmpty) '${kinds.join(', ')}.',
                          'Open Activity to follow along.',
                          if (capacity != null &&
                              capacity > 0 &&
                              waiting.isNotEmpty)
                            'Up to $capacity can run at once.',
                        ].join(' '),
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                LucideIcon('chevron-right', size: 18, color: ink),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
