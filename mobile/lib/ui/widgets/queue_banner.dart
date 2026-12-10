import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';

/// Shows the server's actual queue while this screen is visible.
class QueueBanner extends ConsumerStatefulWidget {
  const QueueBanner({super.key, this.onTap});
  final VoidCallback? onTap;
  @override
  ConsumerState<QueueBanner> createState() => _QueueBannerState();
}

class _QueueBannerState extends ConsumerState<QueueBanner>
    with WidgetsBindingObserver {
  Timer? _timer;
  bool _foreground = true;
  bool _visible = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 6), (_) {
      if (mounted &&
          _foreground &&
          _visible &&
          ref.read(clientProvider) != null &&
          !ref.read(queueProvider).isLoading) {
        ref.invalidate(queueProvider);
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _foreground = state == AppLifecycleState.resumed;

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    _visible = TickerMode.valuesOf(context).enabled;
    final queue = ref.watch(queueProvider).value;
    if (queue == null) return const SizedBox.shrink();
    final running = queue['running'] as List? ?? const [];
    final waiting = queue['queued'] as List? ?? const [];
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
                const Icon(
                  Icons.timelapse_rounded,
                  color: AppTheme.primaryLight,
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
                const Icon(
                  Icons.chevron_right_rounded,
                  color: AppTheme.textMuted,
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
