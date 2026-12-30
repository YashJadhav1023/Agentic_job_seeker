import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../models/automation_status.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/queue_banner.dart';
import 'tool_run_screen.dart' show requireClientFrom;

/// How a run treats real actions. Same reading of the server's answer as
/// [AutomationStatus.mode]: anything unclear is said to be unclear.
String _sendMode(Map data, [Object? override]) {
  final dry = override ?? data['dry_run_default'];
  if (dry == true) return 'Practice mode: nothing is sent';
  if (dry != false || data['real_actions_allowed'] == null) {
    return 'Not known if it sends for real';
  }
  return data['real_actions_allowed'] == true
      ? 'Sends for real'
      : 'Sending is blocked in your profile';
}

/// The first alarm or interval due, or null when nothing is switched on.
({DateTime? at, String name, String mode})? _nextTrigger(
  Map<String, dynamic> data,
  List alarms,
) {
  final found = <({DateTime? at, String name, String mode})>[];
  void add(Map item, String name) => found.add((
    at: nrParseDate(item['next_at'] ?? item['next']),
    name: name,
    mode: _sendMode(data, item['dry_run']),
  ));
  final scheduler = data['scheduler'] as Map? ?? const {};
  for (final (key, name) in [
    ('autopilot', 'Autopilot'),
    ('posts', 'Hiring posts'),
  ]) {
    final item = scheduler[key] as Map?;
    final hours = item?['every_hours'];
    if (item != null && hours is num && hours > 0) add(item, name);
  }
  for (final alarm in alarms.whereType<Map>()) {
    if (alarm['enabled'] == true) add(alarm, _alarmName(alarm));
  }
  if (found.isEmpty) return null;
  final start = DateTime(1970);
  found.sort((a, b) => (a.at ?? start).compareTo(b.at ?? start));
  return found.first;
}

/// The next run in large type, with today's totals under it.
class _ScheduleSummary extends ConsumerWidget {
  const _ScheduleSummary(this.alarms);
  final List alarms;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider);
    final data = status.value;
    if (status.hasError) {
      return InfoNotice(
        message: 'The next run could not be checked.',
        action: TextButton(
          onPressed: () => ref.invalidate(statusProvider),
          child: const Text('Try again'),
        ),
      );
    }
    if (data == null) {
      return const NrSkeleton(height: 196, radius: AppTheme.radiusField);
    }
    final summary = AutomationStatus(data, alarms: alarms);
    final next = _nextTrigger(data, alarms);
    final today = data['today'] as Map? ?? const {};
    final caps = today['caps'] as Map? ?? const {};
    final (headline, line) = summary.paused
        ? (
            'Scheduled runs are paused',
            'Turn autopilot back on from Home and they start again.',
          )
        : summary.offline
        ? (
            'The scheduler is not running',
            'Check your server. Nothing starts by itself until it is back.',
          )
        : data['scheduler'] == null
        ? ('Schedule not available', 'Your server did not report a schedule.')
        : next == null
        ? ('Nothing scheduled', 'Add an alarm and your agent starts by itself.')
        : next.at == null
        ? ('Starting soon', next.name)
        : (nrTime(next.at), '${nrDay(next.at)}, ${next.name}');
    final running = !summary.paused && !summary.offline && next != null;
    TextStyle white(double size, [FontWeight weight = FontWeight.w500]) =>
        nrText(context, size: size, weight: weight, color: Colors.white);
    int? count(Object? value) => value is num ? value.toInt() : null;
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppTheme.primary,
        borderRadius: BorderRadius.circular(AppTheme.radiusField),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (running) Text('Next run', style: white(14, FontWeight.w600)),
          if (running && next.at != null)
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Text(
                headline,
                style: white(44, FontWeight.w800).copyWith(height: 1.15),
              ),
            )
          else
            Text(
              headline,
              style: white(24, FontWeight.w800).copyWith(height: 1.15),
            ),
          const SizedBox(height: 4),
          Text(line, style: white(15, FontWeight.w600)),
          if (running) ...[
            const SizedBox(height: 2),
            Text(next.mode, style: white(14)),
          ],
          for (final interval in summary.intervals)
            Text(
              interval.replaceFirstMapped(
                RegExp(r' every (\S+) h$'),
                (m) => ' repeats every ${m[1]} hours',
              ),
              style: white(14),
            ),
          if (caps.isNotEmpty) ...[
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 16),
              child: Divider(height: 1, color: AppTheme.primaryPressed),
            ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final (label, done, cap) in [
                  (
                    'applied today',
                    today['applications'],
                    caps['applications'],
                  ),
                  ('emails today', today['emails_sent'], caps['emails']),
                ])
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: NrStatFigure(
                        value: count(done),
                        detail: count(cap) == null ? null : 'of ${count(cap)}',
                        label: label,
                        size: 36,
                        color: Colors.white,
                        labelColor: Colors.white,
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

const _days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const _dayLabel = {
  'mon': 'Mon',
  'tue': 'Tue',
  'wed': 'Wed',
  'thu': 'Thu',
  'fri': 'Fri',
  'sat': 'Sat',
  'sun': 'Sun',
};

/// A ready-made alarm. Every preset is practice-only (dry run) and never turns on auto-apply, so picking one cannot
/// start real applications or messages. The user can still switch practice mode off in the editor, which asks to confirm.
class AlarmPreset {
  const AlarmPreset(
    this.id,
    this.label,
    this.title,
    this.description,
    this.tasks,
  );
  final String id;

  /// Name saved on the server.
  final String label;

  /// What the owner reads.
  final String title;
  final String description;
  final List<String> tasks;
}

const alarmPresets = [
  AlarmPreset(
    'discovery',
    'Discovery-only',
    'Find jobs and contacts',
    'Finds HR emails and searches the job boards. Practice mode: nothing is sent.',
    ['find_emails', 'global_search'],
  ),
  AlarmPreset(
    'apply_backlog',
    'Apply-backlog',
    'Try saved jobs',
    'Goes through the LinkedIn and Naukri application steps. Practice mode: nothing is sent.',
    ['linkedin_apply', 'naukri_apply'],
  ),
  AlarmPreset(
    'hiring_posts_scan',
    'Hiring-posts-scan',
    'Check hiring posts',
    'Reads public LinkedIn hiring posts. Practice mode: nothing is sent. Gmail replies are checked separately in Recruiter inbox.',
    ['scan_posts'],
  ),
];

/// The alarm's name, with ready-made ones in plain words.
String _alarmName(Map al) {
  final label = '${al['label'] ?? ''}'.trim();
  if (label.isEmpty) return 'Alarm';
  return alarmPresets.where((p) => p.label == label).firstOrNull?.title ??
      label;
}

/// Parses "HH:mm" into (hour, minute), or null when malformed or out of range.
(int, int)? _hourMinute(Object? raw) {
  final parts = '${raw ?? ''}'.split(':');
  final h = int.tryParse(parts.first);
  final m = parts.length > 1 ? int.tryParse(parts[1]) : 0;
  if (h == null || m == null || h < 0 || h > 23 || m < 0 || m > 59) {
    return null;
  }
  return (h, m);
}

String alarmClock(Object? raw) {
  final hm = _hourMinute(raw);
  if (hm == null) return '${raw ?? ''}';
  final (h, m) = hm;
  final hour = h % 12 == 0 ? 12 : h % 12;
  return '$hour:${m.toString().padLeft(2, '0')} ${h < 12 ? 'AM' : 'PM'}';
}

List<String> _alarmDays(Map<String, dynamic> al) =>
    ((al['days'] as List?) ?? const []).cast<String>();

String _dayText(List<String> days) {
  final set = days.toSet();
  if (days.isEmpty || _days.every(set.contains)) return 'Every day';
  if (set.length == 5 && _days.take(5).every(set.contains)) return 'Weekdays';
  return days.map((d) => _dayLabel[d] ?? d).join(', ');
}

String _taskText(Map<String, dynamic> al, Map<String, dynamic> catalogue) {
  final names = ((al['tasks'] as List?) ?? const [])
      .map((t) => '${catalogue[t] ?? t}')
      .join(', ');
  return names.isEmpty ? 'no tasks selected' : names;
}

/// One plain sentence: when it repeats, what it runs and whether it sends anything.
String alarmSummary(Map<String, dynamic> al, Map<String, dynamic> catalogue) {
  final dry = al['dry_run'];
  final mode = dry == true
      ? 'practice mode, nothing is sent'
      : dry == false
      ? 'sends for real'
      : 'follows your profile setting';
  return '${_dayText(_alarmDays(al))} at ${alarmClock(al['time'])} (server time): '
      '${_taskText(al, catalogue)} ($mode)'
      '${al['enabled'] == false ? ' [turned off]' : ''}';
}

/// Existing alarms that clash with [candidate]: same days and time, or a shared task within [windowMinutes]
/// on a shared day. Disabled alarms count. [candidate]'s own id is skipped. Pure; never changes anything.
List<({Map<String, dynamic> alarm, bool exact})> alarmConflicts(
  Map<String, dynamic> candidate,
  Iterable<Map<String, dynamic>> existing, {
  int windowMinutes = 30,
}) {
  Set<String> dayset(Map<String, dynamic> a) {
    final d = _alarmDays(a);
    return (d.isEmpty ? _days.toSet() : d.toSet())..retainAll(_days);
  }

  int? minutes(Object? t) {
    final hm = _hourMinute(t);
    return hm == null ? null : hm.$1 * 60 + hm.$2;
  }

  // Weekly offsets in [0, 7 * 1440); an empty day list means every day.
  List<int> offsets(Map<String, dynamic> a, int mins) => [
    for (final d in dayset(a)) _days.indexOf(d) * 1440 + mins,
  ];

  bool near(List<int> xs, List<int> ys) {
    const week = 7 * 1440;
    for (final x in xs) {
      for (final y in ys) {
        final diff = (x - y).abs();
        if (diff < week &&
            (diff <= windowMinutes || week - diff <= windowMinutes)) {
          return true;
        }
      }
    }
    return false;
  }

  Set<String> taskset(Map<String, dynamic> a) =>
      ((a['tasks'] as List?) ?? const []).cast<String>().toSet();

  final out = <({Map<String, dynamic> alarm, bool exact})>[];
  final cMin = minutes(candidate['time']);
  for (final e in existing) {
    if (candidate['id'] != null && e['id'] == candidate['id']) continue;
    final eMin = minutes(e['time']);
    if (cMin == null || eMin == null) continue;
    final sharedDays = dayset(candidate).intersection(dayset(e));
    final sameTime = cMin == eMin && sharedDays.isNotEmpty;
    final sharedTask = taskset(candidate).intersection(taskset(e)).isNotEmpty;
    final close =
        sharedTask && near(offsets(candidate, cMin), offsets(e, eMin));
    if (!(sameTime || close)) continue;
    final exact =
        sameTime &&
        dayset(candidate).length == dayset(e).length &&
        sharedDays.length == dayset(e).length &&
        taskset(candidate).length == taskset(e).length &&
        taskset(candidate).containsAll(taskset(e));
    out.add((alarm: e, exact: exact));
  }
  return out;
}

/// Alarm-style schedule: at a clock time the server runs a list of tasks by itself (find HR emails, send emails, bulk
/// email, LinkedIn apply, Naukri apply ...). Tasks that start together wait in the run queue, six at a time.
class ScheduleScreen extends ConsumerStatefulWidget {
  const ScheduleScreen({
    super.key,
    this.embedded = false,
    this.leading = const [],
  });

  /// Rendered inside Activity instead of as its own page.
  final bool embedded;

  /// Widgets shown above the schedule when [embedded].
  final List<Widget> leading;

  @override
  ConsumerState<ScheduleScreen> createState() => _ScheduleScreenState();
}

class _ScheduleScreenState extends ConsumerState<ScheduleScreen> {
  final _confirmedAlarms = <String, Map<String, dynamic>>{};
  final _scrollController = ScrollController();
  bool _runningNow = false;

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  Future<void> _runNow(
    BuildContext context,
    WidgetRef ref,
    Map<String, dynamic> args,
    String what,
  ) async {
    if (_runningNow) return;
    final preview = args['dry_run'] == true;
    final ok =
        preview ||
        await showDialog<bool>(
              context: context,
              builder: (c) => AlertDialog(
                icon: const LucideIcon('octagon-alert', size: 26),
                title: const Text('Run for real?'),
                content: Text(
                  '$what will email contacts and apply on your accounts now, within your daily caps.',
                ),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.pop(c, false),
                    child: const Text('Cancel'),
                  ),
                  FilledButton(
                    onPressed: () => Navigator.pop(c, true),
                    child: const Text('Run live'),
                  ),
                ],
              ),
            ) ==
            true;
    if (!ok || !context.mounted || _runningNow) return;
    _runningNow = true;
    try {
      final r = await requireClientFrom(ref).call('alarm_run_now', args);
      if (!context.mounted) return;
      ref.invalidate(queueProvider);
      ref.invalidate(runsProvider);
      final entries = r.result is Map ? r.result['started'] : null;
      final started = entries is List ? entries : const [];
      final duplicates = started
          .where(
            (e) => e is Map && e['error'] == null && e['duplicate'] == true,
          )
          .length;
      final accepted = started
          .where(
            (e) =>
                e is Map &&
                e['error'] == null &&
                e['duplicate'] != true &&
                e['run_id'] is String &&
                (e['run_id'] as String).trim().isNotEmpty,
          )
          .toList();
      final queued = accepted.where((e) => (e as Map)['queued'] == true).length;
      final failed = started.length - accepted.length - duplicates;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            r.isError
                ? (r.error ?? 'failed')
                : entries is! List
                ? 'Invalid schedule response; no tasks confirmed.'
                : accepted.isEmpty && duplicates > 0
                ? 'Nothing new: these tasks are already running or waiting.${failed > 0 ? ' ($failed failed)' : ''}'
                : 'Started ${accepted.length} task(s)${queued > 0 ? ', $queued waiting in the queue' : ''}${duplicates > 0 ? ', $duplicates already running or waiting' : ''}${failed > 0 ? ', $failed failed' : ''}',
          ),
        ),
      );
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$e')));
      }
    } finally {
      _runningNow = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    if (ref.watch(clientProvider) == null) {
      return _page(
        ListView(
          controller: _scrollController,
          padding: nrPagePadding(context),
          children: [
            ...widget.leading,
            const NotConnectedCard(
              message: 'Connect your server to set alarms that search and apply for you.',
            ),
          ],
        ),
      );
    }
    final alarms = ref.watch(alarmsProvider);
    // A subsequent successful refresh replaces our locally displayed save
    // receipts with the server's current list (including edits/deletions).
    ref.listen(alarmsProvider, (_, next) {
      if (!next.isLoading &&
          !next.hasError &&
          next.hasValue &&
          _confirmedAlarms.isNotEmpty) {
        setState(_confirmedAlarms.clear);
      }
    });
    final ready = alarms.hasValue && !alarms.hasError;
    final d = alarms.value;
    final rawTasks = d?['tasks'];
    final tasks = rawTasks is Map
        ? rawTasks.cast<String, dynamic>()
        : const <String, dynamic>{};
    final list = d == null
        ? const <Map<String, dynamic>>[]
        : [
            ..._confirmedAlarms.values.toList().reversed,
            for (final al
                in ((d['alarms'] as List?) ?? const [])
                    .cast<Map<String, dynamic>>())
              if (!_confirmedAlarms.containsKey(al['id'])) al,
          ];
    return _page(
      RefreshIndicator(
        onRefresh: () {
          ref.invalidate(statusProvider);
          return ref.refresh(alarmsProvider.future);
        },
        child: ListView(
          controller: _scrollController,
          physics: const AlwaysScrollableScrollPhysics(),
          padding: nrPagePadding(context),
          children: [
            ...widget.leading,
            _ScheduleSummary(list),
            const SizedBox(height: 24),
            // The button drops to its own line when the text is large.
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 8,
              runSpacing: 8,
              children: [
                Text(
                  'Alarms',
                  style: nrText(context, size: 18, weight: FontWeight.w700),
                ),
                NrButton(
                  key: const ValueKey('schedule:new-alarm'),
                  label: 'New alarm',
                  icon: 'plus',
                  kind: NrButtonKind.tonal,
                  height: 48,
                  expand: false,
                  onPressed: ready
                      ? () => _edit(context, ref, null, tasks)
                      : null,
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (alarms.isLoading && !alarms.hasValue)
              const NrSkeletonList(
                rows: 3,
                leading: false,
                padding: EdgeInsets.zero,
              )
            else if (alarms.hasError && !alarms.hasValue)
              ErrorPanel(
                error: alarms.error!,
                onRetry: () => ref.invalidate(alarmsProvider),
              )
            else ...[
              if (list.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 20),
                  child: Text(
                    'No alarms yet. Pick a time and what to do, and your server does it every day by itself.',
                    style: nrText(
                      context,
                      size: 15,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                ),
              for (final al in list)
                Semantics(
                  key: ValueKey(
                    'alarm:${al['label']}:${al['time']}:${al['id']}',
                  ),
                  container: true,
                  explicitChildNodes: true,
                  label:
                      'Alarm: ${al['label'] ?? 'Alarm'}, ${al['time']}, ${al['id']}',
                  child: _AlarmCard(
                    al: al,
                    tasks: tasks,
                    onEdit: () => _edit(context, ref, al, tasks),
                    onRun: _runNow,
                  ),
                ),
              const SizedBox(height: 8),
              NrGroup(
                children: [
                  NrListRow(
                    key: const ValueKey('schedule:run-all'),
                    icon: 'play',
                    title: 'Run all daily tasks now',
                    subtitle: 'HR search, emails, LinkedIn and Naukri, up to 6 at once',
                    onTap: () => _runAll(context),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              const QueueBanner(),
              if (nrTime(d?['server_time']) case final now when now.isNotEmpty)
                Text(
                  'Alarms follow your server\'s clock. It is $now there now.',
                  style: nrText(
                    context,
                    size: 13,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }

  /// Inside Activity the header comes in as [ScheduleScreen.leading].
  Widget _page(Widget body) => widget.embedded
      ? body
      : Scaffold(
          appBar: AppBar(title: const Text('Schedule')),
          body: ContentFrame(maxWidth: 960, child: body),
        );

  /// Practice or for real, asked before anything starts. The real run still
  /// goes through the confirmation in [_runNow].
  Future<void> _runAll(BuildContext context) async {
    final preview = await showNrSheet<bool>(
      context,
      builder: (sheet) => NrSheet(
        title: 'Run all daily tasks now',
        child: NrGroup(
          children: [
            NrListRow(
              key: const ValueKey('run-all:practice'),
              icon: 'shield-check',
              title: 'Practice run',
              subtitle: 'Goes through every step. Nothing is sent.',
              onTap: () => Navigator.pop(sheet, true),
            ),
            NrListRow(
              key: const ValueKey('run-all:live'),
              icon: 'send',
              title: 'Run for real',
              subtitle: 'Emails contacts and applies on your accounts, within your daily caps.',
              onTap: () => Navigator.pop(sheet, false),
            ),
          ],
        ),
      ),
    );
    if (preview == null || !context.mounted) return;
    await _runNow(context, ref, {
      'tasks': ['all'],
      'dry_run': preview,
    }, 'Running every daily task');
  }

  Future<void> _edit(
    BuildContext context,
    WidgetRef ref,
    Map<String, dynamic>? al,
    Map<String, dynamic> tasks,
  ) async {
    final d = ref.read(alarmsProvider).value;
    final existing = [
      ..._confirmedAlarms.values,
      for (final a
          in ((d?['alarms'] as List?) ?? const []).cast<Map<String, dynamic>>())
        if (!_confirmedAlarms.containsKey(a['id'])) a,
    ];
    final saved = await showNrSheet<Map<String, dynamic>>(
      context,
      builder: (_) => _AlarmEditor(al: al, tasks: tasks, existing: existing),
    );
    if (saved == null || !context.mounted) return;
    setState(() {
      final id = saved['id'] as String;
      _confirmedAlarms.remove(id);
      _confirmedAlarms[id] = saved;
    });
    if (_scrollController.hasClients) _scrollController.jumpTo(0);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          'Saved: ${_alarmName(saved)} at ${alarmClock(saved['time'])}',
        ),
      ),
    );
  }
}

class _AlarmCard extends ConsumerStatefulWidget {
  const _AlarmCard({
    required this.al,
    required this.tasks,
    required this.onEdit,
    required this.onRun,
  });
  final Map<String, dynamic> al;
  final Map<String, dynamic> tasks;
  final VoidCallback onEdit;
  final Future<void> Function(
    BuildContext,
    WidgetRef,
    Map<String, dynamic>,
    String,
  )
  onRun;

  @override
  ConsumerState<_AlarmCard> createState() => _AlarmCardState();
}

class _AlarmCardState extends ConsumerState<_AlarmCard> {
  bool _toggling = false;

  Future<void> _toggle(bool v) async {
    setState(() => _toggling = true);
    try {
      final r = await requireClientFrom(ref)
          .call('alarm_set', {'id': widget.al['id'], 'enabled': v});
      if (r.isError) {
        throw ApiException(r.error ?? 'Could not update alarm.');
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Could not update alarm: $e')));
      }
    } finally {
      if (mounted) {
        ref.invalidate(alarmsProvider);
        setState(() => _toggling = false);
      }
    }
  }

  Future<void> _delete() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Delete this alarm?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      final r = await requireClientFrom(ref)
          .call('alarm_delete', {'id': widget.al['id']});
      if (r.isError) {
        throw ApiException(r.error ?? 'Could not delete alarm.');
      }
      if (mounted) ref.invalidate(alarmsProvider);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Could not delete alarm: $e')));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final al = widget.al;
    final enabled = al['enabled'] == true;
    final last = (al['last'] as Map?)?.cast<String, dynamic>();
    final lastRuns = ((last?['runs'] as List?) ?? const [])
        .cast<Map<String, dynamic>>();
    final failed = lastRuns.where((r) => r['error'] != null).length;
    final dry = al['dry_run'];
    final muted = AppTheme.textMutedOf(context);
    final name = _alarmName(al);
    final clock = alarmClock(al['time']);
    final next = nrWhen(al['next'], fallback: '${al['next'] ?? ''}');
    final lastAt = nrWhen(last?['at'], fallback: '${last?['at'] ?? ''}');
    final small = nrText(context, size: 13, color: muted);

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: NrCard(
        padding: const EdgeInsets.fromLTRB(16, 12, 6, 12),
        onTap: widget.onEdit,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    clock,
                    style: nrText(
                      context,
                      size: 28,
                      weight: FontWeight.w800,
                      height: 1.2,
                      color: enabled ? null : muted,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    name,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(context, size: 15, weight: FontWeight.w600),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${_dayText(_alarmDays(al))}: ${_taskText(al, widget.tasks)}',
                    key: ValueKey('alarm-summary:${al['id']}'),
                    style: small,
                  ),
                  if (enabled && next.isNotEmpty)
                    Text('Next: $next', style: small),
                  if (last != null)
                    Text(
                      'Last ran: $lastAt${failed > 0 ? ' ($failed failed)' : ''}',
                      style: small,
                    ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      if (!enabled) const NrStatusPill('Turned off'),
                      if (dry == true)
                        const NrStatusPill('Practice', icon: 'shield')
                      else if (dry == false)
                        const NrStatusPill(
                          'Sends for real',
                          icon: 'send',
                          tone: NrTone.info,
                        )
                      else
                        const NrStatusPill('Follows your profile setting'),
                    ],
                  ),
                ],
              ),
            ),
            Column(
              children: [
                MergeSemantics(
                  child: Semantics(
                    toggled: enabled,
                    label: 'Turn on alarm $name at $clock',
                    child: Switch(
                      value: enabled,
                      onChanged: _toggling ? null : _toggle,
                    ),
                  ),
                ),
                PopupMenuButton<VoidCallback>(
                  key: ValueKey('alarm-menu:${al['id']}'),
                  tooltip: 'More for $name',
                  icon: LucideIcon('ellipsis-vertical', size: 20, color: muted),
                  onSelected: (action) => action(),
                  itemBuilder: (_) => [
                    for (final (label, icon, action) in [
                      (
                        'Run now',
                        'play',
                        () => widget.onRun(context, ref, {
                          'id': al['id'],
                          'dry_run': dry == true,
                        }, '“$name”'),
                      ),
                      ('Edit', 'pencil', widget.onEdit),
                      ('Delete', 'trash-2', _delete),
                    ])
                      PopupMenuItem(
                        value: action,
                        child: Row(
                          children: [
                            LucideIcon(
                              icon,
                              size: 19,
                              color: label == 'Delete'
                                  ? AppTheme.errorOf(context)
                                  : AppTheme.textSecondaryOf(context),
                            ),
                            const SizedBox(width: 12),
                            Text(
                              label,
                              style: nrText(
                                context,
                                size: 15,
                                weight: FontWeight.w500,
                                color: label == 'Delete'
                                    ? AppTheme.errorOf(context)
                                    : null,
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _AlarmEditor extends ConsumerStatefulWidget {
  const _AlarmEditor({
    required this.al,
    required this.tasks,
    this.existing = const [],
  });
  final Map<String, dynamic>? al;
  final Map<String, dynamic> tasks;
  final List<Map<String, dynamic>> existing;

  @override
  ConsumerState<_AlarmEditor> createState() => _AlarmEditorState();
}

class _AlarmEditorState extends ConsumerState<_AlarmEditor> {
  late TimeOfDay _time;
  late Set<String> _daySet;
  late Set<String> _taskSet;
  late bool _preview;
  late bool _autoApply;
  bool _saving = false;
  String? _error;
  AlarmPreset? _preset;

  void _applyPreset(AlarmPreset p) => setState(() {
    final avail = widget.tasks.isEmpty
        ? p.tasks
        : p.tasks.where(widget.tasks.containsKey).toList();
    if (avail.isEmpty) {
      _preset = null;
      _error = 'Those tasks are not available on this server (${p.label}).';
      return;
    }
    _taskSet = avail.toSet();
    _preview = true;
    _autoApply = false;
    if (avail.length != p.tasks.length) {
      final missing = p.tasks.where((t) => !avail.contains(t)).join(', ');
      _preset = null;
      _error =
          'Not available on this server: $missing. Only the other tasks were selected.';
    } else {
      _preset = p;
      _error = null;
    }
  });

  Future<bool> _confirmDuplicates(Map<String, dynamic> candidate) async {
    final hits = alarmConflicts(candidate, widget.existing);
    if (hits.isEmpty) return true;
    final exact = hits.any((h) => h.exact);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        key: const ValueKey('alarm-conflict-dialog'),
        icon: const LucideIcon('octagon-alert', size: 26),
        title: Text(exact ? 'Duplicate alarm' : 'Overlapping alarm'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                exact
                    ? 'An alarm with the same days, time and tasks already exists.'
                    : 'Another alarm runs at an overlapping time on the same days.',
              ),
              const SizedBox(height: 8),
              for (final h in hits)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Text(
                    '• ${_alarmName(h.alarm)}: ${alarmSummary(h.alarm, widget.tasks)}',
                  ),
                ),
              const SizedBox(height: 4),
              const Text('Existing alarms are not changed.'),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Save anyway'),
          ),
        ],
      ),
    );
    return ok == true && mounted;
  }

  @override
  void initState() {
    super.initState();
    final a = widget.al;
    final parts = ('${a?['time'] ?? '09:00'}').split(':');
    _time = TimeOfDay(
      hour: int.tryParse(parts[0]) ?? 9,
      minute: int.tryParse(parts.length > 1 ? parts[1] : '0') ?? 0,
    );
    _daySet = ((a?['days'] as List?) ?? const []).cast<String>().toSet();
    _taskSet =
        ((a?['tasks'] as List?) ??
                const ['find_emails', 'send_emails', 'bulk_email'])
            .cast<String>()
            .toSet();
    _preview = a == null ? true : a['dry_run'] == true;
    _autoApply = a?['auto_apply'] == true;
  }

  String get _hhmm =>
      '${_time.hour.toString().padLeft(2, '0')}:${_time.minute.toString().padLeft(2, '0')}';

  Future<void> _save() async {
    if (_saving) return;
    if (_taskSet.isEmpty) {
      setState(() => _error = 'Pick at least one task.');
      return;
    }
    final candidate = <String, dynamic>{
      if (widget.al != null) 'id': widget.al!['id'],
      'time': _hhmm,
      'days': _daySet.toList(),
      'tasks': _taskSet.toList(),
    };
    if (!await _confirmDuplicates(candidate) || !mounted || _saving) return;
    if (widget.al == null && !_preview) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Run live every time?'),
          content: const Text(
            'This alarm will send real emails and apply on your accounts each time it fires, within your daily caps. '
            'Go back to turn on practice mode instead.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Back'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Keep live'),
            ),
          ],
        ),
      );
      if (ok != true || !mounted || _saving) return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final r = await requireClientFrom(ref).call('alarm_set', {
        if (widget.al != null) 'id': widget.al!['id'],
        if (_preset != null) 'label': _preset!.label,
        'time': _hhmm,
        'days': _daySet.toList(),
        'tasks': _taskSet.toList(),
        'auto_apply': _autoApply,
        'dry_run': _preview ? true : null,
      });
      if (r.isError || r.error != null) {
        throw ApiException(r.error ?? 'could not save');
      }
      final result = r.result;
      final alarm = result is Map ? result['alarm'] : null;
      if (alarm is! Map<String, dynamic> ||
          alarm['id'] is! String ||
          (alarm['id'] as String).trim().isEmpty ||
          (widget.al != null && alarm['id'] != widget.al!['id']) ||
          alarm['label'] is! String ||
          alarm['time'] is! String ||
          alarm['days'] is! List ||
          alarm['tasks'] is! List ||
          alarm['enabled'] is! bool) {
        throw ApiException('Alarm save was not confirmed by the server.');
      }
      // Older hub versions return next beside the saved row.
      final saved = {...alarm, 'next': alarm['next'] ?? result['next']};
      if (mounted) Navigator.pop(context, saved);
    } catch (e) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = '$e';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    final canApplyToFinds =
        _taskSet.contains('scan_posts') || _taskSet.contains('global_search');
    return NrSheet(
      title: widget.al == null ? 'New alarm' : 'Edit alarm',
      footer: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Semantics(
                liveRegion: true,
                child: Text(
                  _error!,
                  style: nrText(
                    context,
                    size: 14,
                    color: AppTheme.errorOf(context),
                  ),
                ),
              ),
            ),
          NrButton(label: 'Save alarm', busy: _saving, onPressed: _save),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Material(
            color: AppTheme.softOf(context),
            borderRadius: BorderRadius.circular(AppTheme.radiusField),
            child: InkWell(
              key: const ValueKey('alarm-editor-time'),
              borderRadius: BorderRadius.circular(AppTheme.radiusField),
              onTap: () async {
                final t = await showTimePicker(
                  context: context,
                  initialTime: _time,
                );
                if (t != null && mounted) setState(() => _time = t);
              },
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 20,
                  vertical: 14,
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Text(
                              alarmClock(_hhmm),
                              style: nrText(
                                context,
                                size: 44,
                                weight: FontWeight.w800,
                                height: 1.15,
                              ),
                            ),
                          ),
                          Text('Server time. Tap to change.', style: muted),
                        ],
                      ),
                    ),
                    LucideIcon(
                      'pencil',
                      size: 20,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 20),
          const NrSectionTitle('Repeat', size: 16),
          const SizedBox(height: 8),
          Row(
            children: [
              for (final d in _days)
                Expanded(
                  child: _DayToggle(
                    key: ValueKey('alarm-day:$d'),
                    label: _dayLabel[d]!,
                    selected: _daySet.contains(d),
                    onTap: () => setState(
                      () => _daySet.contains(d)
                          ? _daySet.remove(d)
                          : _daySet.add(d),
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            _daySet.isEmpty
                ? 'Every day. Pick days to limit it.'
                : _dayText(_days.where(_daySet.contains).toList()),
            style: muted,
          ),
          const SizedBox(height: 24),
          const NrSectionTitle('What to do', size: 16),
          if (widget.al == null) ...[
            const SizedBox(height: 4),
            Text('Start from a ready-made mix or pick your own.', style: muted),
            const SizedBox(height: 4),
            Wrap(
              spacing: 8,
              children: [
                for (final p in alarmPresets)
                  ChoiceChip(
                    key: ValueKey('alarm-preset:${p.id}'),
                    label: Text(p.title),
                    tooltip: p.description,
                    selected: _preset?.id == p.id,
                    onSelected: (_) => _applyPreset(p),
                  ),
              ],
            ),
            if (_preset != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(_preset!.description, style: muted),
              ),
            const SizedBox(height: 12),
          ],
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                'Tasks',
                style: nrText(context, size: 14, weight: FontWeight.w600),
              ),
              TextButton(
                onPressed: () => setState(() {
                  _preset = null;
                  _taskSet = {
                    'find_emails',
                    'send_emails',
                    'bulk_email',
                    'linkedin_apply',
                    'naukri_apply',
                  };
                }),
                child: const Text('Pick all daily tasks'),
              ),
            ],
          ),
          Wrap(
            spacing: 8,
            children: [
              for (final e in widget.tasks.entries)
                FilterChip(
                  label: Text('${e.value}'),
                  selected: _taskSet.contains(e.key),
                  onSelected: (v) => setState(() {
                    _preset = null;
                    v ? _taskSet.add(e.key) : _taskSet.remove(e.key);
                  }),
                ),
            ],
          ),
          const SizedBox(height: 16),
          NrGroup(
            children: [
              if (canApplyToFinds)
                NrSwitchRow(
                  title: 'Also apply to the jobs it finds',
                  value: _autoApply,
                  onChanged: (v) => setState(() => _autoApply = v),
                ),
              NrSwitchRow(
                switchKey: const ValueKey('alarm-practice'),
                title: 'Practice mode',
                subtitle: _preview ? 'Nothing is sent or submitted.' : 'Off: follows your profile. If sending is on there, real emails and applications go out.',
                value: _preview,
                onChanged: (v) => setState(() => _preview = v),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Text(
            key: const ValueKey('alarm-editor-summary'),
            alarmSummary({
              'time': _hhmm,
              'days': _days.where(_daySet.contains).toList(),
              'tasks': _taskSet.toList(),
              'dry_run': _preview ? true : null,
              if (widget.al != null) 'enabled': widget.al!['enabled'],
            }, widget.tasks),
            style: muted,
          ),
        ],
      ),
    );
  }
}

/// One weekday in a row of seven that always fits the width.
class _DayToggle extends StatelessWidget {
  const _DayToggle({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
  });
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: selected,
    child: InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: AnimatedContainer(
        duration: nrMotion(context, 160),
        height: 48,
        margin: const EdgeInsets.symmetric(horizontal: 2),
        padding: const EdgeInsets.symmetric(horizontal: 4),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: selected ? AppTheme.primary : AppTheme.softOf(context),
          borderRadius: BorderRadius.circular(14),
        ),
        child: FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            // "Mo" when seven full names would not fit at one size.
            MediaQuery.textScalerOf(context).scale(1) *
                        390 /
                        MediaQuery.sizeOf(context).width >
                    1.25
                ? label.substring(0, 2)
                : label,
            semanticsLabel: label,
            style: nrText(
              context,
              size: 13,
              weight: FontWeight.w600,
              color: selected
                  ? Colors.white
                  : AppTheme.textSecondaryOf(context),
            ),
          ),
        ),
      ),
    ),
  );
}
