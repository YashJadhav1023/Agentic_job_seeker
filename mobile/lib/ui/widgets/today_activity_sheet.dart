import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'job_widgets.dart' show openJobPosting;
import 'nextrole.dart';

/// Opens [TodayActivitySheet] on the Applications (0) or HR emails (1) tab.
Future<void> showTodayActivitySheet(BuildContext context, int initialTab) =>
    showModalBottomSheet<void>(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) => TodayActivitySheet(initialTab: initialTab),
    );

/// What the app applied to and emailed today, behind the Home daily-cap cards.
class TodayActivitySheet extends ConsumerWidget {
  const TodayActivitySheet({super.key, this.initialTab = 0});
  final int initialTab;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final today = ref.watch(todayActivityProvider);
    return DefaultTabController(
      length: 2,
      initialIndex: initialTab.clamp(0, 1),
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * 0.75,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 8, 0),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      'Today',
                      style: nrText(context, size: 17, weight: FontWeight.w800),
                    ),
                  ),
                  IconButton(
                    key: const ValueKey('today-refresh'),
                    tooltip: 'Refresh',
                    icon: const Icon(Icons.refresh_rounded),
                    onPressed: () => ref.invalidate(todayActivityProvider),
                  ),
                ],
              ),
            ),
            const TabBar(
              tabs: [
                Tab(text: 'Applications'),
                Tab(text: 'HR emails'),
              ],
            ),
            Expanded(
              child: today.when(
                skipLoadingOnRefresh: true,
                loading: () => const Center(
                  child: CircularProgressIndicator(strokeWidth: 2.5),
                ),
                error: (e, _) => _Message(
                  key: const ValueKey('today-error'),
                  text: e is ApiException && e.status == 404
                      ? "Update your server to see today's breakdown."
                      : 'Could not load today\'s activity. $e',
                  onRetry: () => ref.invalidate(todayActivityProvider),
                ),
                data: (data) => TabBarView(
                  children: [
                    _List(
                      emptyText: 'No applications submitted yet today.',
                      rows: _maps(data['applications']),
                      builder: (c, a) => _ActivityTile(
                        title: _text(a['title'], 'Untitled role'),
                        lines: [
                          [_text(a['company']), _text(a['platform'])]
                              .where((s) => s.isNotEmpty)
                              .join(' · '),
                        ],
                        time: _time(a['at']),
                        onTap: '${a['url'] ?? ''}'.startsWith('https://')
                            ? () => openJobPosting(c, '${a['url']}')
                            : null,
                      ),
                    ),
                    _List(
                      emptyText: 'No HR emails sent yet today.',
                      rows: _maps(data['emails_sent']),
                      builder: (c, e) => _ActivityTile(
                        title: _text(e['subject'], '(no subject)'),
                        lines: [
                          [_text(e['to_email']), _text(e['domain'])]
                              .where((s) => s.isNotEmpty)
                              .join(' · '),
                        ],
                        time: _time(e['sent_at']),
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
  }
}

List<Map<String, dynamic>> _maps(Object? v) => v is List
    ? v.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList()
    : const [];

String _text(Object? v, [String fallback = '']) {
  final s = '${v ?? ''}'.trim();
  return s.isEmpty ? fallback : s;
}

/// Local HH:mm for an ISO timestamp; the raw text when it cannot be parsed.
String _time(Object? v) {
  final raw = _text(v);
  final d = DateTime.tryParse(raw)?.toLocal();
  if (d == null) return raw;
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(d.hour)}:${two(d.minute)}';
}

class _List extends StatelessWidget {
  const _List({
    required this.rows,
    required this.builder,
    required this.emptyText,
  });
  final List<Map<String, dynamic>> rows;
  final Widget Function(BuildContext, Map<String, dynamic>) builder;
  final String emptyText;

  @override
  Widget build(BuildContext context) => rows.isEmpty
      ? _Message(text: emptyText)
      : ListView.separated(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
          itemCount: rows.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (c, i) => builder(c, rows[i]),
        );
}

class _Message extends StatelessWidget {
  const _Message({super.key, required this.text, this.onRetry});
  final String text;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            text,
            textAlign: TextAlign.center,
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textMutedOf(context),
            ),
          ),
          if (onRetry != null) ...[
            const SizedBox(height: 12),
            OutlinedButton(onPressed: onRetry, child: const Text('Retry')),
          ],
        ],
      ),
    ),
  );
}

class _ActivityTile extends StatelessWidget {
  const _ActivityTile({
    required this.title,
    required this.lines,
    required this.time,
    this.onTap,
  });
  final String title;
  final List<String> lines;
  final String time;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => NrCard(
    padding: const EdgeInsets.all(12),
    radius: 14,
    onTap: onTap,
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: nrText(context, size: 13, weight: FontWeight.w700),
              ),
              for (final l in lines.where((l) => l.isNotEmpty))
                Text(
                  l,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(
                    context,
                    size: 11.5,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
            ],
          ),
        ),
        if (time.isNotEmpty) ...[
          const SizedBox(width: 8),
          Text(
            time,
            style: nrText(
              context,
              size: 11.5,
              weight: FontWeight.w700,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        ],
      ],
    ),
  );
}
