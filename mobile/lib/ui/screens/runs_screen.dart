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
        showJobDetails,
        siteWord;
import '../widgets/log_view.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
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
  'search-global' || 'global-search' || 'multi-board-search' => 'Job search',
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
  'send_hr_emails' => 'Recruiter emails',
  'career-apply' => 'Company applications',
  'career' => 'Company job discovery',
  'autopilot' => 'Automatic mode',
  'autopilot-email' => 'Automatic emails',
  'posts' || 'post-scan' => 'Hiring post discovery',
  'career-page-scan' => 'Company page scan',
  _ when kind == 'hr' || kind.startsWith('hr-') => 'Recruiter search',
  'indeed-search' => 'Indeed job search',
  'task-whatsapp_send' => 'WhatsApp messages',
  'prepare-linkedin' => 'LinkedIn preparation',
  'naukri-resume' => 'Naukri resume update',
  _ =>
    kind.isEmpty
        ? 'Background task'
        : friendlyPlatformName(kind.replaceAll('-', ' ')),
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
  'interval' => 'Started by automatic mode',
  'alarm' => 'Started at its start time',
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
    'applications_needing_review': ('needs you', 'need you'),
    'drafts': ('email draft', 'email drafts'),
    'previewed': ('practice application', 'practice applications'),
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

/// One line for the counts, such as "6 applied, 2 need you".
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
    return 'Some applications need you before they can go on.';
  }
  if (runIsFailed(run)) {
    return runFailure(run).reason;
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

/// Tasks that fill in or send applications. Stopping one needs its own words.
bool runIsApplying(Map<String, dynamic> run) {
  final kind = '${run['kind'] ?? ''}';
  return kind.startsWith('apply-') ||
      const {
        'autopilot',
        'autopilot-selected',
        'selected-apply',
        'applications-selected',
        'career-apply',
      }.contains(kind);
}

/// When the next automatic start is known: "Automatic mode starts again
/// tomorrow at 9:30 AM." Only reads what is already loaded.
String? _nextAutomaticStart(WidgetRef ref) {
  if (!ref.exists(statusProvider)) return null;
  final data = ref.read(statusProvider).value;
  final scheduler = data?['scheduler'];
  if (data == null || scheduler is! Map) return null;
  if ((data['autopilot'] as Map?)?['stopped'] == true ||
      scheduler['thread_running'] == false) {
    return null;
  }
  final now = DateTime.now();
  final times = <DateTime>[];
  void add(Object? item) {
    if (item is! Map) return;
    final at = nrParseDate(item['next_at'] ?? item['next']);
    if (at != null && at.isAfter(now)) times.add(at);
  }

  final autopilot = scheduler['autopilot'];
  if (autopilot is Map &&
      autopilot['every_hours'] is num &&
      (autopilot['every_hours'] as num) > 0) {
    add(autopilot);
  }
  for (final alarm in scheduler['alarms'] as List? ?? const []) {
    if (alarm is Map && alarm['enabled'] == true) add(alarm);
  }
  if (times.isEmpty) return null;
  times.sort();
  final day = nrDay(times.first);
  final when = day == 'Today' || day == 'Tomorrow'
      ? day.toLowerCase()
      : 'on $day';
  return 'Automatic mode starts again $when at ${nrTime(times.first)}.';
}

/// Asks first, then stops [run]. True when the server took the request. Home
/// and Activity use this one check.
Future<bool> cancelTask(
  BuildContext context,
  WidgetRef ref,
  Map<String, dynamic> run, {
  VoidCallback? onConfirmed,
}) async {
  final applying = runIsApplying(run);
  final next = applying ? _nextAutomaticStart(ref) : null;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      scrollable: true,
      title: Text(applying ? 'Stop applying now?' : 'Stop this task?'),
      content: Text(
        applying
            ? 'Waiting jobs are cancelled. The one being filled in right now '
                  'may still go out. Applications already sent stay sent.'
                  '${next == null ? '' : ' $next'}'
            : 'Queued work will be cancelled and running work will be asked to stop. Actions already completed remain in the application history.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogContext, false),
          child: Text(applying ? 'Keep going' : 'Keep running'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(dialogContext, true),
          child: Text(applying ? 'Stop' : 'Stop task'),
        ),
      ],
    ),
  );
  if (confirmed != true || !context.mounted) return false;
  onConfirmed?.call();
  final response = await requireClientFrom(ref)
      .call('cancel_run', {'run_id': '${run['run_id']}'});
  if (response.isError) {
    throw ApiException(response.error ?? 'The task could not be stopped.');
  }
  return true;
}

/// Where the owner can put a failed task right.
typedef RunFix = ({String label, String route, Object? extra});

const _siteNames = {
  'linkedin': 'LinkedIn',
  'naukri': 'Naukri',
  'indeed': 'Indeed',
};

String? _runSite(Map<String, dynamic> run, String text) {
  final kind = '${run['kind'] ?? ''}'.toLowerCase();
  for (final id in _siteNames.keys) {
    if (kind.contains(id)) return id;
  }
  final found = {
    for (final id in _siteNames.keys)
      if (text.contains(id)) id,
  };
  return found.length == 1 ? found.single : null;
}

/// Opens the form of the same task. It starts nothing by itself.
RunFix? _tryAgain(Map<String, dynamic> run) {
  final kind = '${run['kind'] ?? ''}';
  final site = _runSite(run, '');
  final (String, Object?)? to = switch (kind) {
    'search-global' ||
    'global-search' ||
    'multi-board-search' ||
    'career' => ('/search', null),
    'posts' || 'post-scan' => ('/search?mode=posts', null),
    'autopilot' || 'autopilot-email' => ('/tools/autopilot_run', null),
    'naukri-resume' => ('/tools/sync_resume', null),
    'task-send_hr_emails' ||
    'task_send_hr_emails' ||
    'send-hr-emails' ||
    'send_hr_emails' => ('/tools/send_hr_emails', null),
    _ when kind.startsWith('apply-') => (
      '/tools/apply_jobs',
      {'platform': ?site},
    ),
    _ when runIsApplying(run) => ('/jobs', null),
    _ when _isContactLookup(run) => ('/tools/find_hr_emails', null),
    _ => null,
  };
  return to == null ? null : (label: 'Try again', route: to.$1, extra: to.$2);
}

/// Why a task failed, in plain words, and the one step that helps. Taken from
/// the results and the last log lines of the server; when they do not say, so
/// does this.
({String reason, RunFix? fix}) runFailure(Map<String, dynamic> run) {
  final summary = run['outcome_summary'];
  final sent = [
    if (summary is Map) ...[
      summary['applications_submitted'],
      summary['emails_sent'],
    ],
  ].any((n) => n is num && n > 0);
  final reasons = {
    for (final o in runOutcomes(run))
      if ('${o['reason'] ?? ''}'.trim() case final text when text.isNotEmpty)
        text,
  };
  final log = [
    for (final line in run['log_tail'] as List? ?? const [])
      if ('$line'.trim().isNotEmpty) '$line'.trim(),
  ];
  final last = log.length > 6 ? log.sublist(log.length - 6) : log;
  final text = [...reasons, ...last].join('\n').toLowerCase();
  final site = _runSite(run, text);
  final name = _siteNames[site];
  final signIn = site == null
      ? null
      : (
          label: 'Sign in to $name again',
          route: '/tools/login_platform',
          extra: {'platform': site} as Object?,
        );

  if (_isLoginRun(run)) {
    return (
      reason: name == null
          ? 'The sign-in was not finished, so nothing was saved.'
          : 'The sign-in to $name was not finished, so nothing was saved.',
      fix: signIn,
    );
  }
  bool says(String pattern) => RegExp(pattern).hasMatch(text);
  if (runOutcomes(run).any(
        (o) =>
            o['state'] == 'login_required' ||
            const {'login', 'login_required'}.contains(o['status']),
      ) ||
      says(
        r'session (has )?expired|signed (you )?out|logged (you )?out|not signed in|'
        r'not logged in|sign in again|log in again|login required|'
        r'(sign-in|login) (has )?expired|no saved (session|login)',
      )) {
    return (
      reason:
          '${name ?? 'The job site'} asked you to sign in again, so this task stopped.',
      fix:
          signIn ??
          (label: 'Check your sign-ins', route: '/settings', extra: null),
    );
  }
  if (says(
    r'captcha|human check|security check|verify (that )?you are human',
  )) {
    return (
      reason:
          '${name ?? 'The job site'} asked for a security check, so this task stopped.',
      fix: _tryAgain(run),
    );
  }
  if (says(r'kill-switch|autopilot is stopped|automatic mode is off')) {
    return (
      reason: 'Automatic mode was turned off, so this task stopped.',
      fix: null,
    );
  }
  if (says(
    r'timed? ?out|connection (refused|reset|closed)|err_internet|'
    r'err_name_not_resolved|network is unreachable|could not connect',
  )) {
    return (
      reason:
          '${name ?? 'A page'} did not answer in time, so this task stopped.',
      fix: _tryAgain(run),
    );
  }
  if (reasons.length == 1) {
    return (reason: reasons.single, fix: _tryAgain(run));
  }
  return (
    reason: sent
        ? 'We do not know why.'
        : 'We do not know why. Nothing was confirmed.',
    fix: _tryAgain(run),
  );
}

bool _runHasActiveOutcome(Map<String, dynamic> run) => runOutcomes(run).any(
  (outcome) => const {'running', 'in_progress'}.contains(
    '${jobDisplay(outcome)?['state'] ?? outcome['state'] ?? outcome['status'] ?? ''}'
        .toLowerCase(),
  ),
);

/// Phase of a run for every Runs surface: Waiting, Running, Done, Stopped or Failed (never "needs you").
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

  /// Open on "Start times" (old /schedule links land here).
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

  Future<void> _stop(Map<String, dynamic> run) async {
    final runId = '${run['run_id']}';
    if (_stopping.contains(runId)) return;
    try {
      final stopped = await cancelTask(
        context,
        ref,
        run,
        onConfirmed: () => setState(() => _stopping.add(runId)),
      );
      if (stopped && mounted) {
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

  static const _title = NrHeader(title: 'Activity', back: false);

  List<Widget> _tabs() => [
    NrTabs<_RunsMode>(
      key: const ValueKey('runs-mode-bar'),
      items: const [
        NrChipItem(
          _RunsMode.timeline,
          'History',
          key: ValueKey('runs-mode:timeline'),
        ),
        NrChipItem(
          _RunsMode.schedule,
          'Start times',
          key: ValueKey('runs-mode:schedule'),
        ),
      ],
      selected: _mode,
      onSelected: (mode) => setState(() => _mode = mode),
    ),
    const SizedBox(height: nrBlockGap),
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
      body: _mode == _RunsMode.schedule
          ? ScheduleScreen(embedded: true, leading: _tabs())
          : _timeline(context),
    );
  }

  Widget _timeline(BuildContext context) {
    if (ref.watch(clientProvider) == null) {
      return NrPage(
        header: _title,
        children: [
          ..._tabs(),
          const NotConnectedCard(
            message: 'Connect your server to watch tasks as they run and see what each one did.',
          ),
        ],
      );
    }
    final runs = ref.watch(runsProvider);
    return NrPage(
      header: _title,
      onRefresh: () async {
        ref.invalidate(queueProvider);
        try {
          await ref.refresh(runsProvider.future).then<void>((_) {});
        } catch (_) {
          // The page shows the failure and a way to try again.
        }
      },
      children: [
        ..._tabs(),
        ...runs.when(
          skipLoadingOnRefresh: true,
          loading: () => const [
            NrSkeletonList(rows: 7, padding: EdgeInsets.zero),
          ],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(runsProvider),
            ),
          ],
          data: (all) => _timelineRows(context, all),
        ),
      ],
    );
  }

  Future<void> _pickFilter(
    BuildContext link,
    List<(_RunFilter, String, int)> choices,
  ) async {
    final box = link.findRenderObject()! as RenderBox;
    final overlay =
        Navigator.of(link).overlay!.context.findRenderObject()! as RenderBox;
    final corner = box.localToGlobal(
      Offset(0, box.size.height),
      ancestor: overlay,
    );
    final picked = await showMenu<_RunFilter>(
      context: link,
      position: RelativeRect.fromLTRB(
        corner.dx,
        corner.dy,
        overlay.size.width - corner.dx - box.size.width,
        0,
      ),
      items: [
        for (final (value, label, count) in choices)
          PopupMenuItem(
            key: ValueKey('runs-filter:${value.name}'),
            value: value,
            child: Semantics(
              selected: value == _filter,
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      value == _RunFilter.all ? label : '$label $count',
                      style: nrType(
                        link,
                        NrType.text,
                        strong: value == _filter,
                      ),
                    ),
                  ),
                  if (value == _filter) ...[
                    const SizedBox(width: s16),
                    LucideIcon(
                      'check',
                      size: s16,
                      color: AppTheme.primaryTextOf(link),
                    ),
                  ],
                ],
              ),
            ),
          ),
      ],
    );
    if (picked == null || !mounted) return;
    setState(() {
      _filter = picked;
      _visibleCount = _initialVisible;
    });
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
    final days = <(String, List<Map<String, dynamic>>)>[];
    for (final run in shown) {
      final day = nrDay(run['started'], fallback: 'Earlier');
      if (days.isEmpty || days.last.$1 != day) days.add((day, []));
      days.last.$2.add(run);
    }
    final choices = [
      (_RunFilter.all, 'All', all.length),
      (_RunFilter.active, 'In progress', live.length),
      (_RunFilter.failed, 'Failed', failed),
    ];
    final menu = Builder(
      key: const ValueKey('runs-filter-pills'),
      builder: (link) => NrLink(
        switch (_filter) {
          _RunFilter.all => 'All tasks',
          _RunFilter.active => 'In progress',
          _RunFilter.failed => 'Failed',
        },
        icon: 'chevron-down',
        onPressed: () => _pickFilter(link, choices),
      ),
    );
    return [
      if (_filter != _RunFilter.active && live.isNotEmpty)
        _LiveCard(
          running: running,
          queued: queued,
          expanded: _queuedExpanded,
          onToggle: () => setState(() => _queuedExpanded = !_queuedExpanded),
          stopping: _stopping,
          onStop: _stop,
        ),
      if (list.isEmpty)
        NrSection(
          title: 'Tasks',
          trailing: menu,
          child: NrCard(
            child: Text(
              switch (_filter) {
                _RunFilter.active => 'Nothing is running right now.',
                _RunFilter.failed => 'No task has failed.',
                _RunFilter.all => 'Finished tasks show up here.',
              },
              style: nrType(
                context,
                NrType.small,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
        ),
      for (final (i, (day, runs)) in days.indexed)
        NrSection(
          title: day,
          trailing: i == 0 ? menu : null,
          child: NrGroup(
            children: [for (final run in runs) _runRow(context, run)],
          ),
        ),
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
      'career' => 'Company site',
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

/// The name of a running task and where it works, such as "Applying on
/// LinkedIn, since 7:40 PM".
String _runWhere(Map<String, dynamic> run, {required bool named}) {
  final since = nrTime(run['started']);
  final kind = '${run['kind'] ?? ''}';
  final site = kind.startsWith('apply-') ? _siteNames[_runSite(run, '')] : null;
  final what = site != null
      ? 'Applying on $site'
      : named
      ? runTitle(kind)
      : '';
  return [
    if (run['dry_run'] == true) 'Practice, nothing is sent.',
    if (what.isNotEmpty)
      since.isEmpty ? what : '$what, since $since'
    else if (since.isNotEmpty)
      'Started $since',
  ].join(' ');
}

/// "4 of 10 finished", only from results that the server reported.
String? _runHeadline(Map<String, dynamic> run) {
  final progress = runProgress(run);
  if (progress == null) return null;
  final total = runOutcomes(run).length;
  return '${(progress * total).round()} of $total finished';
}

/// What a running task does at this moment.
String _runNow(Map<String, dynamic> run) {
  for (final o in runOutcomes(run)) {
    if (o['state'] != 'running') continue;
    final title = '${o['title'] ?? ''}'.trim();
    final company = '${o['company'] ?? ''}'.trim();
    if (title.isEmpty) break;
    return 'Now: $title${company.isEmpty ? '' : ' at $company'}';
  }
  final last = [
    for (final line in run['log_tail'] as List? ?? const [])
      if ('$line'.trim().isNotEmpty) '$line',
  ].lastOrNull;
  return last == null ? _runDescription(run) : formatRunProgressLine(last);
}

/// Everything that is running or waiting, on one card.
class _LiveCard extends StatelessWidget {
  const _LiveCard({
    required this.running,
    required this.queued,
    required this.expanded,
    required this.onToggle,
    required this.stopping,
    required this.onStop,
  });

  final List<Map<String, dynamic>> running;
  final List<Map<String, dynamic>> queued;
  final bool expanded;
  final VoidCallback onToggle;
  final Set<String> stopping;
  final ValueChanged<Map<String, dynamic>> onStop;

  @override
  Widget build(BuildContext context) {
    final waiting = queued.length;
    return NrCard(
      padding: EdgeInsets.zero,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, run) in running.indexed) ...[
            if (i > 0) const Divider(),
            _LiveRun(
              run: run,
              lead: i == 0,
              stopping: stopping.contains('${run['run_id']}'),
              onStop: () => onStop(run),
            ),
          ],
          if (waiting > 0) ...[
            if (running.isNotEmpty) const Divider(),
            Column(
              key: const ValueKey('runs-queued-card'),
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(
                  button: true,
                  expanded: expanded,
                  child: InkWell(
                    key: const ValueKey('runs-queued-toggle'),
                    onTap: onToggle,
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: s48),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: s16,
                          vertical: s8,
                        ),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                running.isEmpty
                                    ? waiting == 1
                                          ? '1 task is waiting to start'
                                          : '$waiting tasks are waiting to start'
                                    : waiting == 1
                                    ? '1 more task starts after this'
                                    : '$waiting more tasks start after this',
                                style: nrType(context, NrType.small),
                              ),
                            ),
                            const SizedBox(width: s8),
                            AnimatedRotation(
                              turns: expanded ? .25 : 0,
                              duration: nrMotion(context),
                              child: LucideIcon(
                                'chevron-right',
                                size: s16,
                                color: AppTheme.textSecondaryOf(context),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
                if (expanded)
                  for (final run in queued) ...[
                    const Divider(indent: s16, endIndent: s16),
                    NrListRow(
                      title: runTitle('${run['kind'] ?? ''}'),
                      onTap: _openRun(context, run),
                      trailing: NrButton(
                        key: ValueKey('runs-stop:${run['run_id']}'),
                        label: stopping.contains('${run['run_id']}')
                            ? 'Stopping…'
                            : 'Stop',
                        kind: NrButtonKind.plain,
                        expand: false,
                        onPressed: stopping.contains('${run['run_id']}')
                            ? null
                            : () => onStop(run),
                      ),
                    ),
                  ],
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// A task that runs now. The first one carries the largest text of the page.
class _LiveRun extends StatelessWidget {
  const _LiveRun({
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
    final large = nrLargeText(context);
    final headline = lead ? _runHeadline(run) : null;
    final where = _runWhere(run, named: headline != null);
    final progress = runProgress(run);
    final stop = NrButton(
      key: ValueKey('runs-stop:${run['run_id']}'),
      label: stopping ? 'Stopping…' : 'Stop',
      kind: NrButtonKind.outlined,
      expand: large,
      onPressed: stopping ? null : onStop,
    );
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          headline ?? runTitle('${run['kind'] ?? ''}'),
          style: nrType(
            context,
            lead ? NrType.display : NrType.text,
            strong: true,
          ),
        ),
        if (where.isNotEmpty) ...[
          if (lead) const SizedBox(height: s8),
          Text(
            where,
            style: nrType(
              context,
              NrType.small,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
        ],
      ],
    );
    return InkWell(
      key: ValueKey('runs-live:${run['run_id']}'),
      onTap: _openRun(context, run),
      child: Padding(
        padding: const EdgeInsets.all(s16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (large) ...[
              words,
              const SizedBox(height: s16),
              stop,
            ] else
              Row(
                children: [
                  Expanded(child: words),
                  const SizedBox(width: s16),
                  stop,
                ],
              ),
            if (progress != null) ...[
              SizedBox(height: large || lead ? s16 : s8),
              NrProgressBar(value: progress),
              if (!lead) ...[
                const SizedBox(height: s8),
                Text(_runHeadline(run)!, style: nrType(context, NrType.small)),
              ],
            ],
            const SizedBox(height: s8),
            Text(_runNow(run), style: nrType(context, NrType.small)),
          ],
        ),
      ),
    );
  }
}

/// Picture and tint for what a task does.
(String, NrTint) _runIcon(String kind) {
  final k = kind.toLowerCase();
  if (k.startsWith('login')) return ('log-in', NrTint.neutral);
  if (k.contains('email') || k.contains('whatsapp')) {
    return ('mail', NrTint.people);
  }
  if (k.startsWith('hr-') || k.contains('find_')) {
    return ('user-search', NrTint.people);
  }
  if (k.startsWith('autopilot') && !k.contains('selected')) {
    return ('zap', NrTint.times);
  }
  if (k.contains('apply') || k.contains('applications')) {
    return ('briefcase', NrTint.jobs);
  }
  if (k.contains('resume')) return ('file-text', NrTint.profile);
  if (k.contains('post')) return ('newspaper', NrTint.jobs);
  if (k.contains('search') || k == 'career') return ('search', NrTint.jobs);
  return ('activity', NrTint.neutral);
}

/// One finished, waiting or running task: what ran, when, and what came of it.
Widget _runRow(BuildContext context, Map<String, dynamic> run) {
  final phase = runPhase(run);
  final (icon, tint) = switch (phase) {
    'queued' => ('clock', NrTint.neutral),
    'failed' => ('octagon-alert', NrTint.failed),
    _ => _runIcon('${run['kind'] ?? ''}'),
  };
  final notice = runNotice(run);
  final small = nrType(
    context,
    NrType.small,
    color: AppTheme.textSecondaryOf(context),
  );
  final strong = nrType(context, NrType.small, strong: true);
  final failure = phase == 'failed' ? runFailure(run) : null;
  final counts = runCounts(run);
  final ended = phase == 'finished' || phase == 'stopped';
  final practice = _runModeLabel(run) == 'Practice';
  return NrListRow(
    key: ValueKey('run-row:${run['run_id']}'),
    icon: icon,
    tint: tint,
    title: runTitle('${run['kind'] ?? ''}'),
    meta: nrTime(run['started']).isEmpty ? null : nrTime(run['started']),
    onTap: _openRun(context, run),
    lines: [
      if (failure != null) ...[
        Text.rich(
          TextSpan(
            children: [
              TextSpan(
                text: 'Failed.',
                style: strong.copyWith(color: AppTheme.errorOf(context)),
              ),
              TextSpan(
                text: '${practice ? ' Practice.' : ''} ${failure.reason}',
              ),
            ],
          ),
          style: small,
        ),
        if (failure.fix != null)
          Text(
            'See how to fix it',
            style: strong.copyWith(color: AppTheme.primaryTextOf(context)),
          ),
      ] else if (!ended) ...[
        Text(runPhaseLabel(phase), style: strong),
        Text(
          practice ? 'Practice. ${_runDescription(run)}' : _runDescription(run),
          style: small,
        ),
      ] else if (counts.isEmpty)
        Semantics(
          label: phase == 'stopped' ? null : runPhaseLabel(phase),
          child: Text(
            practice && phase == 'stopped'
                ? 'Practice. ${_runDescription(run)}'
                : _runDescription(run),
            style: small,
          ),
        )
      else
        Semantics(
          label: phase == 'stopped' ? null : runPhaseLabel(phase),
          child: Text.rich(
            key: ValueKey('run-receipt:${run['run_id']}'),
            TextSpan(
              children: [
                if (practice) const TextSpan(text: 'Practice. '),
                if (phase == 'stopped') const TextSpan(text: 'Stopped after: '),
                for (final (i, (key, n, label)) in counts.indexed) ...[
                  if (i > 0) const TextSpan(text: ', '),
                  TextSpan(
                    text: '$n $label',
                    style: switch (key) {
                      'applications_needing_review' => strong.copyWith(
                        color: AppTheme.warnOf(context),
                      ),
                      'email_failures' => strong.copyWith(
                        color: AppTheme.errorOf(context),
                      ),
                      _ => null,
                    },
                  ),
                ],
              ],
            ),
            style: small,
          ),
        ),
      if (notice.isNotEmpty)
        Text(notice, style: small.copyWith(color: AppTheme.warnOf(context))),
    ],
  );
}

/// One day of [NrActivityBars].
typedef NrActivityDay = ({String label, int applied, int emails, bool today});

/// Applications and emails per day, side by side, with the two totals as the
/// legend. Used by Activity and the progress report.
class NrActivityBars extends StatelessWidget {
  const NrActivityBars({super.key, required this.days});
  final List<NrActivityDay> days;

  static const _height = 96.0;

  @override
  Widget build(BuildContext context) {
    final applied = days.fold<int>(0, (n, d) => n + d.applied);
    final emails = days.fold<int>(0, (n, d) => n + d.emails);
    var top = 0;
    for (final d in days) {
      if (d.applied > top) top = d.applied;
      if (d.emails > top) top = d.emails;
    }
    final c = NrColors.of(context);
    Widget bar(int value, Color color) => Flexible(
      child: Container(
        constraints: const BoxConstraints(maxWidth: s16),
        height: value <= 0 ? 0 : (_height * value / top).clamp(s4, _height),
        decoration: BoxDecoration(
          color: color,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(s4)),
        ),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: _total(context, applied, 'Applied', c.button)),
            const SizedBox(width: s16),
            Expanded(child: _total(context, emails, 'Emails sent', c.barOther)),
          ],
        ),
        const SizedBox(height: s16),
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
                        // Keeps two days apart where the bars fill the width.
                        Container(
                          height: _height,
                          padding: const EdgeInsets.symmetric(horizontal: s4),
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              bar(d.applied, c.button),
                              const SizedBox(width: 2),
                              bar(d.emails, c.barOther),
                            ],
                          ),
                        ),
                        const Divider(),
                        const SizedBox(height: s8),
                        FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Text(
                            d.label,
                            maxLines: 1,
                            style: nrType(
                              context,
                              NrType.small,
                              strong: true,
                              color: d.today ? c.text : c.text2,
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
            Text('$value', style: nrType(context, NrType.title)),
            Row(
              children: [
                Container(
                  width: s8,
                  height: s8,
                  decoration: BoxDecoration(
                    color: color,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
                const SizedBox(width: s8),
                Expanded(
                  child: Text(
                    label,
                    style: nrType(
                      context,
                      NrType.small,
                      color: AppTheme.textSecondaryOf(context),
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
    final muted = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    return NrSection(
      key: const ValueKey('runs-week-chart'),
      title: 'Last 7 days',
      trailing: failed > 0
          ? NrStatusPill('$failed failed', tone: NrTone.danger)
          : null,
      child: NrCard(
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
                  const SizedBox(height: s16),
                  Text(
                    'From the $inWindow task${inWindow == 1 ? '' : 's'} in your recent history.',
                    style: muted,
                  ),
                ],
              ),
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
  final _emailsKey = GlobalKey();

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

  Future<void> _cancel(Map<String, dynamic> run) async {
    if (_busy) return;
    try {
      final stopped = await cancelTask(context, ref, {
        ...run,
        'run_id': widget.runId,
      }, onConfirmed: () => setState(() => _busy = true));
      if (stopped && mounted) {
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

  void _openJobs(bool ofThisRun) => context.go(
    ofThisRun ? '/jobs?run_id=${Uri.encodeComponent(widget.runId)}' : '/jobs',
  );

  void _showEmails() {
    final list = _emailsKey.currentContext;
    if (list == null) return;
    Scrollable.ensureVisible(
      list,
      alignment: .15,
      duration: nrMotion(context, 300),
      curve: Curves.easeOutCubic,
    );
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
    final value = ref.watch(runDetailProvider(widget.runId));
    final run = value.value;
    return Scaffold(
      body: NrPage(
        header: NrHeader(
          title: run == null ? 'Task' : runTitle('${run['kind'] ?? ''}'),
          actions: [
            // Very large words need the width; pulling down does the same.
            if (!nrVeryLargeText(context))
              NrIconButton(
                icon: 'refresh-cw',
                tooltip: 'Refresh task',
                onPressed: () =>
                    ref.invalidate(runDetailProvider(widget.runId)),
              ),
          ],
        ),
        onRefresh: () async {
          ref.invalidate(runDetailProvider(widget.runId));
          try {
            await ref.read(runDetailProvider(widget.runId).future);
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: value.when(
          skipLoadingOnRefresh: true,
          loading: () => const [NrSkeletonList(padding: EdgeInsets.zero)],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(runDetailProvider(widget.runId)),
            ),
          ],
          data: (run) => _content(context, run),
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, Map<String, dynamic> run) {
    final phase = runPhase(run);
    final active = phase == 'running' || phase == 'queued';
    final failed = phase == 'failed';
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
    final notes = _noteLines(
      _detailStrings(details['phase_notes']),
      details['email_lookup'] is Map
          ? (details['email_lookup'] as Map).cast<String, dynamic>()
          : null,
    );
    final muted = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    final attention = ref.watch(attentionProvider);
    final before = failed ? _beforeItStopped(run) : const <Widget>[];
    final lastStep = logs.lastWhere(
      (line) => line.trim().isNotEmpty,
      orElse: () => '',
    );
    final log = [
      if (failed && lastStep.isNotEmpty) ...[
        Text(
          'Last step: ${formatRunProgressLine(lastStep)}',
          style: nrType(context, NrType.small),
        ),
        const SizedBox(height: s16),
      ],
      SelectableText(widget.runId, style: muted),
      const SizedBox(height: s16),
      if (logs.isEmpty)
        Text('No log output yet.', style: muted)
      else
        SizedBox(height: 360, child: LogView(lines: logs)),
    ];
    const gap = SizedBox(height: nrBlockGap);
    return [
      if (active)
        _ActiveRun(run: run, busy: _busy, onStop: () => _cancel(run))
      else if (failed)
        _FailedRun(run)
      else
        _FinishedRun(run),
      if (runNotice(run) case final notice when notice.isNotEmpty) ...[
        gap,
        InfoNotice(attention: true, message: notice),
      ],
      if (!active && _runModeLabel(run) == 'Practice') ...[
        gap,
        const _PracticeNote(),
      ],
      if (before.isNotEmpty)
        NrSection(
          title: 'Before it stopped',
          child: NrGroup(children: before),
        ),
      // After a failure the rows above lead to the jobs already.
      if (!_isLoginRun(run) &&
          !(failed &&
              sentEmails.isEmpty &&
              (before.isNotEmpty || !hasRunJobs))) ...[
        gap,
        if (!hasRunJobs && sentEmails.isNotEmpty)
          NrButton(label: 'View emails', icon: 'mail', onPressed: _showEmails)
        else
          NrButton(
            label: 'View jobs',
            kind: active || failed || !hasRunJobs
                ? NrButtonKind.tonal
                : NrButtonKind.primary,
            icon: 'briefcase',
            onPressed: () => _openJobs(hasRunJobs),
          ),
      ],
      if (active || runNeedsReview(run))
        if (attention.hasError) ...[
          gap,
          NrPartError(
            'Could not check whether a job site is waiting for you.',
            onRetry: () => ref.invalidate(attentionProvider),
          ),
        ] else ...[
          if (attention.value?.isNotEmpty ?? false) gap,
          const AttentionBanner(),
        ],
      if (notes.isNotEmpty && !failed)
        NrSection(
          title: 'What happened',
          child: NrCard(child: _Notes(notes)),
        ),
      if (postFindings.isNotEmpty) _PostFindings(findings: postFindings),
      if (sentEmails.isNotEmpty)
        _SentEmails(key: _emailsKey, emails: sentEmails, total: emailsSent)
      else if (run['dry_run'] != true && emailsSent > 0) ...[
        gap,
        Text('Recipient details are not available for this run.', style: muted),
      ],
      if (outcomes.isNotEmpty)
        NrSection(
          title: 'Applications (${outcomes.length})',
          child: NrGroup(
            children: [
              for (final outcome in outcomes)
                _applicationRow(context, outcome, live: true),
            ],
          ),
        )
      else if (applicationItems.isNotEmpty)
        NrSection(
          title: 'Applications (${applicationItems.length})',
          child: NrGroup(
            children: [
              for (final item in applicationItems)
                _applicationRow(context, item, live: false),
            ],
          ),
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
              const SizedBox(height: s8),
              NrGroup(
                children: [
                  for (final job in discovered) _discoveredRow(context, job),
                ],
              ),
            ],
          ),
        ),
      if (_showLinkedAccountsForRun('${run['kind'] ?? ''}'))
        const _RunLinkedAccounts(),
      gap,
      NrGroup(
        children: [
          if (heldCount > 0 || heldItems.isNotEmpty)
            _heldJobs(context, heldCount, heldItems),
          if (failed)
            NrDisclosure(
              title: 'What happened',
              subtitle: 'Every step and the log',
              icon: 'file-text',
              childrenPadding: const EdgeInsets.fromLTRB(s16, s8, s16, s16),
              children: [
                if (notes.isNotEmpty) ...[
                  _Notes(notes),
                  const SizedBox(height: s16),
                ],
                ...log,
              ],
            )
          else
            NrDisclosure(
              title: 'Technical details',
              subtitle: 'Task ID and server log',
              icon: 'file-text',
              childrenPadding: const EdgeInsets.fromLTRB(s16, s8, s16, s16),
              children: log,
            ),
        ],
      ),
    ];
  }

  /// What is safe and what is not after a failed task, only from the results
  /// and counts of the server.
  List<Widget> _beforeItStopped(Map<String, dynamic> run) {
    final outcomes = runOutcomes(run);
    final counts = {for (final (key, n, _) in runCounts(run)) key: n};
    // The server shows its own states in other words: a form without an answer
    // of the site as "check_sent", a cancelled one as "skipped".
    bool isIn(Map<String, dynamic> o, Set<String> states) =>
        states.contains('${jobDisplay(o)?['state']}') ||
        states.contains('${o['state'] ?? o['status']}');
    List<Map<String, dynamic>> within(Set<String> states) => [
      for (final o in outcomes)
        if (isIn(o, states)) o,
    ];
    final unsure = within(const {
      'check_sent',
      'form_unconfirmed',
      'unconfirmed',
    });
    // Never count an unconfirmed one as applied.
    final applied = within(const {'applied', 'submitted'})
      ..removeWhere(unsure.contains);
    final waiting = within(const {'queued', 'cancelled', 'canceled'});
    final errors = within(const {'error', 'failed'});
    final needs = outcomes.where((o) {
      return !unsure.contains(o) &&
          !applied.contains(o) &&
          !waiting.contains(o) &&
          !errors.contains(o) &&
          runNeedsReview({
            'application_outcomes': [o],
          });
    }).length;
    final some = outcomes.isNotEmpty;
    final appliedCount = some
        ? applied.length
        : counts['applications_submitted'] ?? 0;
    final proven =
        applied.isNotEmpty &&
        applied.every(
          (o) =>
              o['submission_confirmed'] == true ||
              '${o['evidence'] ?? ''}'.trim().isNotEmpty,
        );
    final needCount = some ? needs : counts['applications_needing_review'] ?? 0;
    final notTried = some
        ? waiting.length
        : counts['applications_cancelled'] ?? 0;
    final site = _siteNames[_runSite(run, '')];
    final colors = NrColors.of(context);
    void open() => _openJobs(some);
    NrListRow row(
      String icon,
      Color color,
      String title, {
      String? subtitle,
      VoidCallback? onTap,
    }) => NrListRow(
      leading: NrIconTile(icon, bare: true, foreground: color),
      title: title,
      subtitle: subtitle,
      onTap: onTap,
    );
    return [
      if (appliedCount > 0)
        row(
          proven ? 'circle-check' : 'briefcase',
          proven ? colors.confirmed : colors.text2,
          '$appliedCount applied',
          subtitle: proven
              ? 'The site confirmed them'
              : 'Open Jobs to see each one',
          onTap: open,
        ),
      if (counts['emails_sent'] case final n?)
        row('mail', colors.text2, '$n ${n == 1 ? 'email' : 'emails'} sent'),
      if (unsure.isNotEmpty)
        row(
          'circle-alert',
          colors.needsYouText,
          '${unsure.length} not confirmed',
          subtitle: 'Check on ${site ?? 'the site'} before you try it again',
          onTap: open,
        ),
      if (needCount > 0)
        row(
          'circle-alert',
          colors.needsYouText,
          '$needCount ${needCount == 1 ? 'needs' : 'need'} you',
          subtitle: 'Open Jobs to answer or check',
          onTap: open,
        ),
      if (errors.isNotEmpty)
        row(
          'octagon-alert',
          colors.failed,
          '${errors.length} failed',
          subtitle: 'The reason is under each one',
          onTap: open,
        ),
      if (counts['email_failures'] case final n?)
        row(
          'octagon-alert',
          colors.failed,
          '$n ${n == 1 ? 'email' : 'emails'} failed',
        ),
      if (notTried > 0)
        row(
          'clock',
          colors.text2,
          '$notTried not tried',
          subtitle: 'Still in Jobs, To apply',
          onTap: open,
        ),
    ];
  }
}

/// The task while it waits or runs, with its last step and Stop.
class _ActiveRun extends StatelessWidget {
  const _ActiveRun({
    required this.run,
    required this.busy,
    required this.onStop,
  });
  final Map<String, dynamic> run;
  final bool busy;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final phase = runPhase(run);
    final running = phase == 'running';
    final progress = running ? runProgress(run) : null;
    final counts = runCounts(run);
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    final where = _runWhere(run, named: false);
    final meta = [
      if (where.isNotEmpty) where,
      if (runOriginLabel(run) case final from when from.isNotEmpty)
        // One sentence: "Since 9:41 AM, started by you".
        where.isEmpty ? from : from.replaceFirst('Started', 'started'),
      if (_runModeLabel(run) case final mode? when mode != 'Practice') mode,
    ].join(', ');
    return NrCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            (running ? _runHeadline(run) : null) ?? runPhaseLabel(phase),
            style: nrType(context, NrType.display),
          ),
          if (counts.isNotEmpty) ...[
            const SizedBox(height: s8),
            _CountsLine(counts),
          ],
          if (meta.isNotEmpty) ...[
            const SizedBox(height: s8),
            Text(meta, style: small),
          ],
          if (progress != null) ...[
            const SizedBox(height: s16),
            NrProgressBar(value: progress),
          ] else if (running && !MediaQuery.disableAnimationsOf(context)) ...[
            const SizedBox(height: s16),
            LinearProgressIndicator(
              minHeight: s8,
              color: AppTheme.primaryOf(context),
              backgroundColor: AppTheme.softOf(context),
              borderRadius: BorderRadius.circular(s4),
            ),
          ],
          const SizedBox(height: s8),
          Text(
            running ? _runNow(run) : _runDescription(run, detail: true),
            style: nrType(context, NrType.small),
          ),
          const SizedBox(height: s16),
          NrButton(
            label: 'Stop task',
            kind: NrButtonKind.outlined,
            busy: busy,
            onPressed: onStop,
          ),
        ],
      ),
    );
  }
}

/// "3 applied, 1 needs you", with what needs the owner picked out.
class _CountsLine extends StatelessWidget {
  const _CountsLine(this.counts);
  final List<(String, int, String)> counts;

  @override
  Widget build(BuildContext context) => Text.rich(
    TextSpan(
      children: [
        for (final (i, (key, n, label)) in counts.indexed) ...[
          if (i > 0) const TextSpan(text: ', '),
          TextSpan(
            text: '$n $label',
            style: key == 'applications_needing_review'
                ? nrType(
                    context,
                    NrType.text,
                    strong: true,
                    color: AppTheme.warnOf(context),
                  )
                : null,
          ),
        ],
      ],
    ),
    style: nrType(context, NrType.text),
  );
}

/// "1 hr 13 min", or null when the start or the end is not known.
String? _runTook(Map<String, dynamic> run) {
  final started = nrParseDate(run['started']);
  final finished = nrParseDate(run['finished']);
  if (started == null || finished == null) return null;
  final took = finished.difference(started);
  if (took.isNegative) return null;
  if (took.inMinutes < 1) return 'under a minute';
  if (took.inMinutes < 60) return '${took.inMinutes} min';
  return '${took.inHours} hr ${took.inMinutes % 60} min';
}

/// A failed task: why, when, and the one button that helps.
class _FailedRun extends StatelessWidget {
  const _FailedRun(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) {
    final colors = NrColors.of(context);
    final (:reason, :fix) = runFailure(run);
    final at = formatRunTime(run['finished'] ?? run['started']);
    final from = runOriginLabel(run);
    return NrCard(
      color: colors.failedSoft,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              LucideIcon('octagon-alert', size: s24, color: colors.failed),
              const SizedBox(width: s8),
              Expanded(
                child: Text(
                  'Failed',
                  style: nrType(context, NrType.display, color: colors.failed),
                ),
              ),
            ],
          ),
          if (at.isNotEmpty || from.isNotEmpty) ...[
            const SizedBox(height: s8),
            Text(
              [at, from].where((s) => s.isNotEmpty).join('. '),
              style: nrType(context, NrType.small),
            ),
          ],
          const SizedBox(height: s8),
          Text(reason, style: nrType(context, NrType.text)),
          if (fix != null) ...[
            const SizedBox(height: s16),
            NrButton(
              label: fix.label,
              onPressed: () =>
                  fix.route.startsWith('/search') || fix.route == '/jobs'
                  ? context.go(fix.route)
                  : context.push(fix.route, extra: fix.extra),
            ),
          ],
        ],
      ),
    );
  }
}

/// A task that ended by itself or was stopped, with its confirmed counts.
class _FinishedRun extends StatelessWidget {
  const _FinishedRun(this.run);
  final Map<String, dynamic> run;

  @override
  Widget build(BuildContext context) {
    final mode = _runModeLabel(run);
    final at = nrParseDate(run['started']) ?? nrParseDate(run['finished']);
    final day = nrDay(at);
    final when = at == null
        ? ''
        : const {'Today', 'Yesterday'}.contains(day)
        ? '${day.toLowerCase()} ${nrTime(at)}'
        : '$day, ${nrTime(at)}';
    final counts = runCounts(run);
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    final from = runOriginLabel(run);
    return NrCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            [
              runPhaseLabel(runPhase(run)),
              if (when.isNotEmpty) when,
              ?_runTook(run),
            ].join(', '),
            style: nrType(context, NrType.text, strong: true),
          ),
          if (mode != null) Text(mode, style: small),
          if (from.isNotEmpty) Text(from, style: small),
          const SizedBox(height: s8),
          Text(
            _runDescription(run, detail: true),
            style: nrType(context, NrType.small),
          ),
          if (counts.isNotEmpty) ...[
            const SizedBox(height: s16),
            _RunFigures(counts),
          ],
        ],
      ),
    );
  }
}

/// The run's counts, up to three beside each other.
class _RunFigures extends StatelessWidget {
  const _RunFigures(this.counts);
  final List<(String, int, String)> counts;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final columns = counts.length < 3 || nrLargeText(context) ? 2 : 3;
      final width = (box.maxWidth - s16 * (columns - 1)) / columns;
      return Wrap(
        spacing: s16,
        runSpacing: s16,
        children: [
          for (final (key, n, label) in counts)
            SizedBox(
              width: width.floorToDouble(),
              child: NrStatFigure(
                value: n,
                label: label,
                color: switch (key) {
                  'applications_needing_review' => AppTheme.warnOf(context),
                  'email_failures' => AppTheme.errorOf(context),
                  _ => null,
                },
              ),
            ),
        ],
      );
    },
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
List<String> _noteLines(List<String> notes, Map<String, dynamic>? lookup) {
  if (notes.isEmpty) return const [];
  final showLookup =
      lookup != null && !notes.any((n) => n.startsWith('Email:'));
  final lookupText = [
    for (final e in const {
      'lookups': 'lookups',
      'no_contact': 'no verified contact',
      'deferred': 'deferred',
    }.entries)
      if (lookup?[e.key] is int && (lookup![e.key] as int) > 0)
        '${lookup[e.key]} ${e.value}',
  ].join(', ');
  return [
    ...notes,
    if (showLookup && lookupText.isNotEmpty) 'Email: $lookupText',
  ];
}

class _Notes extends StatelessWidget {
  const _Notes(this.lines);
  final List<String> lines;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final (i, line) in lines.indexed) ...[
        if (i > 0) const SizedBox(height: s8),
        Text(line, style: nrType(context, NrType.text)),
      ],
    ],
  );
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
    'running' => ('Applying now', NrTone.info),
    'emailed' => ('Emailed HR', NrTone.success),
    'form_unconfirmed' => ('Check if sent', NrTone.needsYou),
    'closed' => ('Job closed', NrTone.neutral),
    'cancelled' => ('Cancelled', NrTone.neutral),
    'failed' => ('Failed', NrTone.danger),
    'dry_run' => ('Practice, not sent', NrTone.neutral),
    'queued' || 'email_queued' => ('Waiting', NrTone.info),
    'needs_review' => ('Needs you', NrTone.needsYou),
    'no_link' => ('No link', NrTone.neutral),
    _ => null,
  };

  @override
  Widget build(BuildContext context) => NrSection(
    key: const ValueKey('post-findings-card'),
    title: 'Matched posts (${findings.length})',
    child: NrGroup(children: [for (final f in findings) _finding(context, f)]),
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
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    return Padding(
      padding: const EdgeInsets.all(s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            role.isEmpty ? 'Hiring post' : role,
            style: nrType(context, NrType.text, strong: true),
          ),
          if (who.isNotEmpty || where.isNotEmpty)
            Text(
              [who, where].where((p) => p.isNotEmpty).join(', '),
              style: small,
            ),
          if (channel.isNotEmpty) Text(channel, style: small),
          if (status != null) NrStatusPill(status.$1, tone: status.$2),
          if (reason.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: s4),
              child: Text(reason, style: nrType(context, NrType.small)),
            ),
          if (s('email_status') == 'not_sent')
            Text('Email delivery was not confirmed.', style: small),
          if (s('email_status') == 'sent' && s('apply_status') != 'emailed')
            Text('HR email sent', style: small),
          for (final e in emails)
            Padding(
              padding: const EdgeInsets.only(top: s8),
              child: SelectableText(e, style: small),
            ),
          for (final l in links)
            Semantics(
              link: true,
              child: InkWell(
                borderRadius: BorderRadius.circular(AppTheme.radiusTile),
                onTap: () => openJobPosting(context, l),
                child: Container(
                  constraints: const BoxConstraints(minHeight: s48),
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
              padding: const EdgeInsets.only(top: s8),
              child: NrButton(
                label: 'View application progress',
                kind: NrButtonKind.tonal,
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
  const _SentEmails({super.key, required this.emails, required this.total});

  final List<Map<String, dynamic>> emails;

  /// What the server counted. The list can be shorter.
  final int total;

  @override
  Widget build(BuildContext context) {
    final some = total > emails.length;
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    return NrSection(
      title: some ? 'Emails sent' : 'Emails sent (${emails.length})',
      trailing: some
          ? Text('Showing ${emails.length} of $total', style: small)
          : null,
      child: NrGroup(
        children: [
          for (final e in emails)
            NrListRow(
              leading: NrMonogram(
                '${e['company'] ?? ''}'.isEmpty
                    ? '${e['to_email'] ?? ''}'
                    : '${e['company']}',
              ),
              title: '${e['company'] ?? ''}'.isEmpty
                  ? '${e['title'] ?? ''}'.isEmpty
                        ? 'Email'
                        : '${e['title']}'
                  : '${e['company']}',
              lines: [
                SelectableText('${e['to_email'] ?? ''}', style: small),
                if ('${e['title'] ?? ''}'.isNotEmpty &&
                    '${e['company'] ?? ''}'.isNotEmpty)
                  Text('${e['title']}', style: small),
                if ('${e['subject'] ?? ''}'.isNotEmpty)
                  Text(
                    '${e['subject']}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: small,
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

/// The state word of an application, the same as in Jobs.
String _applicationState(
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

/// One application of the run. Opens the job, where its actions are. [live] is
/// a result per application, otherwise an entry of the saved summary.
Widget _applicationRow(
  BuildContext context,
  Map<String, dynamic> item, {
  required bool live,
}) {
  String s(String key) => '${item[key] ?? ''}'.trim();
  final String status;
  var failed = false;
  if (live) {
    final raw = '${item['status'] ?? item['state'] ?? 'unknown'}';
    final code = '${item['reason_code'] ?? ''}';
    final missing = item['missing_questions'] as List? ?? const [];
    final needsAnswer =
        item['needs_answer'] == true ||
        missing.isNotEmpty ||
        const {
          'ats_unanswered',
          'input_required',
          'naukri_question',
          'answer_pending',
        }.contains(code);
    // B46: the backend's state, the same words as Jobs.
    status = _applicationState(
      item,
      needsAnswer
          ? 'requires_input'
          : (raw == 'unresolved' ? 'needs_review' : raw),
      answerable: missing.isNotEmpty,
    );
    failed = !needsAnswer && item['state'] == 'error';
  } else {
    final raw = s('status').isNotEmpty ? s('status') : s('state');
    status = raw.isEmpty
        ? ''
        : _applicationState(item, raw == 'unresolved' ? 'needs_review' : raw);
  }
  final reason = s('reason').isNotEmpty ? s('reason') : s('message');
  final title = s('title').isEmpty
      ? 'Application ${s('job_id')}'.trim()
      : s('title');
  final company = s('company');
  final platform = s('platform');
  final small = nrType(
    context,
    NrType.small,
    color: AppTheme.textSecondaryOf(context),
  );
  return NrListRow(
    leading: NrMonogram(company.isEmpty ? title : company),
    title: title,
    subtitle: [
      if (company.isNotEmpty) company,
      if (platform.isNotEmpty) siteWord(friendlyPlatformName(platform)),
    ].join(', '),
    onTap: () => showJobDetails(context, _runJobMap(item)),
    lines: [
      if (status.isNotEmpty) StatusChip(status),
      if (failed && status != 'error') const StatusChip('error'),
      if (reason.isNotEmpty) Text(reason, style: small),
      if (s('evidence').isNotEmpty)
        Text('Confirmation: ${s('evidence')}', style: small),
    ],
  );
}

Widget _discoveredRow(BuildContext context, Map<String, dynamic> job) {
  final title = '${job['title'] ?? 'Untitled role'}';
  final company = '${job['company'] ?? ''}';
  final skipped = job['status'] == 'skip';
  final score = job['score'];
  return NrListRow(
    leading: NrMonogram(company.isEmpty ? title : company),
    title: title,
    subtitle: [
      if (company.isNotEmpty) company,
      if ('${job['location'] ?? ''}'.isNotEmpty) '${job['location']}',
      if (jobSource(job) case final from when from.isNotEmpty) siteWord(from),
    ].join(', '),
    onTap: () => showJobDetails(context, _runJobMap(job)),
    lines: [
      if (skipped) const StatusChip('skip'),
      if (skipped && '${job['reason'] ?? ''}'.isNotEmpty)
        Text(
          '${job['reason']}',
          style: nrType(
            context,
            NrType.small,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
    ],
    trailing: score is num
        ? Text(
            '${score.round()}%',
            semanticsLabel: '${score.round()}% match',
            style: nrType(
              context,
              NrType.title,
              color: skipped
                  ? AppTheme.textSecondaryOf(context)
                  : AppTheme.primaryTextOf(context),
            ),
          )
        : null,
  );
}

NrDisclosure _heldJobs(
  BuildContext context,
  int count,
  List<Map<String, dynamic>> jobs,
) => NrDisclosure(
  title: 'Held jobs ($count)',
  subtitle: 'Paused until the reason is fixed',
  icon: 'circle-pause',
  childrenPadding: const EdgeInsets.only(bottom: s8),
  children: [
    for (final j in jobs)
      NrListRow(
        title: '${j['title'] ?? ''}'.isEmpty
            ? 'Job ${j['job_id'] ?? ''}'
            : '${j['title']}',
        subtitle: [
          [
            if ('${j['company'] ?? ''}'.isNotEmpty) '${j['company']}',
            if ('${j['platform'] ?? ''}'.isNotEmpty)
              siteWord(friendlyPlatformName('${j['platform']}')),
          ].join(', '),
          '${j['reason'] ?? ''}',
        ].where((line) => line.isNotEmpty).join('\n'),
        onTap: () => showJobDetails(context, _runJobMap(j)),
      ),
    if (count > jobs.length)
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
        child: Text(
          jobs.isEmpty
              ? 'The list was too long to send. Open Jobs to see them.'
              : 'Showing ${jobs.length} of $count',
          style: nrType(
            context,
            NrType.small,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
      ),
  ],
);

/// Under a finished practice run: says nothing was sent and, while the saved
/// profile keeps automatic runs in practice, links to the switch that changes
/// it.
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
    return InfoNotice(
      message: 'Practice mode: nothing was sent to employers.',
      action: practiceDefault
          ? TextButton(
              onPressed: () => context.push('/settings/profile'),
              child: const Text('Turn on sending'),
            )
          : null,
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
          for (final MapEntry(key: id, value: name) in _siteNames.entries)
            NrListRow(
              title: name,
              icon: 'globe',
              subtitle: id == 'naukri' ? 'Phone apply' : null,
              lines: [LinkState(sessions[id] == true)],
              onTap: sessions[id] == true
                  ? null
                  : () => context.push(
                      '/tools/login_platform',
                      extra: {'platform': id},
                    ),
            ),
        ],
      ),
    );
  }
}
