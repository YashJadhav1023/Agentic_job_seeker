import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/queue_banner.dart';
import 'tool_run_screen.dart' show requireClientFrom;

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

/// Alarm-style schedule: at a clock time the server runs a list of tasks by itself (find HR emails, send emails, bulk
/// email, LinkedIn apply, Naukri apply ...). Tasks that start together wait in the run queue, six at a time.
class ScheduleScreen extends ConsumerStatefulWidget {
  const ScheduleScreen({
    super.key,
    this.embedded = false,
    this.leading = const [],
  });

  /// Rendered inside Runs & Schedule instead of as its own page.
  final bool embedded;

  /// Widgets shown above the schedule when [embedded].
  final List<Widget> leading;

  @override
  ConsumerState<ScheduleScreen> createState() => _ScheduleScreenState();
}

class _ScheduleScreenState extends ConsumerState<ScheduleScreen> {
  final _confirmedAlarms = <String, Map<String, dynamic>>{};
  final _scrollController = ScrollController();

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
    final preview = args['dry_run'] == true;
    final ok =
        preview ||
        await showDialog<bool>(
              context: context,
              builder: (c) => AlertDialog(
                icon: const Icon(Icons.warning_amber_rounded),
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
    if (!ok || !context.mounted) return;
    try {
      final r = await requireClientFrom(ref).call('alarm_run_now', args);
      if (!context.mounted) return;
      ref.invalidate(queueProvider);
      ref.invalidate(runsProvider);
      final entries = r.result is Map ? r.result['started'] : null;
      final started = entries is List ? entries : const [];
      final accepted = started
          .where(
            (e) =>
                e is Map &&
                e['error'] == null &&
                e['run_id'] is String &&
                (e['run_id'] as String).trim().isNotEmpty,
          )
          .toList();
      final queued = accepted.where((e) => (e as Map)['queued'] == true).length;
      final failed = started.length - accepted.length;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            r.isError
                ? (r.error ?? 'failed')
                : entries is! List
                ? 'Invalid schedule response; no tasks confirmed.'
                : 'Started ${accepted.length} task(s)${queued > 0 ? ', $queued waiting in the queue' : ''}${failed > 0 ? ', $failed failed' : ''}',
          ),
        ),
      );
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$e')));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    if (ref.watch(clientProvider) == null) {
      if (widget.embedded) {
        return ListView(
          controller: _scrollController,
          padding: nrScreenPadding,
          children: [
            ...widget.leading,
            const NotConnectedCard(
              message:
                  'Connect your server to create alarms and run scheduled tasks.',
            ),
          ],
        );
      }
      return Scaffold(
        appBar: AppBar(title: const Text('Schedule')),
        body: ContentFrame(
          maxWidth: 960,
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: const [
              NotConnectedCard(
                message:
                    'Connect your server to create alarms and run scheduled tasks.',
              ),
            ],
          ),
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
    if (widget.embedded) return _embedded(context, alarms);
    return Scaffold(
      appBar: AppBar(title: const Text('Schedule')),
      floatingActionButton: !alarms.hasValue || alarms.hasError
          ? null
          : FloatingActionButton.extended(
              onPressed: () => _edit(
                context,
                ref,
                null,
                (alarms.value?['tasks'] as Map?)?.cast<String, dynamic>() ??
                    const {},
              ),
              icon: const Icon(Icons.alarm_add_rounded),
              label: const Text('New alarm'),
            ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: alarms,
          onRetry: () => ref.invalidate(alarmsProvider),
          data: (d) {
            final list = [
              ..._confirmedAlarms.values.toList().reversed,
              for (final al
                  in ((d['alarms'] as List?) ?? const [])
                      .cast<Map<String, dynamic>>())
                if (!_confirmedAlarms.containsKey(al['id'])) al,
            ];
            final tasks = ((d['tasks'] as Map?) ?? const {})
                .cast<String, dynamic>();
            return RefreshIndicator(
              onRefresh: () => ref.refresh(alarmsProvider.future),
              child: ListView(
                controller: _scrollController,
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
                children: [
                  const QueueBanner(),
                  // 6-Slot High Concurrency Engine Banner
                  Container(
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        colors: [
                          AppTheme.surfaceOf(context),
                          AppTheme.softOf(context),
                        ],
                        begin: AlignmentDirectional.topStart,
                        end: AlignmentDirectional.bottomEnd,
                      ),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: AppTheme.primary.withValues(alpha: 0.3),
                      ),
                    ),
                    child: Row(
                      children: [
                        Container(
                          padding: const EdgeInsets.all(8),
                          decoration: BoxDecoration(
                            color: AppTheme.primary.withValues(alpha: 0.15),
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Icon(
                            Icons.bolt_rounded,
                            color: AppTheme.textSecondaryOf(context),
                            size: 22,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    'Parallel Engine',
                                    style: TextStyle(
                                      fontWeight: FontWeight.w700,
                                      fontSize: 14,
                                      color: AppTheme.textOf(context),
                                    ),
                                  ),
                                  StatusChip('6 Slots Max', isMini: true),
                                ],
                              ),
                              SizedBox(height: 4),
                              Text(
                                'Alarms dispatch tasks simultaneously in parallel without blocking each other.',
                                style: TextStyle(
                                  fontSize: 12,
                                  color: AppTheme.textSecondaryOf(context),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  Text(
                    'Server time ${'${d['server_time']}'.replaceFirst('T', ' ')}',
                    style: TextStyle(
                      color: AppTheme.textMutedOf(context),
                      fontSize: 12,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Card(
                    child: ListTile(
                      leading: Container(
                        padding: const EdgeInsets.all(8),
                        decoration: BoxDecoration(
                          color: AppTheme.primary.withValues(alpha: 0.15),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Icon(
                          Icons.play_circle_fill_rounded,
                          color: AppTheme.primaryOf(context),
                          size: 22,
                        ),
                      ),
                      title: const Text(
                        'Run all daily tasks now',
                        style: TextStyle(fontWeight: FontWeight.w700),
                      ),
                      subtitle: const Text(
                        'Spawns up to 6 concurrent tasks: HR search, email sending, LinkedIn, Naukri',
                      ),
                      trailing: PopupMenuButton<bool>(
                        icon: const Icon(Icons.more_vert),
                        onSelected: (preview) => _runNow(context, ref, {
                          'tasks': ['all'],
                          'dry_run': preview,
                        }, 'Running every daily task'),
                        itemBuilder: (_) => const [
                          PopupMenuItem(
                            value: true,
                            child: Text('Preview (dry run)'),
                          ),
                          PopupMenuItem(value: false, child: Text('Run live')),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  if (list.isEmpty)
                    Padding(
                      padding: EdgeInsets.all(24),
                      child: Text(
                        'No alarms yet. Tap New alarm, pick a time and the tasks, and the server runs them every day by itself.',
                        textAlign: TextAlign.center,
                        style: TextStyle(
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
                ],
              ),
            );
          },
        ),
      ),
    );
  }

  /// The Schedule view inside Runs & Schedule (no app bar or FAB; the
  /// Runs header and segmented control come in as [ScheduleScreen.leading]).
  Widget _embedded(
    BuildContext context,
    AsyncValue<Map<String, dynamic>> alarms,
  ) {
    final ready = alarms.hasValue && !alarms.hasError;
    final tasks = ((alarms.value?['tasks'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final muted = AppTheme.textMutedOf(context);
    final d = alarms.value;
    final list = d == null
        ? const <Map<String, dynamic>>[]
        : [
            ..._confirmedAlarms.values.toList().reversed,
            for (final al
                in ((d['alarms'] as List?) ?? const [])
                    .cast<Map<String, dynamic>>())
              if (!_confirmedAlarms.containsKey(al['id'])) al,
          ];
    return RefreshIndicator(
      onRefresh: () => ref.refresh(alarmsProvider.future),
      child: ListView(
        controller: _scrollController,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: nrScreenPadding,
        children: [
          ...widget.leading,
          Row(
            children: [
              Expanded(
                child: Text(
                  'Parallel Engine · 6 slots max',
                  style: nrText(
                    context,
                    size: 11.5,
                    weight: FontWeight.w700,
                    color: muted,
                  ),
                ),
              ),
              Material(
                key: const ValueKey('schedule:new-alarm'),
                color: AppTheme.primarySoftOf(context),
                borderRadius: BorderRadius.circular(12),
                child: InkWell(
                  borderRadius: BorderRadius.circular(12),
                  onTap: ready ? () => _edit(context, ref, null, tasks) : null,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 6,
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        LucideIcon(
                          'plus',
                          size: 14,
                          color: AppTheme.primaryTextOf(context),
                        ),
                        const SizedBox(width: 4),
                        Text(
                          'New Alarm',
                          style: nrText(
                            context,
                            size: 11.5,
                            weight: FontWeight.w700,
                            color: AppTheme.primaryTextOf(context),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          if (alarms.isLoading && !alarms.hasValue)
            const Padding(
              padding: EdgeInsets.all(32),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (alarms.hasError && !alarms.hasValue)
            InfoNotice(
              attention: true,
              message: 'Alarms could not be loaded: ${alarms.error}',
              action: TextButton(
                onPressed: () => ref.invalidate(alarmsProvider),
                child: const Text('Try again'),
              ),
            )
          else ...[
            if (list.isEmpty)
              NrCard(
                padding: const EdgeInsets.all(20),
                child: Text(
                  'No alarms yet. Tap New Alarm, pick a time and the tasks, and the server runs them every day by itself.',
                  textAlign: TextAlign.center,
                  style: nrText(context, size: 12, color: muted),
                ),
              ),
            for (final al in list)
              Semantics(
                key: ValueKey('alarm:${al['label']}:${al['time']}:${al['id']}'),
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
            NrCard(
              padding: const EdgeInsets.fromLTRB(14, 6, 4, 6),
              child: Row(
                children: [
                  NrIconTile(
                    'play',
                    background: AppTheme.primarySoftOf(context),
                    foreground: AppTheme.primaryTextOf(context),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Run all daily tasks now',
                          style: nrText(
                            context,
                            size: 12.5,
                            weight: FontWeight.w700,
                          ),
                        ),
                        Text(
                          'Up to 6 tasks at once: HR search, email sending, LinkedIn, Naukri',
                          style: nrText(context, size: 10.5, color: muted),
                        ),
                      ],
                    ),
                  ),
                  PopupMenuButton<bool>(
                    icon: const Icon(Icons.more_vert),
                    onSelected: (preview) => _runNow(context, ref, {
                      'tasks': ['all'],
                      'dry_run': preview,
                    }, 'Running every daily task'),
                    itemBuilder: (_) => const [
                      PopupMenuItem(
                        value: true,
                        child: Text('Preview (dry run)'),
                      ),
                      PopupMenuItem(value: false, child: Text('Run live')),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 10),
            const QueueBanner(),
            if (d?['server_time'] != null)
              Text(
                'Server time ${'${d!['server_time']}'.replaceFirst('T', ' ')}',
                style: nrText(context, size: 10.5, color: muted),
              ),
          ],
        ],
      ),
    );
  }

  Future<void> _edit(
    BuildContext context,
    WidgetRef ref,
    Map<String, dynamic>? al,
    Map<String, dynamic> tasks,
  ) async {
    final saved = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _AlarmEditor(al: al, tasks: tasks),
    );
    if (saved == null || !context.mounted) return;
    setState(() {
      final id = saved['id'] as String;
      _confirmedAlarms.remove(id);
      _confirmedAlarms[id] = saved;
    });
    if (_scrollController.hasClients) _scrollController.jumpTo(0);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('Saved: ${saved['label']} at ${saved['time']}')),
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

  /// `09:00` from the server shown as `9:00 AM`, like the design.
  static String _clock(Object? raw) {
    final parts = '${raw ?? ''}'.split(':');
    final h = int.tryParse(parts.first);
    final m = parts.length > 1 ? parts[1].padLeft(2, '0') : '00';
    if (h == null || h < 0 || h > 23) return '${raw ?? ''}';
    final hour = h % 12 == 0 ? 12 : h % 12;
    return '$hour:$m ${h < 12 ? 'AM' : 'PM'}';
  }

  @override
  Widget build(BuildContext context) {
    final al = widget.al;
    final tasks = widget.tasks;
    final enabled = al['enabled'] == true;
    final days = ((al['days'] as List?) ?? const []).cast<String>();
    final last = (al['last'] as Map?)?.cast<String, dynamic>();
    final lastRuns = ((last?['runs'] as List?) ?? const [])
        .cast<Map<String, dynamic>>();
    final failed = lastRuns.where((r) => r['error'] != null).length;
    final dry = al['dry_run'];
    final taskList = ((al['tasks'] as List?) ?? const []).cast<String>();
    final muted = AppTheme.textMutedOf(context);
    final status = [
      if (enabled && al['next'] != null)
        'Next: ${'${al['next']}'.replaceFirst('T', ' ')}',
      if (!enabled) 'Alarm disabled',
      if (last != null)
        'Last run: ${'${last['at']}'.replaceFirst('T', ' ')}${failed > 0 ? ' ($failed failed)' : ''}',
    ].join('  ·  ');

    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: NrCard(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _clock(al['time']),
                        style: nrText(
                          context,
                          size: 16,
                          weight: FontWeight.w800,
                          height: 1.1,
                          color: enabled ? null : muted,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${al['label'] ?? 'Alarm'}',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 12.5,
                          weight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        days.isEmpty
                            ? 'Every day'
                            : days.map((d) => _dayLabel[d] ?? d).join(' · '),
                        style: nrText(context, size: 10.5, color: muted),
                      ),
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          ExcludeSemantics(
                            child: Icon(
                              dry == true
                                  ? Icons.shield_outlined
                                  : (dry == false
                                        ? Icons.bolt_rounded
                                        : Icons.tune_rounded),
                              size: 12,
                              color: muted,
                            ),
                          ),
                          const SizedBox(width: 4),
                          Flexible(
                            child: Text(
                              dry == true
                                  ? 'Preview only (dry run)'
                                  : (dry == false
                                        ? 'Live actions'
                                        : 'Uses Safety settings'),
                              style: nrText(context, size: 10.5, color: muted),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                Switch(value: enabled, onChanged: _toggling ? null : _toggle),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 4,
              runSpacing: 4,
              children: [
                for (final t in taskList)
                  NrBadge(
                    '${tasks[t] ?? t}',
                    background: AppTheme.primarySoftOf(context),
                    foreground: AppTheme.primaryTextOf(context),
                    fontSize: 10,
                    radius: 6,
                  ),
              ],
            ),
            if (status.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(status, style: nrText(context, size: 10.5, color: muted)),
            ],
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: widget.onEdit,
                    style: OutlinedButton.styleFrom(
                      foregroundColor: AppTheme.textSecondaryOf(context),
                      side: BorderSide(color: AppTheme.borderOf(context)),
                      visualDensity: VisualDensity.compact,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(8),
                      ),
                      textStyle: nrText(
                        context,
                        size: 11,
                        weight: FontWeight.w700,
                      ),
                    ),
                    child: const Text('Edit Features'),
                  ),
                ),
                const SizedBox(width: 8),
                NrSoftButton(
                  label: 'Run Now',
                  fontSize: 11,
                  onPressed: () => widget.onRun(context, ref, {
                    'id': al['id'],
                    'dry_run': dry == true,
                  }, '“${al['label']}”'),
                ),
                IconButton(
                  tooltip: 'Delete alarm',
                  visualDensity: VisualDensity.compact,
                  icon: Icon(
                    Icons.delete_outline_rounded,
                    size: 18,
                    color: muted,
                  ),
                  onPressed: _delete,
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
  const _AlarmEditor({required this.al, required this.tasks});
  final Map<String, dynamic>? al;
  final Map<String, dynamic> tasks;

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
    if (widget.al == null && !_preview) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Run live every time?'),
          content: const Text(
            'This alarm will send real emails and apply on your accounts each time it fires, within your daily caps. '
            'You can switch to preview only.',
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
    return Padding(
      padding: EdgeInsets.only(
        bottom: MediaQuery.of(context).viewInsets.bottom,
      ),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              widget.al == null ? 'New alarm' : 'Edit alarm',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 12),
            InkWell(
              key: const ValueKey('alarm-editor-time'),
              borderRadius: BorderRadius.circular(14),
              onTap: () async {
                final t = await showTimePicker(
                  context: context,
                  initialTime: _time,
                );
                if (t != null) setState(() => _time = t);
              },
              child: Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 12,
                ),
                decoration: BoxDecoration(
                  color: AppTheme.surfaceOf(context),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.access_time_rounded),
                    const SizedBox(width: 12),
                    Text(
                      _hhmm,
                      style: const TextStyle(
                        fontSize: 30,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Flexible(
                      child: Text(
                        'Tap to change',
                        style: TextStyle(
                          color: AppTheme.textMutedOf(context),
                          fontSize: 12,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            const Text('Repeat', style: TextStyle(fontWeight: FontWeight.w700)),
            Wrap(
              spacing: 6,
              children: [
                for (final d in _days)
                  FilterChip(
                    label: Text(_dayLabel[d]!),
                    selected: _daySet.contains(d),
                    onSelected: (v) =>
                        setState(() => v ? _daySet.add(d) : _daySet.remove(d)),
                  ),
              ],
            ),
            Text(
              'No day selected = every day',
              style: TextStyle(
                color: AppTheme.textMutedOf(context),
                fontSize: 12,
              ),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                const Text(
                  'Tasks',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                const Spacer(),
                TextButton(
                  onPressed: () => setState(
                    () => _taskSet = {
                      'find_emails',
                      'send_emails',
                      'bulk_email',
                      'linkedin_apply',
                      'naukri_apply',
                    },
                  ),
                  child: const Text('All daily tasks'),
                ),
              ],
            ),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                for (final e in widget.tasks.entries)
                  FilterChip(
                    label: Text('${e.value}'),
                    selected: _taskSet.contains(e.key),
                    onSelected: (v) => setState(
                      () => v ? _taskSet.add(e.key) : _taskSet.remove(e.key),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            if (_taskSet.contains('scan_posts') ||
                _taskSet.contains('global_search'))
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Apply to what the scan / search finds'),
                value: _autoApply,
                onChanged: (v) => setState(() => _autoApply = v),
              ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Preview only (dry run)'),
              subtitle: Text(
                _preview ? 'Nothing is sent or submitted.' : 'Off: uses your profile safety setting. If live actions are confirmed there, real emails go out.',
              ),
              value: _preview,
              onChanged: (v) => setState(() => _preview = v),
            ),
            if (_error != null)
              Text(
                _error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            const SizedBox(height: 8),
            Row(
              children: [
                TextButton(
                  onPressed: () => context.pop(),
                  child: const Text('Cancel'),
                ),
                const Spacer(),
                FilledButton.icon(
                  onPressed: _saving ? null : _save,
                  icon: _saving
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.alarm_on_rounded),
                  label: const Text('Save alarm'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
