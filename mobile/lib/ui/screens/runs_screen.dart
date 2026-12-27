import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart'
    show editableQuestions, jobDisplay, jobSource, openJobPosting, showJobDetails;
import '../widgets/log_view.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'home_screen.dart' show homePlatforms;
import 'schedule_screen.dart';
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
  'search-global' || 'global-search' || 'multi-board-search' => 'Job discovery',
  'autopilot-selected' ||
  'selected-apply' ||
  'applications-selected' => 'Selected applications',
  'apply-linkedin' => 'LinkedIn applications',
  'apply-naukri' => 'Naukri applications',
  'apply-indeed' => 'Indeed applications',
  'login-indeed' || 'login_indeed' => 'Indeed sign-in',
  'login-linkedin' || 'login_linkedin' => 'LinkedIn sign-in',
  'login-naukri' || 'login_naukri' => 'Naukri sign-in',
  'task-send_hr_emails' ||
  'task_send_hr_emails' ||
  'send-hr-emails' ||
  'send_hr_emails' => 'Send HR Emails',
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
    'human_check',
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
    'contacts_found': ('contact', 'contacts'),
    'emails_sent': ('email sent', 'emails sent'),
    'applications_submitted': ('applied', 'applied'),
    'drafts': ('email draft', 'email drafts'),
    'previewed': ('tested', 'tested'),
    'applications_needing_review': ('needs review', 'need review'),
    'applications_retryable': ('retry later', 'retry later'),
    'applications_closed': ('closed', 'closed'),
    'applications_cancelled': ('stopped', 'stopped'),
    'email_failures': ('email failed', 'emails failed'),
  };
  return labels.entries
      .where(
        (entry) => summary[entry.key] is num && (summary[entry.key] as num) > 0,
      )
      .map((entry) {
        final count = summary[entry.key] as num;
        final label = count == 1 ? entry.value.$1 : entry.value.$2;
        return '$count $label';
      })
      .join(' - ');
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

bool _isLoginRun(Map<String, dynamic> run) {
  final kind = '${run['kind'] ?? ''}';
  return kind.startsWith('login-') || kind.startsWith('login_');
}

String? _runModeLabel(Map<String, dynamic> run) {
  if (_isLoginRun(run)) return null;
  if (_isContactLookup(run) ||
      const {
        'career',
        'multi-board-search',
        'search-global',
        'global-search',
      }.contains(run['kind'])) {
    return 'Lookup only';
  }
  return run['dry_run'] == true ? 'Preview' : null;
}

String _runDescription(Map<String, dynamic> run) {
  final phase = runPhase(run);
  if (phase == 'queued') {
    return 'Waiting to start. Progress will update automatically.';
  }
  if (phase == 'running') {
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
    if (_isLoginRun(run)) {
      return 'Sign-in saved on your server.';
    }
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

bool _runHasActiveOutcome(Map<String, dynamic> run) => runOutcomes(run).any(
  (outcome) => const {'running', 'in_progress'}.contains(
    '${jobDisplay(outcome)?['state'] ?? outcome['state'] ?? outcome['status'] ?? ''}'
        .toLowerCase(),
  ),
);

/// Phase of a run for every Runs surface: Waiting, Running, Done, Stopped or Failed (never Needs review).
String runPhase(Map<String, dynamic> run) {
  if (runIsRunning(run) || (runIsQueued(run) && _runHasActiveOutcome(run))) {
    return 'running';
  }
  if (runIsQueued(run)) return 'queued';
  if (runIsFailed(run)) return 'failed';
  if (const {'cancelled', 'canceled', 'aborted'}.contains(run['state'])) {
    return 'stopped';
  }
  return 'finished';
}

String runPhaseLabel(String phase) => switch (phase) {
  'queued' => 'Waiting',
  'running' => 'Running',
  'failed' => 'Failed',
  'stopped' => 'Stopped',
  _ => 'Done',
};

Map<String, dynamic> _runJobMap(Map<String, dynamic> raw) {
  final display = jobDisplay(raw);
  final id = raw['id'] ?? raw['job_id'];
  final taskId = raw['task_id'] ?? raw['application_task_id'];
  final state = '${raw['state'] ?? raw['application_state'] ?? ''}'.trim();
  final status = '${raw['status'] ?? ''}'.trim();
  final reason = '${raw['reason'] ?? raw['message'] ?? ''}'.trim();
  final evidence = '${raw['evidence'] ?? ''}'.trim();
  final dUrl = '${display?['url'] ?? ''}'.trim();
  final rawUrl = '${raw['url'] ?? ''}'.trim();
  final rawApplyUrl = '${raw['apply_url'] ?? ''}'.trim();
  final effectiveUrl = dUrl.isNotEmpty
      ? dUrl
      : (rawApplyUrl.isNotEmpty ? rawApplyUrl : rawUrl);
  return {
    ...raw,
    'id': ?id,
    'job_id': ?id,
    'task_id': ?taskId,
    'application_task_id': ?taskId,
    if (state.isNotEmpty) 'application_state': state,
    if (status.isNotEmpty && raw['application_outcome'] is! Map)
      'application_outcome': {
        'status': status,
        if (state.isNotEmpty) 'state': state,
        if (reason.isNotEmpty) 'reason': reason,
        if (evidence.isNotEmpty) 'evidence': evidence,
      },
    if (effectiveUrl.isNotEmpty && rawApplyUrl.isEmpty)
      'apply_url': effectiveUrl,
    if (rawUrl.isEmpty && effectiveUrl.isNotEmpty) 'url': effectiveUrl,
  };
}

/// Fraction of this run's applications that have an outcome, or null when
/// the server has not reported per-application progress.
double? runProgress(Map<String, dynamic> run) {
  final outcomes = runOutcomes(run);
  if (outcomes.isEmpty) return null;
  final done = outcomes
      .where((o) => !const {'queued', 'running'}.contains(o['state']))
      .length;
  return done / outcomes.length;
}

class RunsScreen extends ConsumerStatefulWidget {
  const RunsScreen({super.key, this.initialSchedule = false});

  /// Open on the Schedule segment (old /schedule links land here).
  final bool initialSchedule;
  @override
  ConsumerState<RunsScreen> createState() => _RunsScreenState();
}

enum _RunFilter { all, active, failed }

enum _RunsMode { timeline, schedule }

class _RunsScreenState extends ConsumerState<RunsScreen>
    with WidgetsBindingObserver {
  Timer? _timer;
  _RunFilter _filter = _RunFilter.all;
  late _RunsMode _mode = widget.initialSchedule
      ? _RunsMode.schedule
      : _RunsMode.timeline;
  bool _foreground = true;
  bool _visible = true;
  final _stopping = <String>{};
  static const _initialVisible = 10;
  static const _pageStep = 20;
  bool _queuedExpanded = false;
  int _visibleCount = _initialVisible;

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
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final resumed = state == AppLifecycleState.resumed;
    if (resumed && !_foreground && _visible) ref.invalidate(runsProvider);
    _foreground = resumed;
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _stop(String runId) async {
    if (_stopping.contains(runId)) return;
    setState(() => _stopping.add(runId));
    try {
      if (await _cancelTask(context, ref, runId) && mounted) {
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
      if (mounted) setState(() => _stopping.remove(runId));
    }
  }

  List<Widget> _header() => [
    const NrScreenHeader(
      title: 'Runs & Schedule',
      subtitle: 'Live execution timeline & parallel alarms',
    ),
    const SizedBox(height: 14),
    NrSegmented<_RunsMode>(
      key: const ValueKey('runs-mode-bar'),
      segments: const [
        NrSegment(
          _RunsMode.timeline,
          'Live Timeline',
          key: ValueKey('runs-mode:timeline'),
        ),
        NrSegment(
          _RunsMode.schedule,
          'Schedule',
          key: ValueKey('runs-mode:schedule'),
        ),
      ],
      selected: _mode,
      onChanged: (mode) => setState(() => _mode = mode),
    ),
    const SizedBox(height: 14),
  ];

  @override
  Widget build(BuildContext context) {
    final visible = TickerMode.valuesOf(context).enabled;
    // Coming back to the tab re-reads the list, so it matches the detail.
    if (visible && !_visible) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) ref.invalidate(runsProvider);
      });
    }
    _visible = visible;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 960,
          child: _mode == _RunsMode.schedule
              ? ScheduleScreen(embedded: true, leading: _header())
              : _timeline(context),
        ),
      ),
    );
  }

  Widget _timeline(BuildContext context) {
    final header = _header();
    if (ref.watch(clientProvider) == null) {
      return ListView(
        padding: nrScreenPadding,
        children: [
          ...header,
          const NotConnectedCard(
            message: 'Connect your server to view live tasks, run history, and weekly progress.',
          ),
        ],
      );
    }
    final runs = ref.watch(runsProvider);
    return RefreshIndicator(
      onRefresh: () async {
        ref.invalidate(queueProvider);
        await ref.refresh(runsProvider.future).then<void>((_) {});
      },
      child: runs.when(
        skipLoadingOnRefresh: true,
        loading: () => ListView(
          padding: nrScreenPadding,
          children: [
            ...header,
            const SizedBox(height: 48),
            const Center(child: CircularProgressIndicator()),
          ],
        ),
        error: (error, _) => ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: nrScreenPadding,
          children: [
            ...header,
            InfoNotice(
              attention: true,
              message: 'Progress could not be loaded: $error',
              action: TextButton(
                onPressed: () => ref.invalidate(runsProvider),
                child: const Text('Try again'),
              ),
            ),
          ],
        ),
        data: (all) {
          bool active(Map<String, dynamic> run) =>
              runIsRunning(run) || runIsQueued(run);
          final running = all
              .where((run) => runIsRunning(run) && !runIsQueued(run))
              .toList();
          final queued = all.where(runIsQueued).toList();
          final live = [...running, ...queued];
          final failed = all.where(runIsFailed).length;
          final list = switch (_filter) {
            _RunFilter.all => all.where((run) => !active(run)).toList(),
            _RunFilter.active => live,
            _RunFilter.failed => all.where(runIsFailed).toList(),
          };
          final shown = list.take(_visibleCount).toList();
          final remaining = list.length - shown.length;
          return ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: nrScreenPadding,
            children: [
              ...header,
              if (_filter != _RunFilter.active) ...[
                for (final run in running) ...[
                  _LiveRunCard(
                    run: run,
                    stopping: _stopping.contains('${run['run_id']}'),
                    onStop: () => _stop('${run['run_id']}'),
                  ),
                  const SizedBox(height: 12),
                ],
                if (queued.isNotEmpty) ...[
                  _QueuedRunsCard(
                    runs: queued,
                    expanded: _queuedExpanded,
                    onToggle: () =>
                        setState(() => _queuedExpanded = !_queuedExpanded),
                    stopping: _stopping,
                    onStop: _stop,
                  ),
                  const SizedBox(height: 12),
                ],
              ],
              SingleChildScrollView(
                key: const ValueKey('runs-filter-pills'),
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final item in [
                      (_RunFilter.all, 'All ${all.length}'),
                      (_RunFilter.active, 'Running ${live.length}'),
                      (_RunFilter.failed, 'Failed $failed'),
                    ]) ...[
                      if (item.$1 != _RunFilter.all) const SizedBox(width: 6),
                      _FilterPill(
                        key: ValueKey('runs-filter:${item.$1.name}'),
                        label: item.$2,
                        selected: _filter == item.$1,
                        onTap: () => setState(() {
                          _filter = item.$1;
                          _visibleCount = _initialVisible;
                        }),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 12),
              if (list.isEmpty)
                all.isEmpty
                    ? EmptyState(
                        icon: Icons.timelapse_rounded,
                        title: 'Your progress starts with a search',
                        message: 'Searches and application tasks appear here as they are queued, run and completed.',
                        action: FilledButton.icon(
                          onPressed: () => context.go('/search'),
                          icon: const Icon(Icons.search_rounded),
                          label: const Text('Discover jobs'),
                        ),
                      )
                    : NrCard(
                        padding: const EdgeInsets.all(24),
                        child: Text(
                          'No tasks in this view.',
                          textAlign: TextAlign.center,
                          style: nrText(
                            context,
                            size: 12,
                            color: AppTheme.textMutedOf(context),
                          ),
                        ),
                      ),
              for (final run in shown) ...[
                _RunCard(run),
                const SizedBox(height: 8),
              ],
              if (remaining > 0) ...[
                Center(
                  child: TextButton(
                    key: const ValueKey('runs-show-more'),
                    onPressed: () => setState(() => _visibleCount += _pageStep),
                    child: const Text('Show more'),
                  ),
                ),
                const SizedBox(height: 8),
              ],
              const SizedBox(height: 4),
              RunsWeekChart(runs: all),
            ],
          );
        },
      ),
    );
  }
}

class _FilterPill extends StatelessWidget {
  const _FilterPill({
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
    selected: selected,
    button: true,
    child: Material(
      color: selected
          ? AppTheme.primaryDeepOf(context)
          : AppTheme.surfaceOf(context),
      shape: StadiumBorder(
        side: BorderSide(
          color: selected ? Colors.transparent : AppTheme.borderOf(context),
        ),
      ),
      child: InkWell(
        customBorder: const StadiumBorder(),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: Text(
            label,
            style: nrText(
              context,
              size: 11,
              weight: FontWeight.w700,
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

/// "Currently running" card bound to the run's real state; Stop asks for
/// confirmation and calls cancel_run.
/// Converts structured worker `PROGRESS {...}` log lines into readable status
/// text so raw JSON never appears in the Runs UI.
String formatRunProgressLine(String raw) {
  final line = raw.trim();
  if (!line.startsWith('PROGRESS ')) return line;
  final jsonText = line.substring('PROGRESS '.length).trim();
  try {
    final decoded = jsonDecode(jsonText);
    if (decoded is! Map) return 'Updating application progress';
    final stage = '${decoded['stage'] ?? ''}'.trim();
    final state = '${decoded['state'] ?? ''}'.trim();
    final label = switch (stage) {
      'browser_start' => 'Starting browser',
      'session_check' => 'Checking signed-in session',
      'navigation' => 'Opening job posting',
      'form_scan' => 'Scanning application form',
      'apply_click' => 'Clicking Apply',
      'drawer' => 'Filling application steps',
      'confirmation' => 'Checking submission confirmation',
      _ =>
        state == 'running'
            ? 'Working on application'
            : 'Updating application progress',
    };
    final method = '${decoded['application_method'] ?? ''}'
        .trim()
        .toLowerCase();
    final platform = switch (method) {
      'linkedin' => 'LinkedIn',
      'naukri' => 'Naukri',
      'indeed' => 'Indeed',
      'glassdoor' => 'Glassdoor',
      'career' => 'Career page',
      _ => '',
    };
    final jobId = decoded['job_id'];
    final taskId = decoded['task_id'];
    final parts = <String>[
      label,
      if (platform.isNotEmpty) platform,
      if (jobId != null && '$jobId'.isNotEmpty)
        'job $jobId'
      else if (taskId != null && '$taskId'.isNotEmpty)
        'task $taskId',
    ];
    return parts.join(' · ');
  } catch (_) {
    return 'Updating application progress';
  }
}

bool _showLinkedAccountsForRun(String kind) {
  final k = kind.toLowerCase();
  return k.startsWith('autopilot') ||
      k.startsWith('apply-') ||
      const {
        'search-global',
        'global-search',
        'multi-board-search',
        'selected-apply',
        'applications-selected',
      }.contains(k);
}

class _LiveRunCard extends StatelessWidget {
  const _LiveRunCard({
    required this.run,
    required this.onStop,
    required this.stopping,
  });
  final Map<String, dynamic> run;
  final VoidCallback onStop;
  final bool stopping;

  @override
  Widget build(BuildContext context) {
    final queued = runIsQueued(run);
    final logs = (run['log_tail'] as List? ?? const [])
        .map((line) => '$line'.trim())
        .where((line) => line.isNotEmpty)
        .toList();
    final meta = logs.isNotEmpty
        ? formatRunProgressLine(logs.last)
        : _runDescription(run);
    final progress = runProgress(run);
    final primaryText = AppTheme.primaryTextOf(context);
    return NrCard(
      key: ValueKey('runs-live:${run['run_id']}'),
      color: AppTheme.primarySoftOf(context),
      leftAccent: AppTheme.primarySkyOf(context),
      padding: const EdgeInsets.all(14),
      onTap: () =>
          context.push('/runs/${Uri.encodeComponent('${run['run_id']}')}'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 8,
                height: 8,
                decoration: const BoxDecoration(
                  color: AppTheme.nextRoleSky,
                  shape: BoxShape.circle,
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  queued ? 'QUEUED' : 'CURRENTLY RUNNING',
                  style: nrText(
                    context,
                    size: 10.5,
                    weight: FontWeight.w800,
                    color: primaryText,
                    letterSpacing: 0.8,
                  ),
                ),
              ),
              Material(
                color: AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(8),
                child: InkWell(
                  key: ValueKey('runs-stop:${run['run_id']}'),
                  borderRadius: BorderRadius.circular(8),
                  onTap: stopping ? null : onStop,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 3,
                    ),
                    child: Text(
                      stopping ? 'Stopping…' : 'Stop',
                      style: nrText(
                        context,
                        size: 10.5,
                        weight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            runTitle('${run['kind'] ?? ''}'),
            style: nrText(context, size: 13.5, weight: FontWeight.w800),
          ),
          Text(
            meta,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: nrText(
              context,
              size: 11,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: Container(
              height: 6,
              color: Colors.white.withValues(
                alpha: AppTheme.isDark(context) ? 0.12 : 0.6,
              ),
              alignment: Alignment.centerLeft,
              child: FractionallySizedBox(
                // Without per-application progress the bar shows activity
                // (dimmed, full width) rather than an invented percentage.
                widthFactor: progress ?? 1,
                heightFactor: 1,
                child: Opacity(
                  opacity: progress == null ? 0.35 : 1,
                  child: const DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        colors: [AppTheme.nextRoleSky, AppTheme.nextRoleBlue],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
          if (progress != null) ...[
            const SizedBox(height: 4),
            Text(
              '${(progress * runOutcomes(run).length).round()} / ${runOutcomes(run).length} applications have an outcome',
              style: nrText(
                context,
                size: 10.5,
                color: AppTheme.textMutedOf(context),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _QueuedRunsCard extends StatelessWidget {
  const _QueuedRunsCard({
    required this.runs,
    required this.expanded,
    required this.onToggle,
    required this.stopping,
    required this.onStop,
  });

  final List<Map<String, dynamic>> runs;
  final bool expanded;
  final VoidCallback onToggle;
  final Set<String> stopping;
  final void Function(String runId) onStop;

  @override
  Widget build(BuildContext context) {
    final primaryText = AppTheme.primaryTextOf(context);
    return NrCard(
      key: const ValueKey('runs-queued-card'),
      color: AppTheme.primarySoftOf(context),
      leftAccent: AppTheme.primarySkyOf(context),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              LucideIcon('clock', size: 15, color: primaryText),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '${runs.length} waiting to start',
                  style: nrText(context, size: 13, weight: FontWeight.w800),
                ),
              ),
              TextButton(
                key: const ValueKey('runs-queued-toggle'),
                onPressed: onToggle,
                style: TextButton.styleFrom(
                  visualDensity: VisualDensity.compact,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 4,
                  ),
                  minimumSize: Size.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                child: Text(
                  expanded ? 'Hide' : 'Show',
                  style: nrText(
                    context,
                    size: 11.5,
                    weight: FontWeight.w700,
                    color: primaryText,
                  ),
                ),
              ),
            ],
          ),
          if (expanded) ...[
            const SizedBox(height: 6),
            const Divider(height: 1),
            for (var i = 0; i < runs.length; i++) ...[
              if (i > 0) const Divider(height: 1),
              _QueuedRunRow(
                run: runs[i],
                stopping: stopping.contains('${runs[i]['run_id']}'),
                onStop: () => onStop('${runs[i]['run_id']}'),
              ),
            ],
          ],
        ],
      ),
    );
  }
}

class _QueuedRunRow extends StatelessWidget {
  const _QueuedRunRow({
    required this.run,
    required this.stopping,
    required this.onStop,
  });

  final Map<String, dynamic> run;
  final bool stopping;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final runId = '${run['run_id']}';
    return InkWell(
      onTap: () => context.push('/runs/${Uri.encodeComponent(runId)}'),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          children: [
            Expanded(
              child: Text(
                runTitle('${run['kind'] ?? ''}'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: nrText(context, size: 12, weight: FontWeight.w600),
              ),
            ),
            const SizedBox(width: 8),
            Material(
              color: AppTheme.surfaceOf(context),
              borderRadius: BorderRadius.circular(8),
              child: InkWell(
                key: ValueKey('runs-stop:$runId'),
                borderRadius: BorderRadius.circular(8),
                onTap: stopping ? null : onStop,
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 3,
                  ),
                  child: Text(
                    stopping ? 'Stopping…' : 'Stop',
                    style: nrText(context, size: 10.5, weight: FontWeight.w700),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Standard compact receipt pills built strictly from real server
/// `outcome_summary` counts (never invented numbers). When the run card
/// already shows the outcome line, only counts that line lacks
/// (jobs discovered) become pills, so no number is shown twice.
List<Widget> runReceiptPills(BuildContext context, Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  if (summary is! Map) return const [];
  final hasOutcomeLine = runOutcomeText(run).isNotEmpty;
  final pills = <Widget>[];
  void addPill(String label, Object? raw, Color fg, Color bg) {
    if (raw is! num) return;
    if (hasOutcomeLine && label != 'Discovered') return;
    pills.add(
      NrBadge(
        '$label: ${raw.toInt()}',
        background: bg,
        foreground: fg,
        fontSize: 9.5,
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      ),
    );
  }

  addPill(
    'Discovered',
    summary['found'],
    AppTheme.primaryTextOf(context),
    AppTheme.primarySoftOf(context),
  );
  addPill(
    'Applied',
    summary['applications_submitted'],
    AppTheme.successOf(context),
    AppTheme.successSoftOf(context),
  );
  addPill(
    'Emails',
    summary['emails_sent'],
    AppTheme.successOf(context),
    AppTheme.successSoftOf(context),
  );
  addPill(
    'Retry later',
    summary['applications_retryable'],
    AppTheme.textSecondaryOf(context),
    AppTheme.softOf(context),
  );
  return pills;
}

class _RunCard extends StatelessWidget {
  const _RunCard(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) {
    final phase = runPhase(run);
    final red = const Color(0xFFDC2626);
    final (
      String icon,
      Color iconColor,
      String badge,
      Color fg,
      Color bg,
    ) = switch (phase) {
      'running' => (
        'loader',
        AppTheme.nextRoleSky,
        'Running',
        AppTheme.primaryTextOf(context),
        AppTheme.primarySoftOf(context),
      ),
      'queued' => (
        'clock',
        AppTheme.nextRoleSky,
        'Waiting',
        AppTheme.primaryTextOf(context),
        AppTheme.primarySoftOf(context),
      ),
      'failed' => (
        'octagon-alert',
        red,
        'Failed',
        red,
        AppTheme.errorSoftOf(context),
      ),
      'stopped' => (
        'circle-x',
        AppTheme.textMutedOf(context),
        'Stopped',
        AppTheme.textSecondaryOf(context),
        AppTheme.softOf(context),
      ),
      _ => (
        'circle-check',
        AppTheme.successOf(context),
        'Done',
        AppTheme.successOf(context),
        AppTheme.successSoftOf(context),
      ),
    };
    final muted = nrText(
      context,
      size: 11,
      color: AppTheme.textMutedOf(context),
    );
    final mode = _runModeLabel(run);
    final started = formatRunTime(run['started']);
    return NrCard(
      padding: const EdgeInsets.all(14),
      onTap: () =>
          context.push('/runs/${Uri.encodeComponent('${run['run_id']}')}'),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: LucideIcon(icon, size: 16, color: iconColor),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 2,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      runTitle('${run['kind'] ?? ''}'),
                      style: nrText(
                        context,
                        size: 12.5,
                        weight: FontWeight.w700,
                      ),
                    ),
                    NrBadge(
                      badge,
                      background: bg,
                      foreground: fg,
                      fontSize: 9.5,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 6,
                        vertical: 1,
                      ),
                    ),
                    if (mode != null)
                      NrBadge(
                        mode,
                        background: AppTheme.softOf(context),
                        foreground: AppTheme.textSecondaryOf(context),
                        fontSize: 9.5,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 6,
                          vertical: 1,
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 2),
                Text(_runDescription(run), style: muted),
                if (runReceiptPills(context, run) case final receipt
                    when receipt.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  Wrap(
                    key: ValueKey('run-receipt:${run['run_id']}'),
                    spacing: 6,
                    runSpacing: 4,
                    children: receipt,
                  ),
                ],
                if (runOutcomeText(run).isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(runOutcomeText(run), style: muted),
                  ),
                if (runOriginLabel(run).isNotEmpty)
                  Text(runOriginLabel(run), style: muted),
                if (runNotice(run) case final notice
                    when notice.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  InfoNotice(attention: true, message: notice),
                ],
                if (started.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      started,
                      style: nrText(
                        context,
                        size: 10,
                        color: AppTheme.textMutedOf(context),
                      ),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 6),
          Icon(
            Icons.chevron_right_rounded,
            size: 16,
            color: AppTheme.textMutedOf(context),
          ),
        ],
      ),
    );
  }
}

/// "Last 7 days" bars built only from the loaded run history: application
/// emails sent and confirmed applications per day (outcome_summary).
class RunsWeekChart extends StatelessWidget {
  const RunsWeekChart({super.key, required this.runs, this.now});
  final List<Map<String, dynamic>> runs;
  final DateTime? now;

  @override
  Widget build(BuildContext context) {
    final today = DateUtils.dateOnly(now ?? DateTime.now());
    final days = [
      for (var i = 6; i >= 0; i--)
        DateTime(today.year, today.month, today.day - i),
    ];
    final emails = List<double>.filled(7, 0);
    final applied = List<double>.filled(7, 0);
    var inWindow = 0;
    var failed = 0;
    for (final run in runs) {
      final started = DateTime.tryParse('${run['started'] ?? ''}');
      if (started == null) continue;
      final index = days.indexOf(DateUtils.dateOnly(started.toLocal()));
      if (index < 0) continue;
      inWindow++;
      if (runIsFailed(run)) failed++;
      final summary = run['outcome_summary'];
      if (summary is Map) {
        final sent = summary['emails_sent'];
        final submitted = summary['applications_submitted'];
        if (sent is num) emails[index] += sent.toDouble();
        if (submitted is num) applied[index] += submitted.toDouble();
      }
    }
    final red = const Color(0xFFDC2626);
    return NrCard(
      key: const ValueKey('runs-week-chart'),
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Last 7 days',
                  style: nrText(context, size: 13, weight: FontWeight.w700),
                ),
              ),
              NrBadge(
                '$failed failed',
                background: failed > 0
                    ? AppTheme.errorSoftOf(context)
                    : AppTheme.successSoftOf(context),
                foreground: failed > 0 ? red : AppTheme.successOf(context),
                fontSize: 10.5,
              ),
            ],
          ),
          const SizedBox(height: 8),
          if (inWindow == 0)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 24),
              child: Center(
                child: Text(
                  'No tasks ran in the last 7 days.',
                  textAlign: TextAlign.center,
                  style: nrText(
                    context,
                    size: 12,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ),
            )
          else ...[
            SizedBox(
              height: 112,
              child: CustomPaint(
                size: Size.infinite,
                painter: _WeekBarsPainter(
                  labels: [for (final d in days) '${d.day}'],
                  series: [
                    (emails, AppTheme.nextRoleSky),
                    (applied, const Color(0xFF10B981)),
                  ],
                  text: AppTheme.textMutedOf(context),
                  grid: AppTheme.isDark(context)
                      ? const Color(0x0FFFFFFF)
                      : const Color(0x0F0F172A),
                ),
              ),
            ),
            const SizedBox(height: 6),
            Wrap(
              alignment: WrapAlignment.center,
              spacing: 14,
              children: [
                _legend(context, AppTheme.nextRoleSky, 'Emails sent'),
                _legend(context, const Color(0xFF10B981), 'Applied'),
              ],
            ),
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                'From the $inWindow task${inWindow == 1 ? '' : 's'} in your recent history.',
                textAlign: TextAlign.center,
                style: nrText(
                  context,
                  size: 10,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _legend(BuildContext context, Color color, String label) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 9,
        height: 9,
        decoration: BoxDecoration(
          color: color,
          borderRadius: BorderRadius.circular(2),
        ),
      ),
      const SizedBox(width: 5),
      Text(
        label,
        style: nrText(context, size: 10, color: AppTheme.textMutedOf(context)),
      ),
    ],
  );
}

class _WeekBarsPainter extends CustomPainter {
  _WeekBarsPainter({
    required this.labels,
    required this.series,
    required this.text,
    required this.grid,
  });
  final List<String> labels;
  final List<(List<double>, Color)> series;
  final Color text;
  final Color grid;

  @override
  void paint(Canvas canvas, Size size) {
    const labelHeight = 16.0;
    const axisWidth = 22.0;
    final chart = Rect.fromLTRB(
      axisWidth,
      4,
      size.width,
      size.height - labelHeight,
    );
    var max = 0.0;
    for (final (values, _) in series) {
      for (final v in values) {
        if (v > max) max = v;
      }
    }
    final top = max <= 0 ? 1.0 : max;
    final gridPaint = Paint()
      ..color = grid
      ..strokeWidth = 1;
    for (var i = 0; i <= 2; i++) {
      final y = chart.bottom - chart.height * i / 2;
      canvas.drawLine(Offset(chart.left, y), Offset(chart.right, y), gridPaint);
      _label(
        canvas,
        (top * i / 2).toStringAsFixed(top < 4 && i == 1 ? 1 : 0),
        Offset(0, y - 6),
        axisWidth - 4,
        TextAlign.right,
      );
    }
    final group = chart.width / labels.length;
    final barWidth = (group * 0.6) / series.length;
    for (var d = 0; d < labels.length; d++) {
      final left = chart.left + group * d + group * 0.2;
      for (var s = 0; s < series.length; s++) {
        final (values, color) = series[s];
        final h = chart.height * (values[d] / top);
        if (h <= 0) continue;
        canvas.drawRRect(
          RRect.fromRectAndCorners(
            Rect.fromLTWH(
              left + barWidth * s,
              chart.bottom - h,
              barWidth - 2,
              h,
            ),
            topLeft: const Radius.circular(6),
            topRight: const Radius.circular(6),
          ),
          Paint()..color = color,
        );
      }
      _label(
        canvas,
        labels[d],
        Offset(chart.left + group * d, chart.bottom + 3),
        group,
        TextAlign.center,
      );
    }
  }

  void _label(
    Canvas canvas,
    String value,
    Offset at,
    double width,
    TextAlign align,
  ) {
    final painter = TextPainter(
      text: TextSpan(
        text: value,
        style: TextStyle(
          fontFamily: AppTheme.fontFamily,
          fontSize: 10,
          color: text,
        ),
      ),
      textAlign: align,
      textDirection: TextDirection.ltr,
    )..layout(minWidth: width, maxWidth: width);
    painter.paint(canvas, at);
  }

  @override
  bool shouldRepaint(_WeekBarsPainter old) => true;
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
              run != null && (runIsRunning(run) || runIsQueued(run) ||
                  _hasActivePostApplications(run)))) {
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
      // Bug 5: the list is a cached snapshot. When this detail (the live
      // source) disagrees with it, refresh the list so both agree.
      if (after != null) {
        final listed = ref
            .read(runsProvider)
            .value
            ?.where((run) => '${run['run_id']}' == widget.runId)
            .firstOrNull;
        if (listed != null && runPhase(listed) != runPhase(after)) {
          ref.invalidate(runsProvider);
        }
      }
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
            final phase = runPhase(run);
            final active = phase == 'running' || phase == 'queued';
            final outcomes = runOutcomes(run);
            final summary = run['outcome_summary'] is Map
                ? (run['outcome_summary'] as Map).cast<String, dynamic>()
                : const <String, dynamic>{};
            final details = summary['details'] is Map
                ? (summary['details'] as Map).cast<String, dynamic>()
                : const <String, dynamic>{};
            final summaryDiscovered = _detailMaps(summary['discovered_jobs']);
            final discovered = summaryDiscovered.isNotEmpty
                ? summaryDiscovered
                : _detailMaps(details['discovered_jobs']);
            final applicationItems = _detailMaps(details['applications_items']);
            final heldItems = _detailMaps(details['held_jobs']);
            final heldCount = details['held_count'] is int
                ? details['held_count'] as int
                : heldItems.length;
            final sentEmails = _detailMaps(details['sent_emails']);
            final postFindings = _detailMaps(details['post_findings']);
            final emailsSent = summary['emails_sent'] is num
                ? (summary['emails_sent'] as num).toInt()
                : 0;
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
                              StatusChip(runPhaseLabel(runPhase(run))),
                              if (_runModeLabel(run) case final mode?)
                                StatusChip(mode),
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
                  if (_showLinkedAccountsForRun('${run['kind'] ?? ''}'))
                    _RunLinkedAccountsCard(),
                  if (active || runNeedsReview(run)) const AttentionBanner(),
                  if (_detailStrings(details['phase_notes']).isNotEmpty) ...[
                    _RunBreakdownCard(
                      notes: _detailStrings(details['phase_notes']),
                      lookup: details['email_lookup'] is Map
                          ? (details['email_lookup'] as Map)
                                .cast<String, dynamic>()
                          : null,
                    ),
                    const SizedBox(height: 16),
                  ],
                  if (postFindings.isNotEmpty) ...[
                    _PostFindingsCard(findings: postFindings),
                    const SizedBox(height: 16),
                  ],
                  if (sentEmails.isNotEmpty) ...[
                    _SentEmailsCard(emails: sentEmails),
                    const SizedBox(height: 16),
                  ] else if (run['dry_run'] != true && emailsSent > 0) ...[
                    Padding(
                      padding: const EdgeInsets.only(bottom: 16),
                      child: Text(
                        'Recipient details are not available for this run.',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ),
                  ],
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
                          final needsAnswer =
                              outcome['needs_answer'] == true ||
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
                                        // B46: the backend's state, the same words as Jobs.
                                        StatusChip(
                                          () {
                                            final rawState =
                                                '${jobDisplay(outcome)?['state'] ?? chipState}';
                                            if (rawState == 'requires_input' &&
                                                jobDisplay(outcome) != null &&
                                                editableQuestions(outcome)
                                                    .isEmpty &&
                                                missing.isEmpty) {
                                              return 'company_site';
                                            }
                                            return rawState;
                                          }(),
                                        ),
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
                                        '${outcome['evidence']}'
                                            .isNotEmpty) ...[
                                      const SizedBox(height: 8),
                                      Text(
                                        'Confirmation: ${outcome['evidence']}',
                                        style: Theme.of(context)
                                            .textTheme
                                            .bodySmall,
                                      ),
                                    ],
                                    const SizedBox(height: 12),
                                    FilledButton.tonalIcon(
                                      onPressed: () => showJobDetails(
                                        context,
                                        _runJobMap(outcome),
                                      ),
                                      icon: const Icon(
                                        Icons.open_in_new_rounded,
                                        size: 18,
                                      ),
                                      label: const Text('Open job'),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          );
                        },
                      ),
                    const SizedBox(height: 8),
                  ] else if (applicationItems.isNotEmpty) ...[
                    Text(
                      'Applications (${applicationItems.length})',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const SizedBox(height: 12),
                    for (final item in applicationItems)
                      _RunApplicationItem(item: item),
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
                            onTap: () => showJobDetails(
                              context,
                              _runJobMap(job),
                            ),
                            title: Text('${job['title'] ?? 'Untitled role'}'),
                            subtitle: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  [
                                    if ('${job['company'] ?? ''}'.isNotEmpty)
                                      '${job['company']}',
                                    if ('${job['location'] ?? ''}'.isNotEmpty)
                                      '${job['location']}',
                                    if (jobSource(job).isNotEmpty)
                                      jobSource(job),
                                  ].join(' · '),
                                ),
                                if (job['status'] == 'skip') ...[
                                  const SizedBox(height: 6),
                                  Wrap(
                                    spacing: 8,
                                    runSpacing: 4,
                                    crossAxisAlignment:
                                        WrapCrossAlignment.center,
                                    children: [
                                      const StatusChip('skip'),
                                      if ('${job['reason'] ?? ''}'.isNotEmpty)
                                        Text(
                                          '${job['reason']}',
                                          style: Theme.of(context)
                                              .textTheme
                                              .bodySmall,
                                        ),
                                    ],
                                  ),
                                ],
                              ],
                            ),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                if (job['score'] is num)
                                  Chip(
                                    label: Text(
                                      '${(job['score'] as num).round()}',
                                    ),
                                    visualDensity: VisualDensity.compact,
                                  ),
                                const Icon(Icons.chevron_right_rounded),
                              ],
                            ),
                          ),
                        ),
                      ),
                    const SizedBox(height: 8),
                  ],
                  if (heldCount > 0 || heldItems.isNotEmpty) ...[
                    _HeldJobsTile(count: heldCount, jobs: heldItems),
                    const SizedBox(height: 16),
                  ],
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      if (!_isLoginRun(run))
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

bool _hasActivePostApplications(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  final details = summary is Map ? summary['details'] : null;
  if (details is! Map) return false;
  return _detailMaps(details['post_findings']).any((finding) =>
      (finding['application_run_id'] ?? '').toString().isNotEmpty &&
      const {'queued', 'running'}.contains(finding['apply_status']));
}

List<Map<String, dynamic>> _detailMaps(Object? value) => value is List
    ? value.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList()
    : const [];

List<String> _detailStrings(Object? value) => value is List
    ? value.whereType<String>().where((s) => s.trim().isNotEmpty).toList()
    : const [];

/// Why a run found, sent or applied to what it did, including why counts were 0.
class _RunBreakdownCard extends StatelessWidget {
  const _RunBreakdownCard({required this.notes, this.lookup});

  final List<String> notes;
  final Map<String, dynamic>? lookup;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final showLookup =
        lookup != null && !notes.any((n) => n.startsWith('Email:'));
    final lookupText = [
      for (final e in const {
        'lookups': 'lookups',
        'no_contact': 'no verified contact',
        'deferred': 'deferred',
      }.entries)
        if (lookup?[e.key] is int && (lookup![e.key] as int) > 0)
          '${lookup![e.key]} ${e.value}',
    ].join(' · ');
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Run breakdown', style: theme.textTheme.titleMedium),
            const SizedBox(height: 10),
            for (final note in notes)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('•  '),
                    Expanded(child: Text(note)),
                  ],
                ),
              ),
            if (showLookup && lookupText.isNotEmpty)
              Text('Email: $lookupText', style: theme.textTheme.bodySmall),
          ],
        ),
      ),
    );
  }
}

/// Matched hiring posts from a `posts` run: who posted, how to apply and
/// what happened to that application.
class _PostFindingsCard extends StatelessWidget {
  const _PostFindingsCard({required this.findings});

  final List<Map<String, dynamic>> findings;

  static String _channel(String raw) => switch (raw) {
    'email' => 'Apply by email',
    'link' => 'Career link',
    'both' => 'Email + Link',
    _ => '',
  };

  static String _status(String raw) => switch (raw) {
    'applied' => 'Applied',
    'already_applied' => 'Applied earlier',
    'running' => 'Applying…',
    'emailed' => 'Emailed HR',
    'form_unconfirmed' => 'Check if sent',
    'closed' => 'Job closed',
    'cancelled' => 'Cancelled',
    'failed' => 'Failed',
    'dry_run' => 'Dry-run preview',
    'queued' || 'email_queued' => 'Queued',
    'needs_review' => 'Needs review',
    'no_link' => 'No link',
    _ => '',
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      key: const ValueKey('post-findings-card'),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Matched posts (${findings.length})',
              style: theme.textTheme.titleMedium,
            ),
            const SizedBox(height: 10),
            for (final f in findings) _finding(context, f),
          ],
        ),
      ),
    );
  }

  Widget _finding(BuildContext context, Map<String, dynamic> f) {
    final theme = Theme.of(context);
    String s(String k) => '${f[k] ?? ''}'.trim();
    final role = s('role');
    final who = s('company').isNotEmpty ? s('company') : s('author');
    final where = s('location');
    final channel = _channel(s('apply_channel'));
    final status = _status(s('apply_status'));
    final childRun = s('application_run_id');
    final reason = s('apply_reason');
    final emails = [
      for (final e in (f['emails'] as List? ?? const []))
        if ('$e'.trim().isNotEmpty) '$e'.trim(),
    ];
    final links = [
      for (final l in (f['links'] as List? ?? const []))
        if ('$l'.startsWith('https://')) '$l',
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            role.isEmpty ? 'Hiring post' : role,
            style: theme.textTheme.titleSmall,
          ),
          if (who.isNotEmpty || where.isNotEmpty)
            Text(
              [who, where].where((p) => p.isNotEmpty).join(' · '),
              style: theme.textTheme.bodySmall,
            ),
          if (channel.isNotEmpty || status.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                if (channel.isNotEmpty)
                  NrBadge(
                    channel,
                    background: AppTheme.primarySoftOf(context),
                    foreground: AppTheme.primaryTextOf(context),
                    fontSize: 11,
                  ),
                if (status.isNotEmpty)
                  NrBadge(
                    status,
                    background: AppTheme.warnSoftOf(context),
                    foreground: AppTheme.warnOf(context),
                    fontSize: 11,
                  ),
              ],
            ),
          ],
          if (reason.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(reason, style: theme.textTheme.bodyMedium),
            ),
          if (s('email_status') == 'not_sent')
            const Text('Email delivery was not confirmed.'),
          if (s('email_status') == 'sent' && s('apply_status') != 'emailed')
            const Text('HR email sent'),
          if (childRun.isNotEmpty)
            TextButton.icon(
              icon: const Icon(Icons.open_in_new, size: 18),
              onPressed: () => context.push('/runs/${Uri.encodeComponent(childRun)}'),
              label: const Text('View application progress'),
            ),
          for (final e in emails)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: SelectableText(e, style: theme.textTheme.bodySmall),
            ),
          for (final l in links)
            InkWell(
              onTap: () => openJobPosting(context, l),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Text(
                  l,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: AppTheme.primaryOf(context),
                    decoration: TextDecoration.underline,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _SentEmailsCard extends StatelessWidget {
  const _SentEmailsCard({required this.emails});

  final List<Map<String, dynamic>> emails;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Emails sent (${emails.length})',
              style: theme.textTheme.titleMedium,
            ),
            const SizedBox(height: 10),
            for (final e in emails)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SelectableText(
                      '${e['to_email'] ?? ''}',
                      style: theme.textTheme.titleSmall,
                    ),
                    Text(
                      [
                        if ('${e['title'] ?? ''}'.isNotEmpty) '${e['title']}',
                        if ('${e['company'] ?? ''}'.isNotEmpty)
                          '${e['company']}',
                      ].join(' · '),
                    ),
                    if ('${e['subject'] ?? ''}'.isNotEmpty)
                      Text('${e['subject']}', style: theme.textTheme.bodySmall),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _RunApplicationItem extends StatelessWidget {
  const _RunApplicationItem({required this.item});

  final Map<String, dynamic> item;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final raw = '${item['status'] ?? ''}'.isNotEmpty
        ? '${item['status']}'
        : '${item['state'] ?? ''}';
    final chip = raw == 'unresolved' ? 'needs_review' : raw;
    final jobId = item['job_id'];
    final reason = '${item['reason'] ?? ''}';
    final evidence = '${item['evidence'] ?? ''}';
    final platform = '${item['platform'] ?? ''}';
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${item['title'] ?? ''}'.isEmpty
                    ? 'Application ${jobId ?? ''}'
                    : '${item['title']}',
                style: theme.textTheme.titleMedium,
              ),
              if ('${item['company'] ?? ''}'.isNotEmpty || platform.isNotEmpty)
                Text(
                  [
                    if ('${item['company'] ?? ''}'.isNotEmpty)
                      '${item['company']}',
                    if (platform.isNotEmpty) platform,
                  ].join(' · '),
                ),
              if (chip.isNotEmpty) ...[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    StatusChip(
                      () {
                        final rawState = '${jobDisplay(item)?['state'] ?? chip}';
                        if (rawState == 'requires_input' &&
                            jobDisplay(item) != null &&
                            editableQuestions(item).isEmpty) {
                          return 'company_site';
                        }
                        return rawState;
                      }(),
                    ),
                  ],
                ),
              ],
              if (reason.isNotEmpty) ...[
                const SizedBox(height: 10),
                Text(reason),
              ],
              if (evidence.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(
                  'Confirmation: $evidence',
                  style: theme.textTheme.bodySmall,
                ),
              ],
              const SizedBox(height: 12),
              FilledButton.tonalIcon(
                onPressed: () => showJobDetails(context, _runJobMap(item)),
                icon: const Icon(Icons.open_in_new_rounded, size: 18),
                label: const Text('Open job'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _HeldJobsTile extends StatelessWidget {
  const _HeldJobsTile({required this.count, required this.jobs});

  final int count;
  final List<Map<String, dynamic>> jobs;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: ExpansionTile(
        title: Text('Held jobs ($count)'),
        subtitle: const Text('Paused until the reason is fixed'),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final j in jobs)
            InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () => showJobDetails(context, _runJobMap(j)),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${j['title'] ?? ''}'.isEmpty
                                ? 'Job ${j['job_id'] ?? ''}'
                                : '${j['title']}',
                            style: theme.textTheme.titleSmall,
                          ),
                          Text(
                            [
                              if ('${j['company'] ?? ''}'.isNotEmpty)
                                '${j['company']}',
                              if ('${j['platform'] ?? ''}'.isNotEmpty)
                                '${j['platform']}',
                            ].join(' · '),
                          ),
                          if ('${j['reason'] ?? ''}'.isNotEmpty)
                            Text(
                              '${j['reason']}',
                              style: theme.textTheme.bodySmall,
                            ),
                        ],
                      ),
                    ),
                    const Icon(Icons.chevron_right_rounded),
                  ],
                ),
              ),
            ),
          if (jobs.isEmpty && count > 0)
            Text(
              'Details omitted due to size limit.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            )
          else if (count > jobs.length)
            Text(
              'Showing ${jobs.length} of $count',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
        ],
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
        profile is Map &&
        (safety is! Map || safety['dry_run_default'] != false);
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

/// Shows per-platform saved sign-in status (LinkedIn / Naukri / Indeed) on
/// Autopilot, apply and global-search run details (Bug 12).
class _RunLinkedAccountsCard extends ConsumerWidget {
  const _RunLinkedAccountsCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider).value;
    if (status == null) return const SizedBox.shrink();
    final sessions = status['login_sessions_saved'] as Map? ?? const {};
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: NrCard(
        key: const ValueKey('run-linked-accounts'),
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Linked accounts',
              style: nrText(context, size: 13.5, weight: FontWeight.w800),
            ),
            const SizedBox(height: 8),
            for (final platform in homePlatforms)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: InkWell(
                  borderRadius: BorderRadius.circular(10),
                  onTap: sessions[platform.$1] == true
                      ? null
                      : () => context.push(
                          '/tools/login_platform',
                          extra: {'platform': platform.$1},
                        ),
                  child: Row(
                    children: [
                      Icon(
                        sessions[platform.$1] == true
                            ? Icons.check_circle_rounded
                            : Icons.link_off_rounded,
                        size: 16,
                        color: sessions[platform.$1] == true
                            ? AppTheme.successOf(context)
                            : AppTheme.warnOf(context),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Wrap(
                          spacing: 6,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              platform.$2,
                              style: nrText(
                                context,
                                size: 12.5,
                                weight: FontWeight.w700,
                              ),
                            ),
                            if (platform.$1 == 'naukri')
                              NrBadge(
                                'Phone apply',
                                background: AppTheme.primarySoftOf(context),
                                foreground: AppTheme.primaryTextOf(context),
                                fontSize: 10,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 6,
                                  vertical: 2,
                                ),
                              ),
                          ],
                        ),
                      ),
                      Text(
                        sessions[platform.$1] == true ? 'Linked' : 'Not linked',
                        style: nrText(
                          context,
                          size: 11.5,
                          weight: FontWeight.w700,
                          color: sessions[platform.$1] == true
                              ? AppTheme.successOf(context)
                              : AppTheme.warnOf(context),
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
