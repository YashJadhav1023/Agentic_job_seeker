import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/log_view.dart';
import '../widgets/queue_banner.dart';
import 'tool_run_screen.dart' show requireClientFrom;

bool runIsRunning(Map<String, dynamic> run) =>
    run['running'] == true || run['state'] == 'running';
bool runIsQueued(Map<String, dynamic> run) =>
    run['queued'] == true || run['state'] == 'queued';
bool runIsFailed(Map<String, dynamic> run) =>
    !const {'cancelled', 'canceled', 'aborted'}.contains(run['state']) &&
    (const {'failed', 'error'}.contains(run['state']) ||
        (run['exit_code'] is num && run['exit_code'] != 0));

String runTitle(String kind) => switch (kind) {
  'global-search' || 'multi-board-search' => 'Job discovery',
  'autopilot-selected' ||
  'selected-apply' ||
  'applications-selected' => 'Selected applications',
  'apply-linkedin' => 'LinkedIn applications',
  'apply-naukri' => 'Naukri applications',
  'apply-indeed' => 'Indeed applications',
  'career-apply' => 'Company applications',
  'career' => 'Company job discovery',
  'autopilot' => 'Full Autopilot',
  'autopilot-email' => 'Autopilot email',
  'post-scan' => 'Hiring post discovery',
  'naukri-resume' => 'Naukri resume update',
  _ =>
    kind.isEmpty
        ? 'Background task'
        : kind.replaceAll('-', ' ').replaceAll('_', ' '),
};

List<Map<String, dynamic>> runOutcomes(Map<String, dynamic> run) {
  final raw = run['application_outcomes'] ?? run['outcomes'];
  return raw is List
      ? raw
            .whereType<Map>()
            .map((item) => item.cast<String, dynamic>())
            .toList()
      : const [];
}

bool runNeedsReview(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  final review = summary is Map ? summary['applications_needing_review'] : null;
  if (review is num && review > 0) return true;
  const reviewStates = {
    'form_unconfirmed',
    'requires_input',
    'login_required',
    'needs_review',
    'blocked',
  };
  const reviewStatuses = {
    'no_form',
    'unresolved',
    'unconfirmed',
    'login',
    'captcha',
  };
  return runOutcomes(run).any((outcome) {
    final state = outcome['state'];
    if (state != null) return reviewStates.contains(state);
    return reviewStates.contains(outcome['status']) ||
        reviewStatuses.contains(outcome['status']);
  });
}

String formatRunTime(Object? raw) {
  final text = '${raw ?? ''}'.trim();
  if (text.isEmpty) return '';
  final parsed = DateTime.tryParse(text);
  if (parsed == null) return text;
  final local = parsed.toLocal();
  final y = local.year.toString().padLeft(4, '0');
  final m = local.month.toString().padLeft(2, '0');
  final d = local.day.toString().padLeft(2, '0');
  final hh = local.hour.toString().padLeft(2, '0');
  final mm = local.minute.toString().padLeft(2, '0');
  return '$y-$m-$d $hh:$mm';
}

String runOriginLabel(Map<String, dynamic> run) => switch (run['origin']) {
  'manual' => 'Manual',
  'interval' => 'Scheduled interval',
  'alarm' => 'Alarm task',
  _ => '',
};

String runOutcomeText(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  if (summary is! Map) return '';
  const labels = <String, (String, String)>{
    'contacts_found': ('new contact', 'new contacts'),
    'emails_sent': ('email sent', 'emails sent'),
    'applications_submitted': (
      'confirmed application',
      'confirmed applications',
    ),
    'drafts': ('email draft', 'email drafts'),
    'previewed': ('application preview', 'application previews'),
    'applications_needing_review': (
      'needs review / failed',
      'need review / failed',
    ),
    'applications_retryable': (
      'technical error · retry later',
      'technical errors · retry later',
    ),
    'applications_closed': ('closed posting', 'closed postings'),
    'applications_cancelled': (
      'cancelled application',
      'cancelled applications',
    ),
    'email_failures': ('email failure', 'email failures'),
  };
  return labels.entries
      .where((entry) => summary[entry.key] is num)
      .map((entry) {
        final count = summary[entry.key] as num;
        final label = count == 1 ? entry.value.$1 : entry.value.$2;
        return '$count $label';
      })
      .join(' · ');
}

String runNotice(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  if (summary is! Map) return '';
  final notice = summary['notice'];
  return notice is String ? notice.trim() : '';
}

bool _isContactLookup(Map<String, dynamic> run) {
  final kind = '${run['kind'] ?? ''}';
  return kind.startsWith('hr-') ||
      const {
        'find_contact',
        'find_contacts',
        'find_hr_emails',
        'task-find_contact',
        'task-find_contacts',
        'task-find_hr_emails',
      }.contains(kind);
}

String? _runModeLabel(Map<String, dynamic> run) {
  if (_isContactLookup(run) || const {'career', 'multi-board-search'}.contains(run['kind'])) {
    return 'Lookup only';
  }
  return run['dry_run'] == true ? 'Preview' : null;
}

String _runDescription(Map<String, dynamic> run) {
  if (runIsQueued(run)) {
    return 'Waiting to start. Progress will update automatically.';
  }
  if (runIsRunning(run)) {
    return 'Working on your request. Open to follow progress.';
  }
  if (runNeedsReview(run)) {
    return 'Some applications need your review before continuing.';
  }
  if (runIsFailed(run)) {
    return 'This task could not finish. Open details to see what happened.';
  }
  if (const {'cancelled', 'canceled', 'aborted'}.contains(run['state'])) {
    return 'This task was stopped.';
  }
  if (run['state'] == 'ok') {
    if (_isContactLookup(run)) {
      return 'Contact discovery finished. This does not send emails.';
    }
    if (_runModeLabel(run) == 'Lookup only') {
      return 'Job discovery finished. No emails or applications submitted.';
    }
    return run['dry_run'] == true
        ? 'Preview finished. No emails or applications submitted.'
        : 'Process finished. Check confirmed outcomes below.';
  }
  return 'Open this task to see its latest status.';
}

Future<bool> _cancelTask(
  BuildContext context,
  WidgetRef ref,
  String runId,
) async {
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: const Text('Stop this task?'),
      content: const Text(
        'Queued work will be cancelled and running work will be asked to stop. Actions already completed remain in the application history.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogContext, false),
          child: const Text('Keep running'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(dialogContext, true),
          child: const Text('Stop task'),
        ),
      ],
    ),
  );
  if (confirmed != true || !context.mounted) return false;
  final response = await requireClientFrom(ref)
      .call('cancel_run', {'run_id': runId});
  if (response.isError) {
    throw ApiException(response.error ?? 'The task could not be stopped.');
  }
  return true;
}

class RunsScreen extends ConsumerStatefulWidget {
  const RunsScreen({super.key});
  @override
  ConsumerState<RunsScreen> createState() => _RunsScreenState();
}

enum _RunFilter { all, active, review, failed }

class _RunsScreenState extends ConsumerState<RunsScreen>
    with WidgetsBindingObserver {
  Timer? _timer;
  _RunFilter _filter = _RunFilter.all;
  bool _foreground = true;
  bool _visible = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!mounted || !_foreground || !_visible) return;
      final value = ref.read(runsProvider);
      if (!value.isLoading &&
          (value.value?.any((run) => runIsRunning(run) || runIsQueued(run)) ??
              false)) {
        ref.invalidate(runsProvider);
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
    return Scaffold(
      appBar: AppBar(
        title: const Text('Run History'),
        actions: [
          IconButton(
            tooltip: 'Refresh progress',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () => ref.invalidate(runsProvider),
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<List<Map<String, dynamic>>>(
          value: ref.watch(runsProvider),
          onRetry: () => ref.invalidate(runsProvider),
          data: (all) {
            final active = all
                .where((run) => runIsRunning(run) || runIsQueued(run))
                .length;
            final review = all.where(runNeedsReview).length;
            final failed = all.where(runIsFailed).length;
            final list = switch (_filter) {
              _RunFilter.all => all,
              _RunFilter.active =>
                all
                    .where((run) => runIsRunning(run) || runIsQueued(run))
                    .toList(),
              _RunFilter.review => all.where(runNeedsReview).toList(),
              _RunFilter.failed => all.where(runIsFailed).toList(),
            };
            return RefreshIndicator(
              onRefresh: () async {
                ref.invalidate(queueProvider);
                await ref.refresh(runsProvider.future).then<void>((_) {});
              },
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
                children: [
                  Text(
                    'See what is moving forward.',
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Follow searches and applications from queue to outcome. A finished task does not always mean an application was submitted.',
                  ),
                  const SizedBox(height: 16),
                  Wrap(
                    key: const ValueKey('runs-mode-bar'),
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      ChoiceChip(
                        key: const ValueKey('runs-mode:timeline'),
                        avatar: const Icon(Icons.timeline_rounded, size: 18),
                        label: const Text('Live Timeline'),
                        selected: true,
                        onSelected: (_) {},
                      ),
                      ActionChip(
                        key: const ValueKey('runs-mode:schedule'),
                        avatar: const Icon(
                          Icons.calendar_month_outlined,
                          size: 18,
                        ),
                        label: const Text('Schedule'),
                        onPressed: () => context.push('/schedule'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  const QueueBanner(),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final item in [
                        (_RunFilter.all, 'All ${all.length}'),
                        (_RunFilter.active, 'In progress $active'),
                        (_RunFilter.review, 'Needs review $review'),
                        (_RunFilter.failed, 'Failed $failed'),
                      ])
                        ChoiceChip(
                          label: Text(item.$2),
                          selected: _filter == item.$1,
                          onSelected: (_) => setState(() => _filter = item.$1),
                        ),
                    ],
                  ),
                  const SizedBox(height: 20),
                  if (list.isEmpty)
                    EmptyState(
                      icon: Icons.timelapse_rounded,
                      title: _filter == _RunFilter.all
                          ? 'Your progress starts with a search'
                          : 'No tasks in this view',
                      message: 'Searches and application tasks appear here as they are queued, run and completed.',
                      action: FilledButton.icon(
                        onPressed: () => context.go('/search'),
                        icon: const Icon(Icons.search_rounded),
                        label: const Text('Discover jobs'),
                      ),
                    ),
                  for (final run in list)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 14),
                      child: _RunCard(run),
                    ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}

class _RunCard extends StatelessWidget {
  const _RunCard(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) => Card(
    child: InkWell(
      borderRadius: BorderRadius.circular(20),
      onTap: () =>
          context.push('/runs/${Uri.encodeComponent('${run['run_id']}')}'),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  runIsQueued(run)
                      ? Icons.schedule_rounded
                      : runIsRunning(run)
                      ? Icons.timelapse_rounded
                      : runIsFailed(run)
                      ? Icons.error_outline_rounded
                      : Icons.task_alt_rounded,
                  color: runIsFailed(run)
                      ? AppTheme.errorOf(context)
                      : AppTheme.primaryOf(context),
                  size: 24,
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Text(
                    runTitle('${run['kind'] ?? ''}'),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                Icon(
                  Icons.chevron_right_rounded,
                  color: AppTheme.textMutedOf(context),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                StatusChip('${run['state'] ?? 'unknown'}'),
                if (_runModeLabel(run) case final mode?) StatusChip(mode),
                if (runNeedsReview(run)) const StatusChip('needs_review'),
              ],
            ),
            const SizedBox(height: 12),
            Text(_runDescription(run)),
            if (runOriginLabel(run).isNotEmpty) Text(runOriginLabel(run)),
            if (runOutcomeText(run).isNotEmpty) Text(runOutcomeText(run)),
            if (runNotice(run) case final notice when notice.isNotEmpty) ...[
              const SizedBox(height: 10),
              InfoNotice(attention: true, message: notice),
            ],
            if (formatRunTime(run['started']) case final started
                when started.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                started,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
    ),
  );
}

class RunDetailScreen extends ConsumerStatefulWidget {
  const RunDetailScreen({super.key, required this.runId});
  final String runId;
  @override
  ConsumerState<RunDetailScreen> createState() => _RunDetailScreenState();
}

class _RunDetailScreenState extends ConsumerState<RunDetailScreen>
    with WidgetsBindingObserver {
  Timer? _timer;
  bool _foreground = true;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 3), (_) {
      if (!mounted || !_foreground) return;
      final value = ref.read(runDetailProvider(widget.runId));
      final run = value.value;
      if (!value.isLoading &&
          (value.hasError ||
              run != null && (runIsRunning(run) || runIsQueued(run)))) {
        ref.invalidate(runDetailProvider(widget.runId));
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground) ref.invalidate(runDetailProvider(widget.runId));
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _cancel() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      if (await _cancelTask(context, ref, widget.runId) && mounted) {
        ref.invalidate(runDetailProvider(widget.runId));
        ref.invalidate(runsProvider);
        ref.invalidate(queueProvider);
        ref.invalidate(jobsProvider);
      }
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$error')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(runDetailProvider(widget.runId), (previous, next) {
      final before = previous?.value;
      final after = next.value;
      if (before != null &&
          after != null &&
          (runIsRunning(before) || runIsQueued(before)) &&
          !runIsRunning(after) &&
          !runIsQueued(after)) {
        ref.invalidate(runsProvider);
        ref.invalidate(jobsProvider);
        ref.invalidate(statusProvider);
      }
    });
    return Scaffold(
      appBar: AppBar(
        title: const Text('Task progress'),
        actions: [
          IconButton(
            tooltip: 'Refresh task',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () => ref.invalidate(runDetailProvider(widget.runId)),
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: ref.watch(runDetailProvider(widget.runId)),
          onRetry: () => ref.invalidate(runDetailProvider(widget.runId)),
          data: (run) {
            final active = runIsRunning(run) || runIsQueued(run);
            final outcomes = runOutcomes(run);
            final summary = run['outcome_summary'] is Map
                ? (run['outcome_summary'] as Map).cast<String, dynamic>()
                : const <String, dynamic>{};
            final discovered = (summary['discovered_jobs'] as List? ?? const [])
                .whereType<Map>()
                .map((j) => j.cast<String, dynamic>())
                .toList();
            final hasRunJobs =
                discovered.isNotEmpty ||
                (summary['job_ids'] as List? ?? const []).isNotEmpty ||
                outcomes.isNotEmpty;
            final logs = (run['log_tail'] as List? ?? const [])
                .map((line) => '$line')
                .toList();
            return RefreshIndicator(
              onRefresh: () async {
                ref.invalidate(runDetailProvider(widget.runId));
                await ref.read(runDetailProvider(widget.runId).future);
              },
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
              children: [
                Text(
                  runTitle('${run['kind'] ?? ''}'),
                  style: Theme.of(context).textTheme.headlineMedium,
                ),
                const SizedBox(height: 16),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            StatusChip('${run['state'] ?? 'unknown'}'),
                            if (_runModeLabel(run) case final mode?)
                              StatusChip(mode),
                            if (runNeedsReview(run))
                              const StatusChip('needs_review'),
                          ],
                        ),
                        const SizedBox(height: 16),
                        if (active) ...[
                          const LinearProgressIndicator(),
                          const SizedBox(height: 16),
                        ],
                        Text(
                          _runDescription(run),
                          style: Theme.of(context).textTheme.bodyLarge,
                        ),
                        if (runOriginLabel(run).isNotEmpty)
                          Text(runOriginLabel(run)),
                        if (runOutcomeText(run).isNotEmpty)
                          Text(runOutcomeText(run)),
                        if (runNotice(run) case final notice
                            when notice.isNotEmpty) ...[
                          const SizedBox(height: 12),
                          InfoNotice(attention: true, message: notice),
                        ],
                        if (!active && _runModeLabel(run) == 'Preview')
                          const _PreviewOnlyNote(),
                        const SizedBox(height: 12),
                        if (formatRunTime(run['started']) case final started
                            when started.isNotEmpty)
                          Text(
                            'Started: $started',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        if (formatRunTime(run['finished']) case final finished
                            when finished.isNotEmpty)
                          Text(
                            'Finished: $finished',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        if (active) ...[
                          const SizedBox(height: 16),
                          OutlinedButton.icon(
                            onPressed: _busy ? null : _cancel,
                            icon: const Icon(Icons.stop_circle_outlined),
                            label: const Text('Stop task'),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 20),
                if (active || runNeedsReview(run)) const AttentionBanner(),
                if (outcomes.isNotEmpty) ...[
                  Text(
                    'Application outcomes',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 12),
                  for (final outcome in outcomes)
                    Builder(
                      builder: (context) {
                        final rawStatus =
                            '${outcome['status'] ?? outcome['state'] ?? 'unknown'}';
                        final code = '${outcome['reason_code'] ?? ''}';
                        final missing =
                            outcome['missing_questions'] as List? ?? const [];
                        final needsAnswer = outcome['needs_answer'] == true ||
                            missing.isNotEmpty ||
                            const {
                              'ats_unanswered',
                              'input_required',
                              'naukri_question',
                              'answer_pending',
                            }.contains(code);
                        final chipState = needsAnswer
                            ? 'requires_input'
                            : (rawStatus == 'unresolved'
                                ? 'needs_review'
                                : rawStatus);
                        final oJobId = outcome['job_id'];
                        final oTaskId = outcome['task_id'];
                        final reviewTarget = oJobId != null
                            ? '/review?job_id=$oJobId${oTaskId != null ? '&task_id=$oTaskId' : ''}'
                            : null;
                        return Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: Card(
                            child: Padding(
                              padding: const EdgeInsets.all(18),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${outcome['title'] ?? 'Application ${outcome['job_id'] ?? ''}'}',
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleMedium,
                                  ),
                                  if (outcome['company'] != null)
                                    Text('${outcome['company']}'),
                                  const SizedBox(height: 10),
                                  Wrap(
                                    spacing: 8,
                                    runSpacing: 8,
                                    children: [
                                      StatusChip(chipState),
                                      if (!needsAnswer &&
                                          outcome['state'] == 'error')
                                        const StatusChip('error'),
                                    ],
                                  ),
                                  if (outcome['reason'] != null ||
                                      outcome['message'] != null) ...[
                                    const SizedBox(height: 10),
                                    Text(
                                      '${outcome['reason'] ?? outcome['message']}',
                                    ),
                                  ],
                                  if (outcome['evidence'] != null &&
                                      '${outcome['evidence']}'.isNotEmpty) ...[
                                    const SizedBox(height: 8),
                                    Text(
                                      'Confirmation: ${outcome['evidence']}',
                                      style: Theme.of(context)
                                          .textTheme
                                          .bodySmall,
                                    ),
                                  ],
                                  if (reviewTarget != null &&
                                      (needsAnswer ||
                                          chipState == 'needs_review' ||
                                          chipState == 'login_required' ||
                                          chipState == 'form_unconfirmed')) ...[
                                    const SizedBox(height: 12),
                                    FilledButton.tonalIcon(
                                      onPressed: () =>
                                          context.push(reviewTarget),
                                      icon: Icon(
                                        needsAnswer
                                            ? Icons.question_answer_outlined
                                            : Icons.fact_check_outlined,
                                        size: 18,
                                      ),
                                      label: Text(
                                        needsAnswer
                                            ? 'Answer now'
                                            : 'Review application',
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                        );
                      },
                    ),
                  const SizedBox(height: 8),
                ],
                if (discovered.isNotEmpty) ...[
                  Text(
                    'Discovered jobs (${discovered.length})',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'These jobs were discovered and scored for review. Auto-apply only runs when explicitly enabled.',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: 12),
                  for (final job in discovered)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Card(
                        child: ListTile(
                          title: Text('${job['title'] ?? 'Untitled role'}'),
                          subtitle: Text(
                            [
                              if ('${job['company'] ?? ''}'.isNotEmpty)
                                '${job['company']}',
                              if ('${job['location'] ?? ''}'.isNotEmpty)
                                '${job['location']}',
                              if ('${job['source'] ?? ''}'.isNotEmpty)
                                '${job['source']}',
                            ].join(' · '),
                          ),
                          trailing: job['score'] is num
                              ? Chip(
                                  label: Text(
                                    '${(job['score'] as num).round()}',
                                  ),
                                  visualDensity: VisualDensity.compact,
                                )
                              : null,
                        ),
                      ),
                    ),
                  const SizedBox(height: 8),
                ],
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.tonalIcon(
                      onPressed: () => context.go(
                        hasRunJobs
                            ? '/jobs?run_id=${Uri.encodeComponent(widget.runId)}'
                            : '/jobs',
                      ),
                      icon: const Icon(Icons.work_outline_rounded),
                      label: Text(
                        hasRunJobs
                            ? 'View jobs from this run'
                            : 'View applications',
                      ),
                    ),
                    if (runNeedsReview(run))
                      OutlinedButton.icon(
                        onPressed: () => context.push('/review'),
                        icon: const Icon(Icons.fact_check_outlined),
                        label: const Text('Review pending actions'),
                      ),
                  ],
                ),
                const SizedBox(height: 24),
                Card(
                  child: ExpansionTile(
                    title: const Text('Technical details'),
                    subtitle: const Text('Task identifier and server log'),
                    childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    children: [
                      Align(
                        alignment: Alignment.centerLeft,
                        child: SelectableText(
                          widget.runId,
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ),
                      const SizedBox(height: 12),
                      if (logs.isEmpty)
                        const Padding(
                          padding: EdgeInsets.all(16),
                          child: Text('No log output yet.'),
                        )
                      else
                        SizedBox(height: 360, child: LogView(lines: logs)),
                    ],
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
}

/// Under a finished preview: says nothing was sent and, while the saved profile
/// keeps the scheduled autopilot in preview, links to the switch that changes it.
class _PreviewOnlyNote extends ConsumerWidget {
  const _PreviewOnlyNote();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(profileProvider).value?['profile'];
    final safety = profile is Map ? profile['safety'] : null;
    // The server treats a missing dry_run_default as true (selected_apply.dry_mode).
    final previewDefault =
        profile is Map && (safety is! Map || safety['dry_run_default'] != false);
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        children: [
          const Text('Preview only. Nothing was sent to employers.'),
          if (previewDefault)
            TextButton(
              onPressed: () => context.push('/settings/profile'),
              child: const Text('Turn on sending'),
            ),
        ],
      ),
    );
  }
}
