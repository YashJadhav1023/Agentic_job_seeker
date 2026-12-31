import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/conversion.dart';
import '../widgets/decision_widgets.dart';
import '../widgets/job_widgets.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart';
import 'tool_run_screen.dart' show requireClientFrom;

class JobsScreen extends StatelessWidget {
  const JobsScreen({
    super.key,
    this.reviewOnly = false,
    this.initialStage,
    this.initialJobId,
    this.initialTaskId,
    this.initialRunId,
  });
  final bool reviewOnly;
  final String? initialStage;
  final int? initialJobId;
  final int? initialTaskId;
  final String? initialRunId;

  @override
  Widget build(BuildContext context) => ScaffoldMessenger(
    child: _JobsView(
      reviewOnly: reviewOnly,
      initialStage: initialStage,
      initialJobId: initialJobId,
      initialTaskId: initialTaskId,
      initialRunId: initialRunId,
    ),
  );
}

class _JobsView extends ConsumerStatefulWidget {
  const _JobsView({
    required this.reviewOnly,
    this.initialStage,
    this.initialJobId,
    this.initialTaskId,
    this.initialRunId,
  });
  final bool reviewOnly;
  final String? initialStage;
  final int? initialJobId;
  final int? initialTaskId;
  final String? initialRunId;

  @override
  ConsumerState<_JobsView> createState() => _JobsViewState();
}

class _JobsViewState extends ConsumerState<_JobsView> {
  final _search = TextEditingController();
  String? _status = jobsToApplyGroup;
  String? _runId;
  String _sort = 'newest';
  int _offset = 0;
  bool _busy = false;
  String? _handledInitialJobKey;
  final _selected = <int, Map<String, dynamic>>{};
  final _requested = <int, String>{};
  List<String> _lastRuns = const [];
  final Map<String, int> _lastStageTotals = {};
  final Set<String> _collapsedReviewGroups = {};
  final Map<String, int> _reviewGroupLimits = {};
  bool _hideLowFit = false;

  /// Needs Review chosen as a stage inside the Jobs tab (the /review route
  /// keeps [_JobsView.reviewOnly]).
  bool _reviewStage = false;
  bool get _reviewOnly => widget.reviewOnly || _reviewStage;

  final _scroll = ScrollController();

  /// The field under the header. It also stays while it has text.
  bool _searchOpen = false;
  bool get _searching => _searchOpen || _search.text.isNotEmpty;

  /// Set by "Select several" or a long press.
  bool _picking = false;
  bool get _selecting => _picking || _selected.isNotEmpty;

  void _leaveSelection() => setState(_clearSelection);

  void _clearSelection() {
    _picking = false;
    _selected.clear();
  }

  void _reload(JobFilter filter) {
    if (_reviewOnly) {
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
    } else {
      ref.invalidate(jobsProvider(filter));
    }
    if (!widget.reviewOnly) ref.invalidate(jobsProvider);
  }

  /// Server total for one stage (list_jobs `total`), keeping the last known count while re-sorting.
  int? _stageTotal(String key, JobFilter filter) {
    final cacheKey = '${_runId ?? ''}|$key';
    final total = ref.watch(jobsProvider(filter)).value?['total'];
    if (total is num) {
      final n = total.toInt();
      _lastStageTotals[cacheKey] = n;
      return n;
    }
    return _lastStageTotals[cacheKey];
  }

  int? _reviewTotal() {
    final count = reviewNeedsCount(ref.watch(reviewProvider).value);
    if (count != null) {
      _lastStageTotals['review'] = count;
      return count;
    }
    return _lastStageTotals['review'];
  }

  static const _stages = <(String, String, String?)>[
    ('to_apply', 'To apply', jobsToApplyGroup),
    ('review', 'Need you', null),
    ('applied', 'Applied', jobsAppliedGroup),
    ('skipped', 'Skipped', jobsArchivedGroup),
  ];

  String get _stage => _reviewStage
      ? 'review'
      : _stages.firstWhere((s) => s.$1 != 'review' && s.$3 == _status).$1;

  Map<String, int?> _stageCounts() => {
    for (final (key, _, status) in _stages)
      key: key == 'review'
          ? _reviewTotal()
          : _stageTotal(
              key,
              JobFilter(status: status, runId: _runId, sort: _sort),
            ),
  };

  /// Every group is known to be empty: nothing to choose between and nothing to
  /// search. False while a number is missing or the server was not reached.
  bool _nothingAnywhere(
    Map<String, int?> counts,
    AsyncValue<Map<String, dynamic>> result,
  ) {
    final review = ref.watch(reviewProvider).value;
    final waiting = review?['counts'];
    return (_runId ?? '').isEmpty &&
        result.hasValue &&
        !result.hasError &&
        _listIsEmpty(result.value) &&
        counts.values.every((n) => n == 0) &&
        // The list can be shorter than its own numbers, or not be there.
        review?['items'] is List &&
        !(waiting is Map && waiting.values.any((n) => n is num && n > 0));
  }

  Widget _stageTabs(Map<String, int?> counts) => NrTabs<String>(
    key: const ValueKey('jobs-pipeline-pills'),
    numbers: true,
    items: [
      for (final (key, label, _) in _stages)
        NrChipItem(
          key,
          label,
          count: counts[key],
          needsYou: key == 'review',
          key: ValueKey('jobs-stage:$key'),
        ),
    ],
    selected: _stage,
    onSelected: (picked) {
      if (_busy) return;
      _filterChanged(() {
        _reviewStage = picked == 'review';
        _status = _stages.firstWhere((s) => s.$1 == picked).$3;
      });
    },
  );

  /// "12 to apply", for the header once the tabs have scrolled away.
  String _stageLine(Map<String, int?> counts) {
    final count = counts[_stage];
    final name = _stages.firstWhere((s) => s.$1 == _stage).$2;
    if (count == null) return name;
    return _stage == 'review' && count == 1
        ? '1 needs you'
        : '$count ${name.toLowerCase()}';
  }

  Widget _sortMenu() {
    const labels = {'newest': 'Newest', 'score': 'Best match'};
    final link = NrColors.of(context).link;
    return PopupMenuButton<String>(
      key: const ValueKey('jobs-sort-toggle'),
      enabled: !_busy,
      tooltip: 'Sort jobs',
      initialValue: _sort,
      position: PopupMenuPosition.under,
      onSelected: (value) => _filterChanged(() => _sort = value),
      itemBuilder: (context) => [
        for (final entry in labels.entries)
          PopupMenuItem(value: entry.key, child: Text(entry.value)),
      ],
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: s48, minWidth: s48),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(
                labels[_sort]!,
                style: nrType(context, NrType.text, strong: true, color: link),
              ),
            ),
            const SizedBox(width: s4),
            LucideIcon('chevron-down', size: s16, color: link),
          ],
        ),
      ),
    );
  }

  Widget _moreMenu(JobFilter filter, int lowMatches) => PopupMenuButton<String>(
    key: const ValueKey('jobs-more'),
    tooltip: 'More',
    position: PopupMenuPosition.under,
    icon: LucideIcon(
      'ellipsis-vertical',
      size: s24,
      color: NrColors.of(context).text,
    ),
    onSelected: (value) {
      switch (value) {
        case 'refresh':
          _reload(filter);
        case 'find':
          context.go('/search');
        case 'low':
          setState(() {
            _hideLowFit = !_hideLowFit;
            _reconcileCurrentSelection();
          });
      }
    },
    itemBuilder: (context) => [
      const PopupMenuItem(value: 'refresh', child: Text('Refresh')),
      const PopupMenuItem(value: 'find', child: Text('Find jobs')),
      if (lowMatches > 0)
        CheckedPopupMenuItem(
          key: const ValueKey('review-hide-low-fit'),
          value: 'low',
          checked: _hideLowFit,
          child: Text('Hide low matches ($lowMatches)'),
        ),
    ],
  );

  /// Two links on one line above the list, one under the other when they do
  /// not fit and always with very large text, so that shorter words in select
  /// mode do not move the list.
  Widget _line(Widget start, Widget? end) => ConstrainedBox(
    constraints: const BoxConstraints(minHeight: s48),
    child: Align(
      alignment: Alignment.centerLeft,
      heightFactor: 1,
      child: SizedBox(
        width: double.infinity,
        child: nrVeryLargeText(context)
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [start, ?end],
              )
            : OverflowBar(
                alignment: MainAxisAlignment.spaceBetween,
                spacing: s16,
                children: [start, ?end],
              ),
      ),
    ),
  );

  /// Keeps the list where it is while Cancel stands only in the header.
  Widget? get _cancelRoom =>
      nrVeryLargeText(context) ? const SizedBox(height: s48) : null;

  Widget _quiet(String text, {Key? key}) => Text(
    text,
    key: key,
    style: nrType(context, NrType.small, color: NrColors.of(context).text2),
  );

  JobFilter get _filter => JobFilter(
    status: _status,
    offset: _offset,
    needsReview: widget.reviewOnly,
    activeOnly: false,
    runId: _runId,
    sort: _sort,
  );

  @override
  void initState() {
    super.initState();
    _runId = widget.initialRunId;
    if (widget.initialStage == 'review' || widget.initialStage == 'failed') {
      _reviewStage = true;
      _status = null;
    } else if (widget.initialStage == 'applied') {
      _status = jobsAppliedGroup;
      _reviewStage = false;
    } else if (widget.initialStage == 'skipped') {
      _status = jobsArchivedGroup;
      _reviewStage = false;
    } else {
      _status = jobsToApplyGroup;
      _reviewStage = false;
    }
    if (_reviewOnly && widget.initialJobId != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _openInitialJobIfNeeded();
      });
    }
  }

  @override
  void didUpdateWidget(covariant _JobsView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialJobId != widget.initialJobId ||
        oldWidget.initialTaskId != widget.initialTaskId ||
        oldWidget.reviewOnly != widget.reviewOnly ||
        oldWidget.initialStage != widget.initialStage) {
      _handledInitialJobKey = null;
    }
    if (oldWidget.initialStage != widget.initialStage) {
      _reviewStage =
          widget.initialStage == 'review' || widget.initialStage == 'failed';
      _offset = 0;
      _clearSelection();
      if (_reviewStage) {
        _status = null;
      } else if (widget.initialStage == 'applied') {
        _status = jobsAppliedGroup;
      } else if (widget.initialStage == 'skipped') {
        _status = jobsArchivedGroup;
      } else {
        _status = jobsToApplyGroup;
      }
    }
    if (oldWidget.initialRunId != widget.initialRunId) {
      _runId = widget.initialRunId;
      // A run link shows that run's jobs, not the (unfiltered) review inbox.
      if (widget.initialStage != 'review' && widget.initialStage != 'failed') {
        _reviewStage = false;
      }
      _offset = 0;
      _clearSelection();
    }
    if (_reviewOnly && widget.initialJobId != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _openInitialJobIfNeeded();
      });
    }
  }

  @override
  void dispose() {
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _filterChanged(VoidCallback change) => setState(() {
    change();
    _offset = 0;
    _clearSelection();
  });

  void _searchChanged([VoidCallback? change]) => setState(() {
    change?.call();
    _reconcileCurrentSelection();
  });

  Map<int, Map<String, dynamic>>? _eligibleVisibleMap() {
    final data = _reviewOnly
        ? ref.read(reviewProvider).value
        : ref.read(jobsProvider(_filter)).value;
    if (data == null) return null;
    final visible = _reviewOnly
        ? _visibleReviewJobs(
            (data['items'] as List? ?? const [])
                .whereType<Map>()
                .map((j) => j.cast<String, dynamic>())
                .toList(),
          )
        : _visibleJobs(
            (data['jobs'] as List? ?? const [])
                .whereType<Map>()
                .map((j) => _withPending(j.cast<String, dynamic>()))
                .toList(),
          );
    return {
      for (final job in visible)
        if (canSelectJob(job) && jobId(job) != null) jobId(job)!: job,
    };
  }

  List<Map<String, dynamic>> _intersectVisibleEligible(
    List<Map<String, dynamic>> jobs,
  ) {
    final eligible = _eligibleVisibleMap();
    if (eligible == null) return jobs;
    return [
      for (final job in jobs)
        if (jobId(job) != null && eligible.containsKey(jobId(job)))
          eligible[jobId(job)!]!,
    ];
  }

  Future<void> _review(List<Map<String, dynamic>> jobs) async {
    var targetJobs = _intersectVisibleEligible(jobs);
    var ids = targetJobs.map(jobId).whereType<int>().toList();
    if (_busy || ids.isEmpty || exceedsSelectionLimit(context, ids)) return;
    setState(() {
      _reconcileCurrentSelection();
      _busy = true;
    });
    try {
      final preview = await reviewApplications(context, targetJobs);
      if (!mounted || preview == null) return;
      targetJobs = _intersectVisibleEligible(targetJobs);
      ids = targetJobs.map(jobId).whereType<int>().toList();
      if (ids.isEmpty) return;
      final result = await requireClientFrom(ref)
          .call('apply_to_jobs', {'job_ids': ids, 'dry_run': preview});
      if (!mounted) return;
      final hasRun = result.runId != null || result.runIds.isNotEmpty;
      final launch = ApplicationLaunch.fromResult(
        result.result,
        ids,
        failed: result.isError || !hasRun,
      );
      if ((result.isError && launch.skipped.isEmpty) ||
          (!hasRun && launch.skipped.isEmpty)) {
        throw ApiException(
          result.error ?? 'The application task could not be started.',
        );
      }
      setState(() {
        if (launch.acceptedIds.isNotEmpty && launch.runIds.isNotEmpty) {
          _lastRuns = launch.runIds;
          for (final id in launch.acceptedIds) {
            final jobRunId = launch.runIdFor(id);
            if (jobRunId != null && jobRunId.isNotEmpty) {
              _requested[id] = jobRunId;
            }
          }
        }
        _selected.removeWhere((id, _) => launch.acceptedIds.contains(id));
        if (_selected.isEmpty) _picking = false;
      });
      ref.invalidate(jobsProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      showApplicationLaunchFeedback(
        context,
        launch,
        targetJobs,
        preview: preview,
        runId: result.runId,
      );
    } catch (error) {
      if (mounted) {
        // It may have been done: show what the server has now.
        ref.invalidate(jobsProvider);
        ref.invalidate(runsProvider);
        showLaunchError(context, error);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Map<String, dynamic> _withPending(Map<String, dynamic> job) {
    final run = _requested[jobId(job)];
    if (run == null ||
        jobText(job, 'application_state').isNotEmpty ||
        const {
          'applied',
          'form_unconfirmed',
          'form_submitted',
        }.contains(jobState(job))) {
      return job;
    }
    return {...job, 'application_state': 'queued', 'active_run_id': run};
  }

  bool _isReviewActionEligible(String action, List<Map<String, dynamic>> jobs) {
    if (jobs.isEmpty) return false;
    if (action == 'retry') return canRetryReviewSelection(jobs);
    if (action == 'not_applied') return canMarkNotSentSelection(jobs);
    return true;
  }

  Future<void> _runReviewAction(
    String action, {
    bool askPreview = false,
  }) async {
    setState(_reconcileCurrentSelection);
    var jobs = _selected.values.toList();
    var ids = jobs.map(jobId).whereType<int>().toList();
    if (_busy ||
        !_isReviewActionEligible(action, jobs) ||
        exceedsSelectionLimit(context, ids)) {
      return;
    }
    bool? preview;
    Map<String, int>? attempts;
    if (action == 'not_applied') {
      attempts = await confirmNotSent(context, jobs);
      if (!mounted || attempts == null) return;
    }
    if (askPreview) {
      preview = await reviewApplications(context, jobs);
      if (!mounted || preview == null) return;
      setState(_reconcileCurrentSelection);
      jobs = _selected.values.toList();
      ids = jobs.map(jobId).whereType<int>().toList();
      if (!_isReviewActionEligible(action, jobs)) return;
    }
    setState(() => _busy = true);
    try {
      final result = await requireClientFrom(ref)
          .reviewAction(action, ids, dryRun: preview, taskIds: attempts);
      if (!mounted) return;
      final launch = ApplicationLaunch.fromResult(result, ids);
      setState(() {
        if (action == 'retry' &&
            launch.acceptedIds.isNotEmpty &&
            launch.runIds.isNotEmpty) {
          _lastRuns = launch.runIds;
          for (final id in launch.acceptedIds) {
            final jobRunId = launch.runIdFor(id);
            if (jobRunId != null && jobRunId.isNotEmpty) {
              _requested[id] = jobRunId;
            }
          }
        }
        _clearSelection();
      });
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      ref.invalidate(jobsProvider);
      showReviewActionFeedback(context, result, action: action);
    } catch (error) {
      if (mounted) {
        ref.invalidate(reviewProvider);
        ref.invalidate(jobsProvider);
        ref.invalidate(runsProvider);
        showLaunchError(context, error);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  List<Map<String, dynamic>> _visibleJobs(List<Map<String, dynamic>> all) {
    final query = _search.text.trim().toLowerCase();
    return all
        .where(
          (job) =>
              query.isEmpty ||
              [
                'title',
                'company',
                'location',
              ].any((key) => jobText(job, key).toLowerCase().contains(query)) ||
              (job['matched'] as List? ?? const [])
                  .join(' ')
                  .toLowerCase()
                  .contains(query),
        )
        .toList();
  }

  String _reviewNeedKey(Map<String, dynamic> item) =>
      naukriPhoneUrl(item) != null
      ? 'naukri_phone'
      : indeedPhoneUrl(item) != null
      ? 'indeed_phone'
      : jobText(item, 'need') == 'answer' && editableQuestions(item).isEmpty
      ? 'company_site'
      : jobText(item, 'need', 'error');

  List<Map<String, dynamic>> _visibleReviewJobs(
    List<Map<String, dynamic>> items,
  ) {
    final query = _search.text.trim().toLowerCase();
    return items.where((job) {
      if (_hideLowFit) {
        final score = job['score'];
        if (score is num && score < 50) return false;
      }
      return query.isEmpty ||
          [
            'title',
            'company',
            'reason',
            'detail',
            'platform',
            'location',
          ].any((key) => jobText(job, key).toLowerCase().contains(query));
    }).toList();
  }

  void _reconcileCurrentSelection() {
    final selectable = _eligibleVisibleMap();
    if (selectable == null) return;
    _reconcileSelectableMap(selectable);
  }

  void _reconcileSelectableMap(Map<int, Map<String, dynamic>> selectable) {
    final had = _selected.isNotEmpty;
    // A refreshed attempt requires a new selection before resolving its hold.
    _selected.removeWhere(
      (id, old) =>
          !selectable.containsKey(id) ||
          (old['need'] == 'check_sent' &&
              old['task_id'] != selectable[id]?['task_id']),
    );
    for (final id in _selected.keys.toList()) {
      _selected[id] = selectable[id]!;
    }
    // The jobs he chose are gone from the page: select mode ends with them.
    if (had && _selected.isEmpty) _picking = false;
  }

  void _reconcileSelectionWith(List<Map<String, dynamic>> visible) {
    _reconcileSelectableMap({
      for (final job in visible)
        if (canSelectJob(job) && jobId(job) != null) jobId(job)!: job,
    });
  }

  void _reconcileJobsSelection(Map<String, dynamic> data) {
    final all = (data['jobs'] as List? ?? const [])
        .whereType<Map>()
        .map((j) => _withPending(j.cast<String, dynamic>()))
        .toList();
    _reconcileSelectionWith(_visibleJobs(all));
  }

  void _reconcileReviewSelection(Map<String, dynamic> data) {
    final items = (data['items'] as List? ?? const [])
        .whereType<Map>()
        .map((j) => j.cast<String, dynamic>())
        .toList();
    _reconcileSelectionWith(_visibleReviewJobs(items));
  }

  static bool _listIsEmpty(Map<String, dynamic>? data) =>
      (data?['items'] as List? ?? data?['jobs'] as List? ?? const []).isEmpty;

  static List<Map<String, dynamic>> _items(Map<String, dynamic> data) =>
      (data['items'] as List? ?? const [])
          .whereType<Map>()
          .map((j) => j.cast<String, dynamic>())
          .toList();

  /// Jobs under 50, which the menu can hide.
  static int _lowMatches(Map<String, dynamic>? data) => data == null
      ? 0
      : _items(data)
            .where((j) => j['score'] is num && (j['score'] as num) < 50)
            .length;

  List<Widget> _latestTasks() => [
    if (_lastRuns.isNotEmpty) ...[
      ApplicationRunsNotice(
        runIds: _lastRuns,
        singleMessage:
            'Follow your latest task and review each application outcome.',
        singleActionLabel: 'View latest task',
      ),
      const SizedBox(height: nrBlockGap),
    ],
  ];

  List<Widget> _reviewBlocks(Map<String, dynamic> data) {
    final refusedMails = ref.watch(refusedReceiptsProvider);
    final items = [
      for (final item in _items(data))
        withoutRefusedReceipt(item, refusedMails),
    ];
    final counts = (data['counts'] as Map? ?? const {});
    final query = _search.text.trim().toLowerCase();
    final visible = _visibleReviewJobs(items);
    final grouped = <String, List<Map<String, dynamic>>>{};
    for (final item in visible) {
      grouped.putIfAbsent(_reviewNeedKey(item), () => []).add(item);
    }
    final orderedNeeds = [
      ...reviewNeedOrder.where(grouped.containsKey),
      ...grouped.keys.where((k) => !reviewNeedOrder.contains(k)),
    ];
    final receipts = _selecting || query.isNotEmpty
        ? const <Map<String, dynamic>>[]
        : openReceipts(data, refusedMails);
    final rows = _selecting || query.isNotEmpty
        ? const <Widget>[]
        : decisionRows(context, ref.watch(waitingDecisionsProvider).value);
    return [
      const AttentionBanner(),
      ..._latestTasks(),
      if (receipts.isNotEmpty || rows.isNotEmpty) const SizedBox(height: s16),
      if (receipts.isNotEmpty) ...[
        ReceiptQuestion(
          key: ValueKey('receipt-${jobId(receipts.first)}'),
          job: receipts.first,
        ),
        const SizedBox(height: nrBlockGap),
      ],
      if (rows.isNotEmpty) ...[
        NrGroup(children: rows),
        const SizedBox(height: nrBlockGap),
      ],
      if (visible.isNotEmpty)
        _line(
          _quiet(
            visible.length == 1
                ? '1 job needs you'
                : '${visible.length} jobs need you',
            key: const ValueKey('review-items-count'),
          ),
          // Cancel stands at the top of the page, once.
          _selecting
              ? _cancelRoom
              : NrLink(
                  'Select several',
                  onPressed: _busy
                      ? null
                      : () => setState(() => _picking = true),
                ),
        ),
      if (visible.isEmpty)
        NrCard(
          child: query.isNotEmpty
              ? _noMatches()
              : _hideLowFit && items.isNotEmpty
              ? NrEmpty(
                  kind: NrIllustrationKind.search,
                  title: 'Only low matches here',
                  message: 'They are hidden. Show them again to work on them.',
                  actionLabel: 'Show them',
                  onAction: () => setState(() => _hideLowFit = false),
                )
              : NrEmpty(
                  kind: NrIllustrationKind.done,
                  title: 'Nothing needs you',
                  message: 'If a form asks something new or a site wants you to sign in, it will show up here.',
                  actionLabel: 'Find jobs',
                  onAction: () => context.go('/search'),
                ),
        ),
      for (final (i, need) in orderedNeeds.indexed)
        _group(need, grouped[need]!, counts, query, first: i == 0),
    ];
  }

  /// One kind of waiting job: a heading that folds, then its jobs on a card.
  Widget _group(
    String need,
    List<Map<String, dynamic>> jobs,
    Map counts,
    String query, {
    required bool first,
  }) {
    const cap = 5;
    final c = NrColors.of(context);
    final regrouped = need == 'company_site' || need == 'answer';
    final count = query.isEmpty && !regrouped && counts[need] is num
        ? (counts[need] as num).toInt()
        : jobs.length;
    final collapsed = _collapsedReviewGroups.contains(need);
    final selectable = <int, Map<String, dynamic>>{
      for (final item in jobs.take(100))
        if (jobId(item) != null) jobId(item)!: item,
    };
    final allSelected =
        selectable.isNotEmpty && selectable.keys.every(_selected.containsKey);
    final limit = _reviewGroupLimits[need] ?? cap;
    final shown = limit < jobs.length ? limit : jobs.length;
    final remaining = jobs.length - shown;
    // The page behind the button has every open question, also those that no
    // job here waits for: the same number as on Home.
    final waiting = need == 'answer'
        ? {
            for (final job in jobs)
              for (final q in editableQuestions(job))
                if ('${q['answer'] ?? ''}'.trim().isEmpty) '${q['id']}',
          }.length
        : 0;
    final every = need == 'answer' ? openQuestionCount(ref) : null;
    final questions = every ?? waiting;
    final heading = InkWell(
      key: ValueKey('review-group-toggle:$need'),
      borderRadius: BorderRadius.circular(AppTheme.radiusTile),
      onTap: () => setState(() {
        if (collapsed) {
          _collapsedReviewGroups.remove(need);
        } else {
          _collapsedReviewGroups.add(need);
          for (final hidden in jobs) {
            _selected.remove(jobId(hidden));
          }
        }
      }),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: s48),
        child: Semantics(
          header: true,
          expanded: !collapsed,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: Text(
                  '${reviewNeedLabel(need)} ($count)',
                  style: nrType(
                    context,
                    NrType.text,
                    strong: true,
                    color: c.text2,
                  ),
                ),
              ),
              const SizedBox(width: s4),
              AnimatedRotation(
                turns: collapsed ? -.25 : 0,
                duration: nrMotion(context),
                child: LucideIcon('chevron-down', size: s16, color: c.text2),
              ),
            ],
          ),
        ),
      ),
    );
    return Padding(
      // A folded group takes only its heading.
      padding: EdgeInsets.only(bottom: collapsed ? 0 : s8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _line(
            heading,
            selectable.isEmpty
                ? null
                : NrLink(
                    allSelected
                        ? 'Clear'
                        : jobs.length > 100
                        ? 'Select 100'
                        : 'Select all',
                    key: ValueKey('review-select-all:$need'),
                    onPressed: _busy
                        ? null
                        : () => setState(() {
                            if (allSelected) {
                              selectable.keys.forEach(_selected.remove);
                            } else {
                              _collapsedReviewGroups.remove(need);
                              _picking = true;
                              _selected.addAll(selectable);
                            }
                          }),
                  ),
          ),
          if (!collapsed)
            NrGroup(
              dividerIndent: JobCard.indentOf(context),
              children: [
                if (questions > 0 && !_selecting)
                  Padding(
                    padding: const EdgeInsets.all(s16),
                    child: NrButton(
                      key: const ValueKey('review-answer-all'),
                      label:
                          'Answer $questions question${questions == 1 ? '' : 's'}',
                      kind: first ? NrButtonKind.needsYou : NrButtonKind.tonal,
                      onPressed: () => context.push('/questions'),
                    ),
                  ),
                for (final job in jobs.take(shown))
                  JobCard(
                    job: job,
                    inReviewGroup: true,
                    selecting: _selecting,
                    selected: _selected.containsKey(jobId(job)),
                    busy: _busy,
                    onSelect: (selected) => _select(job, selected),
                  ),
                if (remaining > 0 || shown > cap)
                  Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: s16,
                      vertical: s8,
                    ),
                    child: Wrap(
                      spacing: s16,
                      children: [
                        if (remaining > 0)
                          NrLink(
                            'Show ${remaining < 15 ? remaining : 15} more ($remaining left)',
                            key: ValueKey('review-more:$need'),
                            onPressed: () => setState(
                              () => _reviewGroupLimits[need] = shown + 15,
                            ),
                          ),
                        if (remaining > 15)
                          NrLink(
                            'Show all (${jobs.length})',
                            key: ValueKey('review-all:$need'),
                            onPressed: () => setState(
                              () => _reviewGroupLimits[need] = jobs.length,
                            ),
                          ),
                        if (shown > cap)
                          NrLink(
                            'Show less',
                            key: ValueKey('review-less:$need'),
                            onPressed: () => setState(() {
                              _reviewGroupLimits.remove(need);
                              for (final hidden in jobs.skip(cap)) {
                                _selected.remove(jobId(hidden));
                              }
                            }),
                          ),
                      ],
                    ),
                  ),
              ],
            ),
        ],
      ),
    );
  }

  List<Widget> _jobBlocks(Map<String, dynamic> data, JobFilter filter) {
    final all = (data['jobs'] as List? ?? const [])
        .whereType<Map>()
        .map((j) => _withPending(j.cast<String, dynamic>()))
        .toList();
    final query = _search.text.trim().toLowerCase();
    final visible = _visibleJobs(all);
    final total = data['total'] as num?;
    final start = all.isEmpty ? 0 : _offset + 1;
    final end = _offset + all.length;
    final hasMore = data['has_more'] == true;
    final selectable = {
      for (final job in visible)
        if (canSelectJob(job) && jobId(job) != null) jobId(job)!: job,
    };
    final allSelected =
        selectable.isNotEmpty && selectable.keys.every(_selected.containsKey);
    void turn(int offset) {
      setState(() {
        _offset = offset;
        _clearSelection();
      });
      if (_scroll.hasClients) _scroll.jumpTo(0);
    }

    final range = _quiet(
      total == null ? '$start–$end' : '$start–$end of $total jobs',
    );
    final previous = NrButton(
      label: 'Previous',
      kind: NrButtonKind.outlined,
      expand: nrLargeText(context),
      onPressed: _offset == 0 || _busy
          ? null
          : () => turn((_offset - 30).clamp(0, _offset)),
    );
    final next = NrButton(
      label: 'Next',
      kind: NrButtonKind.outlined,
      expand: nrLargeText(context),
      onPressed: !hasMore || _busy
          ? null
          : () => turn((data['next_offset'] as num?)?.toInt() ?? end),
    );
    return [
      ..._latestTasks(),
      if (all.isNotEmpty)
        if (_selecting)
          _line(
            selectable.isEmpty
                ? _quiet('No job here can be selected')
                : NrLink(
                    allSelected ? 'Clear selection' : 'Select all',
                    onPressed: _busy
                        ? null
                        : () => setState(() {
                            if (allSelected) {
                              _picking = true;
                              selectable.keys.forEach(_selected.remove);
                            } else {
                              _selected.addAll(selectable);
                            }
                          }),
                  ),
            _cancelRoom,
          )
        else
          _line(
            query.isEmpty
                ? _sortMenu()
                : _quiet('${visible.length} match on this page'),
            selectable.isEmpty
                ? null
                : NrLink(
                    'Select several',
                    onPressed: _busy
                        ? null
                        : () => setState(() => _picking = true),
                  ),
          ),
      if (visible.isEmpty)
        NrCard(
          child: query.isNotEmpty
              ? _noMatches()
              : NrEmpty(
                  title: switch (_status) {
                    jobsAppliedGroup => 'No applications yet',
                    jobsArchivedGroup => 'No skipped or closed jobs',
                    _ => 'No jobs to apply to right now',
                  },
                  message: switch (_status) {
                    jobsAppliedGroup =>
                      'Jobs you applied to or emailed will be listed here.',
                    jobsArchivedGroup => 'Skipped and closed jobs are kept here so a new search does not bring them back.',
                    _ => 'Search for roles that fit your profile and they will be listed here.',
                  },
                  actionLabel: 'Find jobs',
                  onAction: () => context.go('/search'),
                ),
        )
      else
        NrGroup(
          dividerIndent: JobCard.indentOf(context),
          children: [
            for (final job in visible)
              JobCard(
                job: job,
                selecting: _selecting,
                selected: _selected.containsKey(jobId(job)),
                busy: _busy,
                onSelect: (selected) => _select(job, selected),
                onReview: () => _review([job]),
              ),
          ],
        ),
      if (_offset > 0 || hasMore) ...[
        const SizedBox(height: nrBlockGap),
        if (nrLargeText(context))
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: s8,
            children: [
              Center(child: range),
              previous,
              next,
            ],
          )
        else
          Row(
            children: [
              previous,
              Expanded(child: Center(child: range)),
              next,
            ],
          ),
      ],
    ];
  }

  void _select(Map<String, dynamic> job, bool selected) => setState(() {
    final id = jobId(job);
    if (id == null) return;
    if (selected) {
      _picking = true;
      _selected[id] = job;
    } else {
      _selected.remove(id);
    }
  });

  Widget _noMatches() => NrEmpty(
    kind: NrIllustrationKind.search,
    title: 'No matches on this page',
    message: 'Try another word, or clear the search.',
    actionLabel: 'Clear search',
    onAction: () => _searchChanged(_search.clear),
  );

  Future<void> _openInitialJobIfNeeded() async {
    final targetId = widget.initialJobId;
    if (!_reviewOnly || targetId == null) return;
    final key = '$targetId:${widget.initialTaskId ?? ''}';
    if (_handledInitialJobKey == key) return;
    final client = ref.read(clientProvider);
    if (client == null) return;
    _handledInitialJobKey = key;

    Map<String, dynamic>? match;
    try {
      final data = await ref.refresh(reviewProvider.future);
      final items = (data['items'] as List? ?? const [])
          .whereType<Map>()
          .map((j) => j.cast<String, dynamic>())
          .toList();
      match = items
          .where(
            (j) =>
                jobId(j) == targetId &&
                (widget.initialTaskId == null ||
                    j['task_id'] == widget.initialTaskId ||
                    items.where((x) => jobId(x) == targetId).length == 1),
          )
          .firstOrNull;
    } catch (_) {
      // Fall through to fetching the job directly.
    }

    if (match == null) {
      try {
        final res = await client.call('list_jobs', {
          'job_ids': [targetId],
        });
        final result = res.result;
        if (!res.isError && result is Map) {
          final jobs = (result['jobs'] as List? ?? const [])
              .whereType<Map>()
              .map((j) => j.cast<String, dynamic>());
          match = jobs.where((j) => jobId(j) == targetId).firstOrNull;
        }
      } catch (_) {
        // Fall through to minimal job sheet so we never end on a toast.
      }
    }

    if (!mounted) return;
    final jobToOpen =
        match ??
        <String, dynamic>{
          'id': targetId,
          'title': 'Job #$targetId',
          'reason': 'Nothing is waiting for you on this job. It may have moved to another stage or been removed.',
        };
    FocusManager.instance.primaryFocus?.unfocus();
    await showJobDetails(context, jobToOpen);
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.reviewOnly ? 'Needs you' : 'Jobs';
    if (ref.watch(clientProvider) == null) {
      return Scaffold(
        body: NrPage(
          header: NrHeader(
            title: title,
            back: widget.reviewOnly ? null : false,
          ),
          children: const [
            NotConnectedCard(
              message: 'Connect your server to see the jobs it found, answer questions and follow your applications.',
            ),
          ],
        ),
      );
    }
    final filter = _filter;
    if (_reviewOnly) {
      ref.listen(reviewProvider, (_, next) {
        if (next is AsyncData<Map<String, dynamic>>) {
          setState(() => _reconcileReviewSelection(next.value));
        }
      });
    } else {
      ref.listen(jobsProvider(filter), (_, next) {
        if (next is AsyncData<Map<String, dynamic>>) {
          setState(() => _reconcileJobsSelection(next.value));
        }
      });
    }
    final result = ref.watch(
      _reviewOnly ? reviewProvider : jobsProvider(filter),
    );
    final counts = widget.reviewOnly ? null : _stageCounts();
    final lowMatches = _reviewOnly ? _lowMatches(result.value) : 0;
    final nothing = counts != null && _nothingAnywhere(counts, result);
    return PopScope(
      canPop: !_selecting,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !_busy) _leaveSelection();
      },
      child: Scaffold(
        extendBody: true,
        body: NrPage(
          controller: _scroll,
          maxWidth: 960,
          onRefresh: () async {
            try {
              if (_reviewOnly) {
                ref.invalidate(pendingQuestionsProvider);
                ref.invalidate(waitingDecisionsProvider);
                await ref.refresh(reviewProvider.future).then<void>((_) {});
              } else {
                await ref
                    .refresh(jobsProvider(filter).future)
                    .then<void>((_) {});
              }
            } catch (_) {
              // The page shows the failure and a way to try again.
            }
          },
          header: NrHeader(
            title: title,
            back: widget.reviewOnly ? null : false,
            hint: !widget.reviewOnly && !nothing && _stage == 'to_apply'
                ? 'Tap a job to read it and apply'
                : null,
            scrolledSubtitle: counts == null ? '' : _stageLine(counts),
            actions: _selecting
                ? [
                    Padding(
                      padding: const EdgeInsets.only(right: s16),
                      child: NrHeaderCancel(
                        key: const ValueKey('jobs-cancel-select'),
                        onPressed: _busy ? null : _leaveSelection,
                      ),
                    ),
                  ]
                : [
                    if (!nothing || _searching)
                      NrIconButton(
                        key: const ValueKey('jobs-search'),
                        icon: _searching ? 'x' : 'search',
                        tooltip: _searching
                            ? 'Close search'
                            : 'Search these jobs',
                        onPressed: () {
                          final open = !_searching;
                          _searchChanged(() {
                            _searchOpen = open;
                            if (!open) _search.clear();
                          });
                          if (open && _scroll.hasClients) _scroll.jumpTo(0);
                        },
                      ),
                    _moreMenu(filter, lowMatches),
                  ],
          ),
          children: [
            if (_searching) ...[
              TapRegion(
                onTapOutside: (_) =>
                    FocusManager.instance.primaryFocus?.unfocus(),
                child: NrSearchField(
                  controller: _search,
                  hint: 'Search these jobs',
                  autofocus: _searchOpen,
                  onChanged: (_) => _searchChanged(),
                ),
              ),
              const SizedBox(height: nrBlockGap),
            ],
            if (counts != null) ...[
              if (!nothing) _stageTabs(counts),
            ] else
              Text(
                'Answer what is missing, sign in where asked, and check anything that was not confirmed.',
                style: nrType(context, NrType.text),
              ),
            if (!widget.reviewOnly && _runId != null && _runId!.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: s8),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: InputChip(
                    key: const ValueKey('jobs-run-filter'),
                    avatar: const LucideIcon('search', size: s16),
                    label: Text(
                      'Found by search run $_runId',
                      overflow: TextOverflow.ellipsis,
                    ),
                    deleteButtonTooltipMessage: 'Show all jobs',
                    onDeleted: _busy
                        ? null
                        : () => _filterChanged(() => _runId = null),
                  ),
                ),
              ),
            // The line under the tabs brings its own room.
            if (!nothing &&
                (widget.reviewOnly ||
                    (_runId ?? '').isNotEmpty ||
                    result is! AsyncData ||
                    _listIsEmpty(result.value)))
              const SizedBox(height: s16),
            ...result.page(
              data: (data) =>
                  _reviewOnly ? _reviewBlocks(data) : _jobBlocks(data, filter),
              loading: () => [
                // The room of the line, and of the first heading, above it.
                SizedBox(
                  height:
                      s32 +
                      (_reviewOnly ? s48 : 0) +
                      (nrVeryLargeText(context) ? s48 : 0),
                ),
                const JobListSkeleton(),
              ],
              onRetry: () {
                if (_reviewOnly) {
                  ref.invalidate(reviewProvider);
                  ref.invalidate(conversionProvider);
                } else {
                  ref.invalidate(jobsProvider(filter));
                }
                if (ref.read(clientProvider) == null) {
                  context.go('/settings');
                }
              },
            ),
          ],
        ),
        bottomNavigationBar: _selecting ? _selectionBar() : null,
      ),
    );
  }

  /// What can be done with every ticked job.
  Widget _selectionBar() {
    final selected = _selected.values;
    final large = nrLargeText(context);
    final count = Text(
      '${_selected.length} selected',
      style: nrType(context, NrType.text, strong: true),
    );
    if (!_reviewOnly) {
      final review = NrButton(
        label: 'Review selected',
        busy: _busy,
        expand: large,
        onPressed: _selected.isEmpty
            ? null
            : () => _review(_selected.values.toList()),
      );
      return NrActionBar(
        child: large
            ? Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: s8,
                children: [count, review],
              )
            : Row(
                spacing: s16,
                children: [
                  Expanded(child: count),
                  review,
                ],
              ),
      );
    }
    Widget action(String label, NrButtonKind kind, VoidCallback onPressed) =>
        NrButton(
          label: label,
          kind: kind,
          height: s48,
          expand: false,
          busy: _busy && kind == NrButtonKind.primary,
          onPressed: _busy || _selected.isEmpty ? null : onPressed,
        );
    return NrActionBar(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: s8,
        children: [
          count,
          Wrap(
            spacing: s8,
            runSpacing: s8,
            children: [
              if (canRetryReviewSelection(selected))
                action(
                  'Retry',
                  NrButtonKind.primary,
                  () => _runReviewAction('retry', askPreview: true),
                ),
              if (canMarkNotSentSelection(selected))
                action(
                  'Not sent',
                  NrButtonKind.tonal,
                  () => _runReviewAction('not_applied'),
                ),
              action(
                'Mark applied',
                NrButtonKind.tonal,
                () => _runReviewAction('mark_applied'),
              ),
              action(
                'Skip',
                NrButtonKind.tonal,
                () => _runReviewAction('skip'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
