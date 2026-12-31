import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'common.dart' show friendlyPlatformName;
import 'job_widgets.dart' show openJobPosting, siteWord;
import 'nextrole.dart';

/// Opens [TodayActivitySheet] on the Applications (0) or Emails (1) view.
Future<void> showTodayActivitySheet(BuildContext context, int initialTab) =>
    showNrSheet<void>(
      context,
      builder: (_) => TodayActivitySheet(initialTab: initialTab),
    );

/// What was applied to and emailed today, behind the two figures on Home.
class TodayActivitySheet extends ConsumerStatefulWidget {
  const TodayActivitySheet({super.key, this.initialTab = 0});
  final int initialTab;

  @override
  ConsumerState<TodayActivitySheet> createState() => _TodayActivitySheetState();
}

class _TodayActivitySheetState extends ConsumerState<TodayActivitySheet> {
  late int _view = widget.initialTab.clamp(0, 1);

  @override
  Widget build(BuildContext context) {
    final today = ref.watch(todayActivityProvider);
    void reload() => ref.invalidate(todayActivityProvider);
    return NrSheet(
      title: 'Today',
      child: ConstrainedBox(
        // Keeps the sheet from jumping when the two lists differ in length.
        constraints: BoxConstraints(
          minHeight: MediaQuery.sizeOf(context).height * .55,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: NrTabs<int>(
                    selected: _view,
                    onSelected: (v) => setState(() => _view = v),
                    items: const [
                      NrChipItem(0, 'Applied'),
                      NrChipItem(1, 'Emails'),
                    ],
                  ),
                ),
                const SizedBox(width: s8),
                NrIconButton(
                  key: const ValueKey('today-refresh'),
                  tooltip: 'Refresh',
                  icon: 'refresh-cw',
                  onPressed: reload,
                ),
              ],
            ),
            if (_view == 0)
              Align(
                alignment: Alignment.centerLeft,
                child: NrLink(
                  'Change the daily limit',
                  key: const ValueKey('today-limit'),
                  onPressed: () {
                    final router = GoRouter.of(context);
                    Navigator.pop(context);
                    router.push('/settings/profile?section=limits');
                  },
                ),
              )
            else
              const SizedBox(height: s8),
            today.when(
              skipLoadingOnRefresh: true,
              loading: () => const NrSkeletonList(
                rows: 5,
                padding: EdgeInsets.symmetric(vertical: s8),
              ),
              error: (e, _) => NrEmpty(
                key: const ValueKey('today-error'),
                kind: NrIllustrationKind.disconnected,
                title: "Today's list did not load",
                message: e is ApiException && e.status == 404
                    ? "Update your server to see today's breakdown."
                    : '$e',
                actionLabel: 'Try again',
                onAction: reload,
              ),
              data: (data) => _view == 0
                  ? _List(
                      emptyTitle: 'No applications yet today',
                      emptyText: 'Each one shows up here once it is sent.',
                      rows: [
                        for (final a in _maps(data['applications']))
                          _ActivityRow(
                            who: _text(a['company'], _text(a['title'], '?')),
                            title: _text(a['title'], 'Untitled role'),
                            line: _join([
                              a['company'],
                              if (_text(a['platform']) case final p
                                  when p.isNotEmpty)
                                siteWord(friendlyPlatformName(p)),
                            ]),
                            time: nrTime(a['at'], fallback: _text(a['at'])),
                            onTap: '${a['url'] ?? ''}'.startsWith('https://')
                                ? () => openJobPosting(context, '${a['url']}')
                                : null,
                          ),
                      ],
                    )
                  : _List(
                      emptyTitle: 'No emails sent yet today',
                      emptyText: 'Recruiter emails show up here once sent.',
                      rows: [
                        for (final e in _maps(data['emails_sent']))
                          _ActivityRow(
                            who: _text(e['domain'], _text(e['to_email'], '?')),
                            title: _text(e['subject'], '(no subject)'),
                            line: _text(e['to_email'], _text(e['domain'])),
                            time: nrTime(
                              e['sent_at'],
                              fallback: _text(e['sent_at']),
                            ),
                          ),
                      ],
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

String _join(List<Object?> parts) =>
    parts.map(_text).where((s) => s.isNotEmpty).join(', ');

class _List extends StatelessWidget {
  const _List({
    required this.rows,
    required this.emptyTitle,
    required this.emptyText,
  });
  final List<Widget> rows;
  final String emptyTitle;
  final String emptyText;

  @override
  Widget build(BuildContext context) => rows.isEmpty
      ? NrEmpty(
          title: emptyTitle,
          message: emptyText,
          kind: NrIllustrationKind.quiet,
        )
      : Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (var i = 0; i < rows.length; i++) ...[
              if (i > 0) const Divider(indent: s56),
              rows[i],
            ],
          ],
        );
}

class _ActivityRow extends StatelessWidget {
  const _ActivityRow({
    required this.who,
    required this.title,
    required this.line,
    required this.time,
    this.onTap,
  });
  final String who;
  final String title;
  final String line;
  final String time;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => NrListRow(
    leading: NrMonogram(who),
    title: title,
    subtitle: line,
    subtitleMaxLines: 2,
    meta: time.isEmpty ? null : time,
    padding: const EdgeInsets.symmetric(vertical: s8),
    onTap: onTap,
  );
}
