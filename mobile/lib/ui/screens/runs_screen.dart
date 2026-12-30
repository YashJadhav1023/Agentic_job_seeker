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
    show
        editableQuestions,
        jobDisplay,
        jobSource,
        openJobPosting,
        showJobDetails;
import '../widgets/log_view.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'home_screen.dart' show homePlatforms;
import 'schedule_screen.dart';
import 'tool_run_screen.dart' show LinkState, requireClientFrom;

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
  'send_hr_emails' => 'Send HR emails',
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

/// "Today, 3:23 PM". Text that is not a date is shown as it came.
String formatRunTime(Object? raw) =>
    nrWhen(raw, fallback: '${raw ?? ''}'.trim());

String runOriginLabel(Map<String, dynamic> run) => switch (run['origin']) {
  'manual' => 'Started by you',
  'interval' => 'Automatic run',
  'alarm' => 'Started by an alarm',
  _ => '',
};

/// The non-zero counts the server reported for a run, in reading order. The
/// key says which count it is; nothing here is worked out by the app.
List<(String key, int count, String label)> runCounts(
  Map<String, dynamic> run,
) {
  final summary = run['outcome_summary'];
  if (summary is! Map) return const [];
  final posts = '${run['kind'] ?? ''}'.contains('post');
  final labels = <String, (String, String)>{
    'found': posts
        ? ('post found', 'posts found')
        : ('job found', 'jobs found'),
    'contacts_found': ('contact', 'contacts'),
    'applications_submitted': ('applied', 'applied'),
    'emails_sent': ('email sent', 'emails sent'),
    'applications_needing_review': ('needs review', 'need review'),
    'drafts': ('email draft', 'email drafts'),
    'previewed': ('tested', 'tested'),
    'applications_retryable': ('to retry later', 'to retry later'),
    'applications_closed': ('closed', 'closed'),
    'applications_cancelled': ('stopped', 'stopped'),
    'email_failures': ('email failed', 'emails failed'),
  };
  return [
    for (final MapEntry(:key, value: (one, many)) in labels.entries)
      if (summary[key] case final num n when n > 0)
        (key, n.toInt(), n == 1 ? one : many),
  ];
}

/// One line for the counts, such as "6 applied, 2 need review".
String runOutcomeText(Map<String, dynamic> run) =>
    [for (final (_, n, label) in runCounts(run)) '$n $label'].join(', ');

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
    return 'Search only';
  }
  return run['dry_run'] == true ? 'Practice' : null;
}

/// What is going on in one or two plain sentences. [detail] is the wording for
/// the task's own page, where "open it" would make no sense.
String _runDescription(Map<String, dynamic> run, {bool detail = false}) {
  final phase = runPhase(run);
  if (phase == 'queued') {
    return 'Waiting to start. This updates by itself.';
  }
  if (phase == 'running') {
    return detail
        ? 'Working on it. This page updates by itself.'
        : 'Working on it. Open to follow along.';
  }
  if (runNeedsReview(run)) {
    return 'Some applications need your review before continuing.';
  }
  if (runIsFailed(run)) {
    return detail
        ? 'This task could not finish. Technical details below show what happened.'
        : 'This task could not finish. Open it to see what happened.';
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
    if (_runModeLabel(run) == 'Search only') {
      return 'Job search finished. No emails or applications were sent.';
    }
    return run['dry_run'] == true
        ? 'Practice finished. No emails or applications were sent.'
        : !detail
        ? 'Finished. Open it to see what was confirmed.'
        : runCounts(run).isEmpty
        ? 'Finished. The server reported no new results.'
        : 'Finished. These are the confirmed results.';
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
    const NrScreenHeader(title: 'Activity'),
    const SizedBox(height: 16),
    NrSegmented<_RunsMode>(
      key: const ValueKey('runs-mode-bar'),
      segments: const [
        NrSegment(
          _RunsMode.timeline,
          'Timeline',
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
    const SizedBox(height: 16),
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
    final padding = nrPagePadding(context);
    if (ref.watch(clientProvider) == null) {
      return ListView(
        padding: padding,
        children: [
          ...header,
          const NotConnectedCard(
            message: 'Connect your server to watch tasks as they run and see what each one did.',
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
          padding: padding,
          children: [
            ...header,
            const NrSkeletonList(rows: 7, padding: EdgeInsets.zero),
          ],
        ),
        error: (error, _) => ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: padding,
          children: [
            ...header,
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(runsProvider),
            ),
          ],
        ),
        data: (all) => ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: padding,
          children: [...header, ..._timelineRows(context, all)],
        ),
      ),
    );
  }

  List<Widget> _timelineRows(
    BuildContext context,
    List<Map<String, dynamic>> all,
  ) {
    if (all.isEmpty) {
      return [
        NrEmpty(
          kind: NrIllustrationKind.quiet,
          title: 'Nothing has run yet',
          message: 'Searches, applications and emails show up here while they run and after they finish.',
          actionLabel: 'Find jobs',
          onAction: () => context.go('/search'),
        ),
      ];
    }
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
    String day(Map<String, dynamic> run) =>
        nrDay(run['started'], fallback: 'Earlier');
    return [
      if (_filter != _RunFilter.active) ...[
        for (var i = 0; i < running.length; i++) ...[
          _LiveRunCard(
            run: running[i],
            lead: i == 0,
            stopping: _stopping.contains('${running[i]['run_id']}'),
            onStop: () => _stop('${running[i]['run_id']}'),
          ),
          const SizedBox(height: 12),
        ],
        if (queued.isNotEmpty) ...[
          _QueuedRunsCard(
            runs: queued,
            expanded: _queuedExpanded,
            onToggle: () => setState(() => _queuedExpanded = !_queuedExpanded),
            stopping: _stopping,
            onStop: _stop,
          ),
          const SizedBox(height: 12),
        ],
      ],
      NrChipBar<_RunFilter>(
        key: const ValueKey('runs-filter-pills'),
        padding: EdgeInsets.zero,
        items: [
          for (final (value, label, count) in [
            (_RunFilter.all, 'All', all.length),
            (_RunFilter.active, 'In progress', live.length),
            (_RunFilter.failed, 'Failed', failed),
          ])
            NrChipItem(
              value,
              label,
              count: count,
              key: ValueKey('runs-filter:${value.name}'),
            ),
        ],
        selected: _filter,
        onSelected: (value) => setState(() {
          _filter = value;
          _visibleCount = _initialVisible;
        }),
      ),
      if (list.isEmpty)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 40),
          child: Text(
            switch (_filter) {
              _RunFilter.active => 'Nothing is running right now.',
              _RunFilter.failed => 'No task has failed.',
              _RunFilter.all => 'Finished tasks show up here.',
            },
            textAlign: TextAlign.center,
            style: nrText(
              context,
              size: 15,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        ),
      for (var i = 0; i < shown.length; i++) ...[
        if (i == 0 || day(shown[i]) != day(shown[i - 1]))
          Padding(
            padding: EdgeInsets.only(top: i == 0 ? 16 : 20, bottom: 4),
            child: NrSectionTitle(day(shown[i])),
          ),
        _RunRow(
          shown[i],
          follows: i > 0 && day(shown[i]) == day(shown[i - 1]),
          joined: i + 1 < shown.length && day(shown[i]) == day(shown[i + 1]),
        ),
      ],
      if (remaining > 0)
        Center(
          child: NrButton(
            key: const ValueKey('runs-show-more'),
            label: 'Show more',
            kind: NrButtonKind.plain,
            expand: false,
            onPressed: () => setState(() => _visibleCount += _pageStep),
          ),
        ),
      RunsWeekChart(runs: all),
    ];
  }
}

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

VoidCallback _openRun(BuildContext context, Map<String, dynamic> run) =>
    () => context.push('/runs/${Uri.encodeComponent('${run['run_id']}')}');

/// White-on-cobalt or tinted progress line. Only drawn when the server
/// reported per-application results, so it never stands for a guess.
class _RunProgressLine extends StatelessWidget {
  const _RunProgressLine(this.run, {required this.onColor});
  final Map<String, dynamic> run;
  final bool onColor;

  @override
  Widget build(BuildContext context) {
    final progress = runProgress(run);
    if (progress == null) return const SizedBox.shrink();
    final total = runOutcomes(run).length;
    return Padding(
      padding: const EdgeInsets.only(top: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: ColoredBox(
              color: onColor ? AppTheme.primaryPressed : AppTheme.bgOf(context),
              child: SizedBox(
                height: 8,
                child: AnimatedFractionallySizedBox(
                  duration: nrMotion(context, 250),
                  curve: Curves.easeOutCubic,
                  alignment: Alignment.centerLeft,
                  widthFactor: progress,
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: onColor
                          ? Colors.white
                          : AppTheme.primaryOf(context),
                      borderRadius: BorderRadius.circular(999),
                    ),
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            '${(progress * total).round()} of $total applications have a result',
            style: nrText(
              context,
              size: 13,
              color: onColor ? Colors.white : AppTheme.textSecondaryOf(context),
            ),
          ),
        ],
      ),
    );
  }
}

/// A task that is running now, with the last thing it reported. The first one
/// is the cobalt field at the top of the timeline; more are quieter.
class _LiveRunCard extends StatelessWidget {
  const _LiveRunCard({
    required this.run,
    required this.lead,
    required this.stopping,
    required this.onStop,
  });

  final Map<String, dynamic> run;
  final bool lead;
  final bool stopping;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final logs = (run['log_tail'] as List? ?? const [])
        .map((line) => '$line'.trim())
        .where((line) => line.isNotEmpty)
        .toList();
    final meta = logs.isNotEmpty
        ? formatRunProgressLine(logs.last)
        : _runDescription(run);
    final since = nrTime(run['started']);
    final ink = lead ? Colors.white : AppTheme.textOf(context);
    final quiet = lead ? Colors.white : AppTheme.textSecondaryOf(context);
    final radius = BorderRadius.circular(
      lead ? AppTheme.radiusField : AppTheme.radiusObject,
    );
    return Material(
      key: ValueKey('runs-live:${run['run_id']}'),
      color: lead ? AppTheme.primary : AppTheme.primarySoftOf(context),
      borderRadius: radius,
      child: InkWell(
        borderRadius: radius,
        onTap: _openRun(context, run),
        child: Padding(
          padding: EdgeInsets.fromLTRB(20, lead ? 14 : 10, 14, lead ? 20 : 14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: lead ? Colors.white : AppTheme.primaryOf(context),
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      since.isEmpty ? 'Running now' : 'Running since $since',
                      style: nrText(
                        context,
                        size: 13,
                        weight: FontWeight.w600,
                        color: quiet,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  NrButton(
                    key: ValueKey('runs-stop:${run['run_id']}'),
                    label: stopping ? 'Stopping…' : 'Stop',
                    kind: lead ? NrButtonKind.onColorTonal : NrButtonKind.plain,
                    height: 48,
                    expand: false,
                    onPressed: stopping ? null : onStop,
                  ),
                ],
              ),
              SizedBox(height: lead ? 8 : 0),
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      runTitle('${run['kind'] ?? ''}'),
                      style: nrText(
                        context,
                        size: lead ? 22 : 15,
                        weight: lead ? FontWeight.w800 : FontWeight.w700,
                        height: 1.25,
                        color: ink,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      meta,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: lead ? 15 : 13,
                        color: quiet,
                      ),
                    ),
                    _RunProgressLine(run, onColor: lead),
                  ],
                ),
              ),
            ],
          ),
        ),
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
  Widget build(BuildContext context) => NrGroup(
    key: const ValueKey('runs-queued-card'),
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
        child: Row(
          children: [
            LucideIcon('clock', size: 20, color: AppTheme.textMutedOf(context)),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                '${runs.length} waiting to start',
                style: nrText(context, size: 15, weight: FontWeight.w600),
              ),
            ),
            NrButton(
              key: const ValueKey('runs-queued-toggle'),
              label: expanded ? 'Hide' : 'Show',
              kind: NrButtonKind.plain,
              height: 48,
              expand: false,
              onPressed: onToggle,
            ),
          ],
        ),
      ),
      if (expanded)
        for (final run in runs)
          _QueuedRunRow(
            run: run,
            stopping: stopping.contains('${run['run_id']}'),
            onStop: () => onStop('${run['run_id']}'),
          ),
    ],
  );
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
  Widget build(BuildContext context) => NrListRow(
    title: runTitle('${run['kind'] ?? ''}'),
    onTap: _openRun(context, run),
    padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
    trailing: NrButton(
      key: ValueKey('runs-stop:${run['run_id']}'),
      label: stopping ? 'Stopping…' : 'Stop',
      kind: NrButtonKind.plain,
      height: 48,
      expand: false,
      onPressed: stopping ? null : onStop,
    ),
  );
}

/// Picture for what a task does.
String _runIcon(String kind) {
  final k = kind.toLowerCase();
  if (k.startsWith('login')) return 'key';
  if (k.contains('email')) return 'mail';
  if (k.startsWith('hr-') || k.contains('find_')) return 'user-search';
  if (k.startsWith('autopilot') && !k.contains('selected')) return 'bot';
  if (k.contains('apply') || k.contains('applications')) return 'briefcase';
  if (k.contains('resume')) return 'file-text';
  if (k.contains('post')) return 'newspaper';
  if (k.contains('search') || k == 'career') return 'search';
  return 'activity';
}

/// The result of a finished task, with what needs the owner picked out.
class _RunResultLine extends StatelessWidget {
  const _RunResultLine(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) {
    final style = nrText(
      context,
      size: 14,
      color: AppTheme.textMutedOf(context),
    );
    final phase = runPhase(run);
    final counts = runCounts(run);
    if (counts.isEmpty || (phase != 'finished' && phase != 'stopped')) {
      return Text(_runDescription(run), style: style);
    }
    return Text.rich(
      key: ValueKey('run-receipt:${run['run_id']}'),
      TextSpan(
        children: [
          if (phase == 'stopped') const TextSpan(text: 'Stopped after: '),
          for (final (i, (key, n, label)) in counts.indexed) ...[
            if (i > 0) const TextSpan(text: ', '),
            TextSpan(
              text: '$n $label',
              style: key == 'applications_needing_review'
                  ? TextStyle(
                      color: AppTheme.warnOf(context),
                      fontWeight: FontWeight.w600,
                    )
                  : null,
            ),
          ],
        ],
      ),
      style: style,
    );
  }
}

/// One entry of the timeline: what ran, when, and what came of it.
class _RunRow extends StatelessWidget {
  const _RunRow(this.run, {this.follows = false, this.joined = false});
  final Map<String, dynamic> run;

  /// The line comes in from the entry above of the same day.
  final bool follows;

  /// Another entry of the same day comes next, so the line goes on.
  final bool joined;

  @override
  Widget build(BuildContext context) {
    final phase = runPhase(run);
    // Green stands for something that was confirmed as sent, not for "ended".
    final confirmed =
        run['dry_run'] != true &&
        runCounts(
          run,
        ).any((c) => c.$1 == 'applications_submitted' || c.$1 == 'emails_sent');
    final (icon, tone) = switch (phase) {
      'running' => ('loader', NrTone.info),
      'queued' => ('clock', NrTone.info),
      'failed' => ('octagon-alert', NrTone.danger),
      'stopped' => ('circle-x', NrTone.neutral),
      _ => (
        _runIcon('${run['kind'] ?? ''}'),
        confirmed ? NrTone.success : NrTone.neutral,
      ),
    };
    final (fill, ink) = nrToneColors(context, tone);
    final mode = _runModeLabel(run);
    final time = nrTime(run['started']);
    final notice = runNotice(run);
    return Material(
      key: ValueKey('run-row:${run['run_id']}'),
      type: MaterialType.transparency,
      child: InkWell(
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        onTap: _openRun(context, run),
        child: Stack(
          children: [
            if (joined)
              Positioned(
                left: 20,
                top: 56,
                bottom: 0,
                width: 2,
                child: ColoredBox(color: AppTheme.borderOf(context)),
              ),
            if (follows)
              Positioned(
                left: 20,
                top: 0,
                height: 6,
                width: 2,
                child: ColoredBox(color: AppTheme.borderOf(context)),
              ),
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(
                    label: runPhaseLabel(phase),
                    child: Container(
                      width: 42,
                      height: 42,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: fill,
                        shape: BoxShape.circle,
                      ),
                      child: LucideIcon(icon, size: 20, color: ink),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              child: Text(
                                runTitle('${run['kind'] ?? ''}'),
                                style: nrText(
                                  context,
                                  size: 15,
                                  weight: FontWeight.w600,
                                  height: 1.35,
                                ),
                              ),
                            ),
                            if (time.isNotEmpty) ...[
                              const SizedBox(width: 10),
                              Text(
                                time,
                                style: nrText(
                                  context,
                                  size: 13,
                                  height: 1.55,
                                  color: AppTheme.textMutedOf(context),
                                ),
                              ),
                            ],
                          ],
                        ),
                        const SizedBox(height: 2),
                        _RunResultLine(run),
                        if (phase != 'finished' || mode == 'Practice') ...[
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: [
                              if (phase != 'finished')
                                NrStatusPill(runPhaseLabel(phase), tone: tone),
                              if (mode == 'Practice')
                                const NrStatusPill('Practice'),
                            ],
                          ),
                        ],
                        if (notice.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          InfoNotice(attention: true, message: notice),
                        ],
                      ],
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

/// One day of [NrActivityBars].
typedef NrActivityDay = ({String label, int applied, int emails, bool today});

/// Applications and emails per day, side by side, with the two totals as the
/// legend. Used by Activity and the progress report.
class NrActivityBars extends StatelessWidget {
  const NrActivityBars({super.key, required this.days});
  final List<NrActivityDay> days;

  static const _height = 92.0;

  @override
  Widget build(BuildContext context) {
    final applied = days.fold<int>(0, (n, d) => n + d.applied);
    final emails = days.fold<int>(0, (n, d) => n + d.emails);
    var top = 0;
    for (final d in days) {
      if (d.applied > top) top = d.applied;
      if (d.emails > top) top = d.emails;
    }
    final appliedInk = AppTheme.primaryOf(context);
    final emailInk = AppTheme.fieldBorderOf(context);
    Widget bar(int value, Color color) => Flexible(
      child: Container(
        constraints: const BoxConstraints(maxWidth: 14),
        height: value <= 0 ? 0 : (_height * value / top).clamp(4.0, _height),
        decoration: BoxDecoration(
          color: color,
          borderRadius: const BorderRadius.vertical(
            top: Radius.circular(4),
            bottom: Radius.circular(2),
          ),
        ),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: _total(context, applied, 'Applied', appliedInk)),
            const SizedBox(width: 12),
            Expanded(child: _total(context, emails, 'Emails sent', emailInk)),
          ],
        ),
        const SizedBox(height: 20),
        Semantics(
          container: true,
          excludeSemantics: true,
          label:
              'Last 7 days chart. Emails total: $emails. Applications total: $applied. '
              '${[for (final d in days) '${d.label}: ${d.applied} applied, ${d.emails} emails'].join('; ')}.',
          child: MediaQuery.withClampedTextScaling(
            maxScaleFactor: 1.3,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                for (final d in days)
                  Expanded(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        SizedBox(
                          height: _height,
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              bar(d.applied, appliedInk),
                              const SizedBox(width: 2),
                              bar(d.emails, emailInk),
                            ],
                          ),
                        ),
                        Container(height: 1, color: AppTheme.borderOf(context)),
                        const SizedBox(height: 6),
                        FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Text(
                            d.label,
                            maxLines: 1,
                            style: nrText(
                              context,
                              size: 12,
                              weight: d.today
                                  ? FontWeight.w700
                                  : FontWeight.w500,
                              color: d.today
                                  ? AppTheme.textOf(context)
                                  : AppTheme.textMutedOf(context),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _total(BuildContext context, int value, String label, Color color) =>
      MergeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '$value',
              style: nrText(
                context,
                size: 36,
                weight: FontWeight.w800,
                height: 1.1,
              ),
            ),
            const SizedBox(height: 2),
            Row(
              children: [
                Container(
                  width: 11,
                  height: 11,
                  decoration: BoxDecoration(
                    color: color,
                    borderRadius: BorderRadius.circular(3),
                  ),
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: Text(
                    label,
                    style: nrText(
                      context,
                      size: 14,
                      weight: FontWeight.w500,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      );
}

/// "Last 7 days" built only from the loaded run history: emails sent and
/// confirmed applications per day (outcome_summary).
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
    final emails = List<int>.filled(7, 0);
    final applied = List<int>.filled(7, 0);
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
        if (sent is num) emails[index] += sent.toInt();
        if (submitted is num) applied[index] += submitted.toInt();
      }
    }
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    return NrSection(
      key: const ValueKey('runs-week-chart'),
      title: 'Last 7 days',
      trailing: failed > 0
          ? NrStatusPill('$failed failed', tone: NrTone.danger)
          : null,
      child: inWindow == 0
          ? Text('No tasks ran in the last 7 days.', style: muted)
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                NrActivityBars(
                  days: [
                    for (var i = 0; i < 7; i++)
                      (
                        label: names[days[i].weekday - 1],
                        applied: applied[i],
                        emails: emails[i],
                        today: i == 6,
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                Text(
                  'From the $inWindow task${inWindow == 1 ? '' : 's'} in your recent history.',
                  style: muted,
                ),
              ],
            ),
    );
  }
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
              run != null &&
                  (runIsRunning(run) ||
                      runIsQueued(run) ||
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
        title: const Text('Task details'),
        actions: [
          IconButton(
            tooltip: 'Refresh task',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(runDetailProvider(widget.runId)),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: ref.watch(runDetailProvider(widget.runId)),
          onRetry: () => ref.invalidate(runDetailProvider(widget.runId)),
          data: (run) => RefreshIndicator(
            onRefresh: () async {
              ref.invalidate(runDetailProvider(widget.runId));
              await ref.read(runDetailProvider(widget.runId).future);
            },
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrPagePadding(context, top: 8),
              children: _content(context, run),
            ),
          ),
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, Map<String, dynamic> run) {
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
    final notes = _detailStrings(details['phase_notes']);
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    return [
      if (active)
        _ActiveRunField(run: run, logs: logs, busy: _busy, onStop: _cancel)
      else
        _FinishedRunHeader(run),
      if (runCounts(run).isNotEmpty) ...[
        const SizedBox(height: 24),
        _RunFigures(runCounts(run)),
      ],
      if (runNotice(run) case final notice when notice.isNotEmpty) ...[
        const SizedBox(height: 20),
        InfoNotice(attention: true, message: notice),
      ],
      if (!active && _runModeLabel(run) == 'Practice') const _PracticeNote(),
      if (!_isLoginRun(run)) ...[
        const SizedBox(height: 24),
        NrButton(
          label: hasRunJobs ? 'View jobs from this run' : 'View applications',
          kind: active || !hasRunJobs
              ? NrButtonKind.tonal
              : NrButtonKind.primary,
          icon: 'briefcase',
          onPressed: () => context.go(
            hasRunJobs
                ? '/jobs?run_id=${Uri.encodeComponent(widget.runId)}'
                : '/jobs',
          ),
        ),
      ],
      if (active || runNeedsReview(run)) ...[
        if (ref.watch(attentionProvider).value?.isNotEmpty ?? false)
          const SizedBox(height: 20),
        const AttentionBanner(),
      ],
      if (notes.isNotEmpty)
        _RunNotes(
          notes: notes,
          lookup: details['email_lookup'] is Map
              ? (details['email_lookup'] as Map).cast<String, dynamic>()
              : null,
        ),
      if (postFindings.isNotEmpty) _PostFindings(findings: postFindings),
      if (sentEmails.isNotEmpty)
        _SentEmails(emails: sentEmails)
      else if (run['dry_run'] != true && emailsSent > 0)
        Padding(
          padding: const EdgeInsets.only(top: 20),
          child: Text(
            'Recipient details are not available for this run.',
            style: muted,
          ),
        ),
      if (outcomes.isNotEmpty)
        NrSection(
          title: 'Applications (${outcomes.length})',
          child: _Rows([
            for (final outcome in outcomes) _RunApplicationRow.outcome(outcome),
          ]),
        )
      else if (applicationItems.isNotEmpty)
        NrSection(
          title: 'Applications (${applicationItems.length})',
          child: _Rows([
            for (final item in applicationItems) _RunApplicationRow.item(item),
          ]),
        ),
      if (discovered.isNotEmpty)
        NrSection(
          title: 'Discovered jobs (${discovered.length})',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Scored against your profile. Applying only starts when you turn it on.',
                style: muted,
              ),
              const SizedBox(height: 4),
              _Rows([for (final job in discovered) _DiscoveredJobRow(job)]),
            ],
          ),
        ),
      if (_showLinkedAccountsForRun('${run['kind'] ?? ''}'))
        const _RunLinkedAccounts(),
      const SizedBox(height: 28),
      NrGroup(
        children: [
          if (heldCount > 0 || heldItems.isNotEmpty)
            _HeldJobs(count: heldCount, jobs: heldItems),
          NrDisclosure(
            title: 'Technical details',
            subtitle: 'Task ID and server log',
            icon: 'file-text',
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            children: [
              SelectableText(widget.runId, style: muted),
              const SizedBox(height: 12),
              if (logs.isEmpty)
                Text('No log output yet.', style: muted)
              else
                SizedBox(height: 360, child: LogView(lines: logs)),
            ],
          ),
        ],
      ),
    ];
  }
}

/// The task while it waits or runs, with its last step and Stop.
class _ActiveRunField extends StatelessWidget {
  const _ActiveRunField({
    required this.run,
    required this.logs,
    required this.busy,
    required this.onStop,
  });
  final Map<String, dynamic> run;
  final List<String> logs;
  final bool busy;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final phase = runPhase(run);
    final last = logs.lastWhere((l) => l.trim().isNotEmpty, orElse: () => '');
    final meta = [
      if (nrWhen(run['started']) case final at when at.isNotEmpty) at,
      if (runOriginLabel(run) case final from when from.isNotEmpty) from,
      ?_runModeLabel(run),
    ].join(' · ');
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppTheme.primary,
        borderRadius: BorderRadius.circular(AppTheme.radiusField),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            runPhaseLabel(phase),
            style: nrText(
              context,
              size: 14,
              weight: FontWeight.w600,
              color: Colors.white,
            ),
          ),
          const SizedBox(height: 4),
          Semantics(
            header: true,
            child: Text(
              runTitle('${run['kind'] ?? ''}'),
              style: nrText(
                context,
                size: 25,
                weight: FontWeight.w800,
                height: 1.2,
                color: Colors.white,
              ),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            phase == 'running' && last.isNotEmpty
                ? formatRunProgressLine(last)
                : _runDescription(run, detail: true),
            style: nrText(context, size: 15, color: Colors.white),
          ),
          if (runProgress(run) != null)
            _RunProgressLine(run, onColor: true)
          else if (phase == 'running' &&
              !MediaQuery.disableAnimationsOf(context)) ...[
            const SizedBox(height: 14),
            const LinearProgressIndicator(
              minHeight: 8,
              color: Colors.white,
              backgroundColor: AppTheme.primaryPressed,
              borderRadius: BorderRadius.all(Radius.circular(999)),
            ),
          ],
          if (meta.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text(meta, style: nrText(context, size: 13, color: Colors.white)),
          ],
          const SizedBox(height: 20),
          NrButton(
            label: 'Stop task',
            kind: NrButtonKind.onColorTonal,
            busy: busy,
            onPressed: onStop,
          ),
        ],
      ),
    );
  }
}

class _FinishedRunHeader extends StatelessWidget {
  const _FinishedRunHeader(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) {
    final phase = runPhase(run);
    final mode = _runModeLabel(run);
    final lastStep = formatRunProgressLine(
      (run['log_tail'] as List? ?? const [])
          .lastWhere((line) => '$line'.trim().isNotEmpty, orElse: () => '')
          .toString(),
    );
    final started = nrParseDate(run['started']);
    final finished = nrParseDate(run['finished']);
    final took = started == null || finished == null
        ? null
        : finished.difference(started);
    final meta = [
      if (formatRunTime(run['started']) case final at when at.isNotEmpty) at,
      if (took != null && !took.isNegative)
        took.inMinutes < 1
            ? 'took under a minute'
            : took.inMinutes < 60
            ? 'took ${took.inMinutes} min'
            : 'took ${took.inHours} hr ${took.inMinutes % 60} min'
      else if (started == null)
        if (formatRunTime(run['finished']) case final at when at.isNotEmpty)
          'finished $at',
    ].join(', ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        NrScreenHeader(title: runTitle('${run['kind'] ?? ''}')),
        const SizedBox(height: 10),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            NrStatusPill(
              runPhaseLabel(phase),
              tone: phase == 'failed' ? NrTone.danger : NrTone.neutral,
              icon: switch (phase) {
                'failed' => 'octagon-alert',
                'stopped' => 'circle-x',
                _ => 'check',
              },
            ),
            if (mode != null) NrStatusPill(mode),
            if (runOriginLabel(run) case final from when from.isNotEmpty)
              NrStatusPill(from),
          ],
        ),
        const SizedBox(height: 14),
        Text(
          _runDescription(run, detail: true),
          style: nrText(
            context,
            size: 15,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
        if (phase == 'failed' && lastStep.isNotEmpty) ...[
          const SizedBox(height: 14),
          InfoNotice(message: 'Last step: $lastStep'),
          const SizedBox(height: 10),
        ],
        if (meta.isNotEmpty) ...[
          const SizedBox(height: 4),
          Text(
            meta,
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        ],
      ],
    );
  }
}

/// The run's counts as large numbers, up to three beside each other.
class _RunFigures extends StatelessWidget {
  const _RunFigures(this.counts);
  final List<(String, int, String)> counts;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final wide = MediaQuery.textScalerOf(context).scale(14) <= 18;
      final columns = counts.length < 3 || !wide ? 2 : 3;
      return Wrap(
        runSpacing: 18,
        children: [
          for (final (key, n, label) in counts)
            SizedBox(
              width: box.maxWidth / columns,
              child: Padding(
                padding: const EdgeInsets.only(right: 10),
                child: NrStatFigure(
                  value: n,
                  label: label,
                  size: 40,
                  color: switch (key) {
                    'applications_needing_review' => AppTheme.warnOf(context),
                    'email_failures' => AppTheme.errorOf(context),
                    _ => null,
                  },
                ),
              ),
            ),
        ],
      );
    },
  );
}

/// Rows straight on the page with hairlines between them.
class _Rows extends StatelessWidget {
  const _Rows(this.children);
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final (i, child) in children.indexed) ...[
        if (i > 0) Divider(height: 1, color: AppTheme.borderOf(context)),
        child,
      ],
    ],
  );
}

bool _hasActivePostApplications(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  final details = summary is Map ? summary['details'] : null;
  if (details is! Map) return false;
  return _detailMaps(details['post_findings']).any(
    (finding) =>
        (finding['application_run_id'] ?? '').toString().isNotEmpty &&
        const {'queued', 'running'}.contains(finding['apply_status']),
  );
}

List<Map<String, dynamic>> _detailMaps(Object? value) => value is List
    ? value.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList()
    : const [];

List<String> _detailStrings(Object? value) => value is List
    ? value.whereType<String>().where((s) => s.trim().isNotEmpty).toList()
    : const [];

/// Why a run found, sent or applied to what it did, including why counts were 0.
class _RunNotes extends StatelessWidget {
  const _RunNotes({required this.notes, this.lookup});

  final List<String> notes;
  final Map<String, dynamic>? lookup;

  @override
  Widget build(BuildContext context) {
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
    final lines = [
      ...notes,
      if (showLookup && lookupText.isNotEmpty) 'Email: $lookupText',
    ];
    return NrSection(
      title: 'What happened',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final line in lines)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 8, right: 12),
                    child: Container(
                      width: 6,
                      height: 6,
                      decoration: BoxDecoration(
                        color: AppTheme.primaryOf(context),
                        shape: BoxShape.circle,
                      ),
                    ),
                  ),
                  Expanded(
                    child: Text(
                      line,
                      style: nrText(
                        context,
                        size: 15,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// Matched hiring posts from a `posts` run: who posted, how to apply and
/// what happened to that application.
class _PostFindings extends StatelessWidget {
  const _PostFindings({required this.findings});

  final List<Map<String, dynamic>> findings;

  static String _channel(String raw) => switch (raw) {
    'email' => 'Apply by email',
    'link' => 'Career link',
    'both' => 'Email or link',
    _ => '',
  };

  static (String, NrTone)? _status(String raw) => switch (raw) {
    'applied' => ('Applied', NrTone.success),
    'already_applied' => ('Applied earlier', NrTone.success),
    'running' => ('Applying…', NrTone.info),
    'emailed' => ('Emailed HR', NrTone.success),
    'form_unconfirmed' => ('Check if sent', NrTone.needsYou),
    'closed' => ('Job closed', NrTone.neutral),
    'cancelled' => ('Cancelled', NrTone.neutral),
    'failed' => ('Failed', NrTone.danger),
    'dry_run' => ('Practice, not sent', NrTone.neutral),
    'queued' || 'email_queued' => ('Waiting', NrTone.info),
    'needs_review' => ('Needs review', NrTone.needsYou),
    'no_link' => ('No link', NrTone.neutral),
    _ => null,
  };

  @override
  Widget build(BuildContext context) => NrSection(
    key: const ValueKey('post-findings-card'),
    title: 'Matched posts (${findings.length})',
    child: _Rows([for (final f in findings) _finding(context, f)]),
  );

  Widget _finding(BuildContext context, Map<String, dynamic> f) {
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
    final small = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            role.isEmpty ? 'Hiring post' : role,
            style: nrText(context, size: 15, weight: FontWeight.w600),
          ),
          if (who.isNotEmpty || where.isNotEmpty)
            Text(
              [who, where].where((p) => p.isNotEmpty).join(' · '),
              style: small,
            ),
          if (channel.isNotEmpty || status != null) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                if (status != null) NrStatusPill(status.$1, tone: status.$2),
                if (channel.isNotEmpty) NrStatusPill(channel),
              ],
            ),
          ],
          if (reason.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                reason,
                style: nrText(
                  context,
                  size: 14,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
            ),
          if (s('email_status') == 'not_sent')
            Text('Email delivery was not confirmed.', style: small),
          if (s('email_status') == 'sent' && s('apply_status') != 'emailed')
            Text('HR email sent', style: small),
          for (final e in emails)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: SelectableText(e, style: small),
            ),
          for (final l in links)
            Semantics(
              link: true,
              child: InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: () => openJobPosting(context, l),
                child: Container(
                  constraints: const BoxConstraints(minHeight: 48),
                  alignment: AlignmentDirectional.centerStart,
                  child: Text(
                    l,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(
                      color: AppTheme.primaryTextOf(context),
                      decoration: TextDecoration.underline,
                    ),
                  ),
                ),
              ),
            ),
          if (childRun.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: NrButton(
                label: 'View application progress',
                kind: NrButtonKind.tonal,
                height: 48,
                expand: false,
                onPressed: () =>
                    context.push('/runs/${Uri.encodeComponent(childRun)}'),
              ),
            ),
        ],
      ),
    );
  }
}

class _SentEmails extends StatelessWidget {
  const _SentEmails({required this.emails});

  final List<Map<String, dynamic>> emails;

  @override
  Widget build(BuildContext context) => NrSection(
    title: 'Emails sent (${emails.length})',
    child: _Rows([
      for (final e in emails)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              NrMonogram(
                '${e['company'] ?? ''}'.isEmpty
                    ? '${e['to_email'] ?? ''}'
                    : '${e['company']}',
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SelectableText(
                      '${e['to_email'] ?? ''}',
                      style: nrText(context, size: 15, weight: FontWeight.w600),
                    ),
                    if ([
                          if ('${e['title'] ?? ''}'.isNotEmpty) '${e['title']}',
                          if ('${e['company'] ?? ''}'.isNotEmpty)
                            '${e['company']}',
                        ].join(' · ')
                        case final about when about.isNotEmpty)
                      Text(
                        about,
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                    if ('${e['subject'] ?? ''}'.isNotEmpty)
                      Text(
                        '${e['subject']}',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
    ]),
  );
}

/// One application of the run. Opens the job, where its actions are.
class _RunApplicationRow extends StatelessWidget {
  const _RunApplicationRow({
    required this.item,
    required this.status,
    this.failed = false,
  });

  /// A live per-application result.
  factory _RunApplicationRow.outcome(Map<String, dynamic> outcome) {
    final raw = '${outcome['status'] ?? outcome['state'] ?? 'unknown'}';
    final code = '${outcome['reason_code'] ?? ''}';
    final missing = outcome['missing_questions'] as List? ?? const [];
    final needsAnswer =
        outcome['needs_answer'] == true ||
        missing.isNotEmpty ||
        const {
          'ats_unanswered',
          'input_required',
          'naukri_question',
          'answer_pending',
        }.contains(code);
    return _RunApplicationRow(
      item: outcome,
      // B46: the backend's state, the same words as Jobs.
      status: _chip(
        outcome,
        needsAnswer
            ? 'requires_input'
            : (raw == 'unresolved' ? 'needs_review' : raw),
        answerable: missing.isNotEmpty,
      ),
      failed: !needsAnswer && outcome['state'] == 'error',
    );
  }

  /// An entry of the run's saved summary.
  factory _RunApplicationRow.item(Map<String, dynamic> item) {
    final raw = '${item['status'] ?? ''}'.isNotEmpty
        ? '${item['status']}'
        : '${item['state'] ?? ''}';
    return _RunApplicationRow(
      item: item,
      status: raw.isEmpty
          ? ''
          : _chip(item, raw == 'unresolved' ? 'needs_review' : raw),
    );
  }

  static String _chip(
    Map<String, dynamic> job,
    String fallback, {
    bool answerable = false,
  }) {
    final display = jobDisplay(job);
    final state = '${display?['state'] ?? fallback}';
    return state == 'requires_input' &&
            display != null &&
            editableQuestions(job).isEmpty &&
            !answerable
        ? 'company_site'
        : state;
  }

  final Map<String, dynamic> item;
  final String status;
  final bool failed;

  @override
  Widget build(BuildContext context) {
    String s(String key) => '${item[key] ?? ''}'.trim();
    final reason = s('reason').isNotEmpty ? s('reason') : s('message');
    final title = s('title').isEmpty
        ? 'Application ${s('job_id')}'.trim()
        : s('title');
    final company = s('company');
    final platform = s('platform');
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    return Semantics(
      button: true,
      hint: 'Open job',
      child: InkWell(
        onTap: () => showJobDetails(context, _runJobMap(item)),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              NrMonogram(company.isEmpty ? title : company),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: nrText(
                        context,
                        size: 15,
                        weight: FontWeight.w600,
                        height: 1.35,
                      ),
                    ),
                    if (company.isNotEmpty || platform.isNotEmpty)
                      Text(
                        [
                          if (company.isNotEmpty) company,
                          if (platform.isNotEmpty)
                            friendlyPlatformName(platform),
                        ].join(' · '),
                        style: muted,
                      ),
                    if (status.isNotEmpty || failed) ...[
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          if (status.isNotEmpty) StatusChip(status),
                          if (failed && status != 'error')
                            const StatusChip('error'),
                        ],
                      ),
                    ],
                    if (reason.isNotEmpty) ...[
                      const SizedBox(height: 6),
                      Text(
                        reason,
                        style: nrText(
                          context,
                          size: 14,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                    ],
                    if (s('evidence').isNotEmpty) ...[
                      const SizedBox(height: 6),
                      Text('Confirmation: ${s('evidence')}', style: muted),
                    ],
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.only(left: 8, top: 12),
                child: LucideIcon(
                  'chevron-right',
                  size: 18,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _DiscoveredJobRow extends StatelessWidget {
  const _DiscoveredJobRow(this.job);
  final Map<String, dynamic> job;

  @override
  Widget build(BuildContext context) {
    final title = '${job['title'] ?? 'Untitled role'}';
    final company = '${job['company'] ?? ''}';
    final skipped = job['status'] == 'skip';
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    return InkWell(
      onTap: () => showJobDetails(context, _runJobMap(job)),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Row(
          children: [
            NrMonogram(company.isEmpty ? title : company),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: nrText(
                      context,
                      size: 15,
                      weight: FontWeight.w600,
                      height: 1.35,
                    ),
                  ),
                  Text(
                    [
                      if (company.isNotEmpty) company,
                      if ('${job['location'] ?? ''}'.isNotEmpty)
                        '${job['location']}',
                      if (jobSource(job).isNotEmpty) jobSource(job),
                    ].join(' · '),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: muted,
                  ),
                  if (skipped) ...[
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        const StatusChip('skip'),
                        if ('${job['reason'] ?? ''}'.isNotEmpty)
                          Text('${job['reason']}', style: muted),
                      ],
                    ),
                  ],
                ],
              ),
            ),
            if (job['score'] is num) ...[
              const SizedBox(width: 12),
              Text(
                '${(job['score'] as num).round()}%',
                semanticsLabel: '${(job['score'] as num).round()}% match',
                style: nrText(
                  context,
                  size: 16,
                  weight: FontWeight.w800,
                  color: skipped
                      ? AppTheme.textMutedOf(context)
                      : AppTheme.primaryTextOf(context),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _HeldJobs extends StatelessWidget {
  const _HeldJobs({required this.count, required this.jobs});

  final int count;
  final List<Map<String, dynamic>> jobs;

  @override
  Widget build(BuildContext context) => NrDisclosure(
    title: 'Held jobs ($count)',
    subtitle: 'Paused until the reason is fixed',
    icon: 'circle-pause',
    childrenPadding: const EdgeInsets.only(bottom: 12),
    children: [
      for (final j in jobs)
        NrListRow(
          title: '${j['title'] ?? ''}'.isEmpty
              ? 'Job ${j['job_id'] ?? ''}'
              : '${j['title']}',
          subtitle: [
            [
              if ('${j['company'] ?? ''}'.isNotEmpty) '${j['company']}',
              if ('${j['platform'] ?? ''}'.isNotEmpty) '${j['platform']}',
            ].join(' · '),
            '${j['reason'] ?? ''}',
          ].where((line) => line.isNotEmpty).join('\n'),
          subtitleMaxLines: 6,
          onTap: () => showJobDetails(context, _runJobMap(j)),
        ),
      if (count > jobs.length)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
          child: Text(
            jobs.isEmpty
                ? 'The list was too long to send. Open Jobs to see them.'
                : 'Showing ${jobs.length} of $count',
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        ),
    ],
  );
}

/// Under a finished practice run: says nothing was sent and, while the saved
/// profile keeps the scheduled autopilot in practice mode, links to the switch
/// that changes it.
class _PracticeNote extends ConsumerWidget {
  const _PracticeNote();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(profileProvider).value?['profile'];
    final safety = profile is Map ? profile['safety'] : null;
    // The server treats a missing dry_run_default as true (selected_apply.dry_mode).
    final practiceDefault =
        profile is Map &&
        (safety is! Map || safety['dry_run_default'] != false);
    return Padding(
      padding: const EdgeInsets.only(top: 20),
      child: InfoNotice(
        message: 'Practice mode: nothing was sent to employers.',
        action: practiceDefault
            ? TextButton(
                onPressed: () => context.push('/settings/profile'),
                child: const Text('Turn on sending'),
              )
            : null,
      ),
    );
  }
}

/// Shows per-platform saved sign-in status (LinkedIn / Naukri / Indeed) on
/// Autopilot, apply and global-search run details (Bug 12).
class _RunLinkedAccounts extends ConsumerWidget {
  const _RunLinkedAccounts();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider).value;
    if (status == null) return const SizedBox.shrink();
    final sessions = status['login_sessions_saved'] as Map? ?? const {};
    return NrSection(
      key: const ValueKey('run-linked-accounts'),
      title: 'Linked accounts',
      child: NrGroup(
        children: [
          for (final platform in homePlatforms)
            if (sessions[platform.$1] == true)
              NrListRow(
                title: platform.$2,
                subtitle: platform.$1 == 'naukri' ? 'Phone apply' : null,
                leading: LucideIcon(
                  'circle-check',
                  size: 21,
                  color: AppTheme.successOf(context),
                ),
                trailing: const LinkState(true),
              )
            else
              NrListRow(
                title: platform.$2,
                subtitle: platform.$1 == 'naukri' ? 'Phone apply' : null,
                leading: LucideIcon(
                  'circle-alert',
                  size: 21,
                  color: AppTheme.warnOf(context),
                ),
                trailing: const LinkState(false),
                onTap: () => context.push(
                  '/tools/login_platform',
                  extra: {'platform': platform.$1},
                ),
              ),
        ],
      ),
    );
  }
}
