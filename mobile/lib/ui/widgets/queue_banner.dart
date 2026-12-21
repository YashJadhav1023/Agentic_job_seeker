import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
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
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Card(
        child: InkWell(
          borderRadius: BorderRadius.circular(20),
          onTap: widget.onTap ?? () => context.go('/runs'),
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.timelapse_rounded,
                  color: AppTheme.primaryOf(context),
                  size: 24,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${running.length} in progress · ${waiting.length} queued',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 6),
                      const Text('Open Progress to follow each task.'),
                      if (capacity != null && capacity > 0) ...[
                        const SizedBox(height: 12),
                        LinearProgressIndicator(
                          value: (running.length / capacity).clamp(0.0, 1.0),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          '${running.length} of $capacity available task slots in use',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ],
                  ),
                ),
                Icon(
                  Icons.chevron_right_rounded,
                  color: AppTheme.textMutedOf(context),
                  size: 20,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
