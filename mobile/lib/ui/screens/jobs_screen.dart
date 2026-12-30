import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/conversion.dart';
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

  Widget _refreshButton(JobFilter filter) => IconButton(
    tooltip: 'Refresh applications',
    visualDensity: VisualDensity.compact,
    icon: LucideIcon(
      'refresh-cw',
      size: 17,
      color: AppTheme.textSecondaryOf(context),
    ),
    onPressed: () {
      if (_reviewOnly) {
        ref.invalidate(reviewProvider);
        ref.invalidate(conversionProvider);
      } else {
        ref.invalidate(jobsProvider(filter));
      }
      if (!widget.reviewOnly) ref.invalidate(jobsProvider);
    },
  );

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

  Widget _stagePills() {
    final stages = <(String, String, String?, int?, Color)>[
      (
        'to_apply',
        'To apply',
        jobsToApplyGroup,
        _stageTotal(
          'to_apply',
          JobFilter(status: jobsToApplyGroup, runId: _runId, sort: _sort),
        ),
        AppTheme.nextRoleBlue,
      ),
      (
        'review',
        'Needs review',
        null,
        _reviewTotal(),
        AppTheme.warnAccentOf(context),
      ),
      (
        'applied',
        'Applied',
        jobsAppliedGroup,
        _stageTotal(
          'applied',
          JobFilter(status: jobsAppliedGroup, runId: _runId, sort: _sort),
        ),
        AppTheme.successOf(context),
      ),
      (
        'skipped',
        'Skipped',
        jobsArchivedGroup,
        _stageTotal(
          'skipped',
          JobFilter(status: jobsArchivedGroup, runId: _runId, sort: _sort),
        ),
        AppTheme.textSecondaryOf(context),
      ),
    ];
    bool isOn(String key, String? status) =>
        key == 'review' ? _reviewStage : !_reviewStage && _status == status;
    Color selectedFill(String key, Color color) {
      final isDark = Theme.of(context).brightness == Brightness.dark;
      if (!isDark && key == 'review') return const Color(0xFFB45309);
      if (!isDark && key == 'applied') return const Color(0xFF047857);
      return color;
    }

    Color selectedFg(Color fill) =>
        fill.computeLuminance() > 0.25 ? const Color(0xFF0F172A) : Colors.white;
    if (MediaQuery.sizeOf(context).width < 360 ||
        MediaQuery.textScalerOf(context).scale(12) > 15) {
      final current = stages.firstWhere(
        (s) => isOn(s.$1, s.$3),
        orElse: () => stages.first,
      );
      String caption(String label, int? count) =>
          count == null ? label : '$label ($count)';
      return OutlinedButton.icon(
        key: const ValueKey('jobs-stage-selector'),
        icon: const Icon(Icons.filter_list),
        label: Text(caption(current.$2, current.$4)),
        onPressed: _busy
            ? null
            : () async {
                final picked = await showModalBottomSheet<String>(
                  context: context,
                  useRootNavigator: true,
                  showDragHandle: true,
                  builder: (context) => SafeArea(
                    child: ListView(
                      shrinkWrap: true,
                      children: [
                        for (final (key, label, status, count, _) in stages)
                          ListTile(
                            key: ValueKey('jobs-stage:$key'),
                            title: Text(caption(label, count)),
                            selected: isOn(key, status),
                            onTap: () => Navigator.pop(context, key),
                          ),
                      ],
                    ),
                  ),
                );
                if (!mounted || picked == null) return;
                _filterChanged(() {
                  _reviewStage = picked == 'review';
                  _status = stages.firstWhere((s) => s.$1 == picked).$3;
                });
              },
      );
    }
    return LayoutBuilder(
      builder: (context, constraints) {
        final columns = constraints.maxWidth >= 660 ? 4 : 2;
        const gap = 8.0;
        final cell = (constraints.maxWidth - gap * (columns - 1)) / columns;
        return Wrap(
          key: const ValueKey('jobs-pipeline-pills'),
          spacing: gap,
          runSpacing: gap,
          children: [
            for (final (key, label, status, count, color) in stages)
              () {
                final on = isOn(key, status);
                final fill = selectedFill(key, color);
                return SizedBox(
                  width: cell,
                  child: Semantics(
                    selected: on,
                    button: true,
                    child: Material(
                      key: ValueKey('jobs-stage:$key'),
                      color: on ? fill : AppTheme.surfaceOf(context),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(13),
                        side: BorderSide(
                          color: on
                              ? Colors.transparent
                              : AppTheme.borderOf(context),
                        ),
                      ),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(13),
                        onTap: _busy
                            ? null
                            : () => _filterChanged(() {
                                _reviewStage = key == 'review';
                                _status = status;
                              }),
                        child: ConstrainedBox(
                          constraints: const BoxConstraints(minHeight: 44),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 6,
                              vertical: 8,
                            ),
                            child: Align(
                              widthFactor: 1,
                              alignment: Alignment.center,
                              child: Text(
                                count == null ? label : '$label ($count)',
                                style: nrText(
                                  context,
                                  size: 12,
                                  weight: FontWeight.w700,
                                  color: on
                                      ? selectedFg(fill)
                                      : AppTheme.textSecondaryOf(context),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                );
              }(),
          ],
        );
      },
    );
  }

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
      _selected.clear();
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
      _selected.clear();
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
    super.dispose();
  }

  void _filterChanged(VoidCallback change) => setState(() {
    change();
    _offset = 0;
    _selected.clear();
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
        _selected.clear();
      });
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      ref.invalidate(jobsProvider);
      showReviewActionFeedback(context, result, action: action);
    } catch (error) {
      if (mounted) showLaunchError(context, error);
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

  Widget _buildReviewBody(AsyncValue<Map<String, dynamic>> reviewResult) {
    return AsyncBody<Map<String, dynamic>>(
      value: reviewResult,
      onRetry: () {
        ref.invalidate(reviewProvider);
        ref.invalidate(conversionProvider);
        if (ref.read(clientProvider) == null) context.go('/settings');
      },
      data: (data) {
        final items = (data['items'] as List? ?? const [])
            .whereType<Map>()
            .map((j) => j.cast<String, dynamic>())
            .toList();
        final counts = (data['counts'] as Map? ?? const {});
        final query = _search.text.trim().toLowerCase();
        final lowFitCount = items
            .where((j) => j['score'] is num && (j['score'] as num) < 50)
            .length;
        final visible = _visibleReviewJobs(items);
        final allGrouped = <String, List<Map<String, dynamic>>>{};
        for (final item in visible) {
          allGrouped.putIfAbsent(_reviewNeedKey(item), () => []).add(item);
        }
        final orderedNeeds = [
          ...reviewNeedOrder.where(allGrouped.containsKey),
          ...allGrouped.keys.where((k) => !reviewNeedOrder.contains(k)),
        ];
        final grouped = allGrouped;
        const defaultCap = 5;

        return RefreshIndicator(
          onRefresh: () async {
            await ref.refresh(reviewProvider.future).then<void>((_) {});
          },
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(nrGutter, 0, nrGutter, 28),
            children: [
              const AttentionBanner(),
              if (visible.isNotEmpty || lowFitCount > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Wrap(
                    spacing: 10,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        '${visible.length} review ${visible.length == 1 ? 'item' : 'items'}',
                        key: const ValueKey('review-items-count'),
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                      if (lowFitCount > 0)
                        FilterChip(
                          key: const ValueKey('review-hide-low-fit'),
                          visualDensity: VisualDensity.compact,
                          label: Text('Hide low-fit ($lowFitCount)'),
                          selected: _hideLowFit,
                          onSelected: (v) => setState(() {
                            _hideLowFit = v;
                            _reconcileSelectionWith(_visibleReviewJobs(items));
                          }),
                        ),
                    ],
                  ),
                ),
              if (_lastRuns.isNotEmpty) ...[
                ApplicationRunsNotice(
                  runIds: _lastRuns,
                  icon: Icons.timelapse_rounded,
                  singleMessage: 'Follow your latest task and review each application outcome.',
                  singleActionLabel: 'View latest task',
                ),
                const SizedBox(height: 16),
              ],
              if (visible.isEmpty)
                EmptyState(
                  icon: Icons.task_alt_rounded,
                  title: query.isNotEmpty
                      ? 'No matches on this page'
                      : 'No applications need review here',
                  message: query.isNotEmpty
                      ? 'Try another keyword or clear the filter.'
                      : 'Any sign-in requests or missing answers will appear here.',
                  action: query.isNotEmpty
                      ? OutlinedButton(
                          onPressed: () => _searchChanged(_search.clear),
                          child: const Text('Clear filter'),
                        )
                      : FilledButton.icon(
                          onPressed: () => context.go('/search'),
                          icon: const Icon(Icons.search_rounded),
                          label: const Text('Discover jobs'),
                        ),
                ),
              for (final need in orderedNeeds) ...[
                Builder(
                  builder: (context) {
                    final groupItems = grouped[need]!;
                    final regrouped =
                        need == 'company_site' || need == 'answer';
                    final count =
                        query.isEmpty && !regrouped && counts[need] is num
                        ? (counts[need] as num).toInt()
                        : groupItems.length;
                    final collapsed = _collapsedReviewGroups.contains(need);
                    final selectableGroup = <int, Map<String, dynamic>>{
                      for (final item in groupItems.take(100))
                        if (jobId(item) != null) jobId(item)!: item,
                    };
                    final groupAllSelected =
                        selectableGroup.isNotEmpty &&
                        selectableGroup.keys.every(_selected.containsKey);
                    final selectLabel = groupAllSelected
                        ? 'Clear'
                        : groupItems.length > 100
                        ? 'Select 100'
                        : 'Select all';
                    return Padding(
                      padding: const EdgeInsets.fromLTRB(4, 10, 0, 6),
                      child: Row(
                        children: [
                          Expanded(
                            child: InkWell(
                              key: ValueKey('review-group-toggle:$need'),
                              borderRadius: BorderRadius.circular(8),
                              onTap: () => setState(() {
                                if (collapsed) {
                                  _collapsedReviewGroups.remove(need);
                                } else {
                                  _collapsedReviewGroups.add(need);
                                  for (final hidden in groupItems) {
                                    _selected.remove(jobId(hidden));
                                  }
                                }
                              }),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 4,
                                ),
                                child: Row(
                                  children: [
                                    Expanded(
                                      child: SectionHeader(
                                        title:
                                            '${reviewNeedLabel(need)} ($count)',
                                        padding: EdgeInsets.zero,
                                      ),
                                    ),
                                    Icon(
                                      collapsed
                                          ? Icons.chevron_right_rounded
                                          : Icons.expand_more_rounded,
                                      size: 20,
                                      color: AppTheme.textSecondaryOf(context),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                          if (selectableGroup.isNotEmpty)
                            TextButton(
                              key: ValueKey('review-select-all:$need'),
                              style: TextButton.styleFrom(
                                visualDensity: VisualDensity.compact,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                ),
                                minimumSize: const Size(44, 40),
                              ),
                              onPressed: _busy
                                  ? null
                                  : () => setState(() {
                                      if (groupAllSelected) {
                                        selectableGroup.keys.forEach(
                                          _selected.remove,
                                        );
                                      } else {
                                        _collapsedReviewGroups.remove(need);
                                        _selected.addAll(selectableGroup);
                                      }
                                    }),
                              child: Text(selectLabel),
                            ),
                        ],
                      ),
                    );
                  },
                ),
                if (!_collapsedReviewGroups.contains(need))
                  ...() {
                    final groupItems = grouped[need]!;
                    final limit = _reviewGroupLimits[need] ?? defaultCap;
                    final shown = limit < groupItems.length
                        ? limit
                        : groupItems.length;
                    final remaining = groupItems.length - shown;
                    return [
                      for (final job in groupItems.take(shown))
                        Padding(
                          padding: const EdgeInsets.only(bottom: 14),
                          child: JobCard(
                            job: job,
                            selected: _selected.containsKey(jobId(job)),
                            busy: _busy,
                            onSelect: (selected) => setState(() {
                              final id = jobId(job);
                              if (id == null) return;
                              if (selected) {
                                _selected[id] = job;
                              } else {
                                _selected.remove(id);
                              }
                            }),
                          ),
                        ),
                      if (remaining > 0 || shown > defaultCap)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: Wrap(
                            spacing: 8,
                            runSpacing: 6,
                            children: [
                              if (remaining > 0)
                                OutlinedButton(
                                  key: ValueKey('review-more:$need'),
                                  onPressed: () => setState(() {
                                    _reviewGroupLimits[need] = shown + 15;
                                  }),
                                  child: Text(
                                    'Show ${remaining < 15 ? remaining : 15} more ($remaining left)',
                                  ),
                                ),
                              if (remaining > 15)
                                TextButton(
                                  key: ValueKey('review-all:$need'),
                                  onPressed: () => setState(() {
                                    _reviewGroupLimits[need] =
                                        groupItems.length;
                                  }),
                                  child: Text(
                                    'Show all (${groupItems.length})',
                                  ),
                                ),
                              if (shown > defaultCap)
                                TextButton(
                                  key: ValueKey('review-less:$need'),
                                  onPressed: () => setState(() {
                                    _reviewGroupLimits.remove(need);
                                    for (final hidden in groupItems.skip(
                                      defaultCap,
                                    )) {
                                      _selected.remove(jobId(hidden));
                                    }
                                  }),
                                  child: const Text('Show less'),
                                ),
                            ],
                          ),
                        ),
                    ];
                  }(),
              ],
            ],
          ),
        );
      },
    );
  }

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
          'reason': 'No pending review action right now. This job may have moved to another stage or been removed.',
        };
    FocusManager.instance.primaryFocus?.unfocus();
    await showJobDetails(context, jobToOpen);
  }

  @override
  Widget build(BuildContext context) {
    if (ref.watch(clientProvider) == null) {
      return Scaffold(
        appBar: widget.reviewOnly
            ? AppBar(title: const Text('Needs your review'))
            : null,
        body: SafeArea(
          bottom: false,
          child: ContentFrame(
            maxWidth: 960,
            child: ListView(
              padding: nrScreenPadding,
              children: [
                if (!widget.reviewOnly) ...[
                  const NrScreenHeader(
                    title: 'Jobs Pipeline',
                    subtitle:
                        'Answer once. Future matches autofill automatically.',
                  ),
                  const SizedBox(height: nrBlockGap),
                ],
                const NotConnectedCard(
                  message: 'Connect your server to view saved jobs, review pending questions, and track applications.',
                ),
              ],
            ),
          ),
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
    final result = _reviewOnly ? null : ref.watch(jobsProvider(filter));
    // Leave room for the selection toolbar in short landscape windows.
    final compactHeight = MediaQuery.sizeOf(context).height <= 640;
    final reviewResult = _reviewOnly ? ref.watch(reviewProvider) : null;
    return Scaffold(
      appBar: widget.reviewOnly
          ? AppBar(
              title: const Text('Needs your review'),
              actions: [_refreshButton(filter)],
            )
          : null,
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 960,
          child: NestedScrollView(
            headerSliverBuilder: (context, innerBoxIsScrolled) => [
              SliverToBoxAdapter(
                child: Padding(
                  padding: EdgeInsets.fromLTRB(nrGutter, compactHeight ? 8 : 12, nrGutter, 0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (!widget.reviewOnly) ...[
                        NrScreenHeader(
                          title: 'Jobs Pipeline',
                          subtitle: 'Answer once. Future matches autofill automatically.',
                        ),
                        SizedBox(height: compactHeight ? 8 : 14),
                        _stagePills(),
                        if (_runId != null && _runId!.isNotEmpty) ...[
                          const SizedBox(height: 10),
                          InputChip(
                            key: const ValueKey('jobs-run-filter'),
                            avatar: const LucideIcon('search', size: 14),
                            label: Text(
                              'Found by search run $_runId',
                              overflow: TextOverflow.ellipsis,
                            ),
                            labelStyle: nrText(
                              context,
                              size: 11.5,
                              weight: FontWeight.w600,
                            ),
                            backgroundColor: AppTheme.primarySoftOf(context),
                            side: BorderSide.none,
                            shape: const StadiumBorder(),
                            visualDensity: VisualDensity.compact,
                            onDeleted: _busy
                                ? null
                                : () => _filterChanged(() => _runId = null),
                          ),
                        ],
                        SizedBox(height: compactHeight ? 6 : 12),
                      ] else ...[
                        Text(
                          'Resolve missing answers, sign-in requests and uncertain outcomes before continuing.',
                          style: nrText(
                            context,
                            size: 12,
                            color: AppTheme.textMutedOf(context),
                          ),
                        ),
                        const SizedBox(height: 10),
                      ],
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _search,
                              onTapOutside: _reviewOnly
                                  ? (_) => FocusManager.instance.primaryFocus
                                        ?.unfocus()
                                  : null,
                              style: nrText(context, size: 13),
                              decoration:
                                  nrInputDecoration(
                                    context,
                                    hintText: 'Filter this page by role, company or location',
                                    fillColor: AppTheme.surfaceOf(context),
                                    prefixIcon: Padding(
                                      padding: const EdgeInsets.only(
                                        left: 12,
                                        right: 6,
                                      ),
                                      child: LucideIcon(
                                        'search',
                                        size: 15,
                                        color: AppTheme.textMutedOf(context),
                                      ),
                                    ),
                                    suffixIcon: _search.text.isEmpty
                                        ? null
                                        : IconButton(
                                            tooltip: 'Clear search',
                                            icon: const Icon(
                                              Icons.close_rounded,
                                            ),
                                            onPressed: () =>
                                                _searchChanged(_search.clear),
                                          ),
                                  ).copyWith(
                                    contentPadding: const EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 9,
                                    ),
                                    prefixIconConstraints: const BoxConstraints(
                                      minWidth: 34,
                                      minHeight: 18,
                                    ),
                                  ),
                              onChanged: (_) => _searchChanged(),
                            ),
                          ),
                          if (!widget.reviewOnly) ...[
                            const SizedBox(width: 4),
                            IconButton(
                              tooltip: 'Discover jobs',
                              visualDensity: VisualDensity.compact,
                              icon: LucideIcon(
                                'plus',
                                size: 18,
                                color: AppTheme.textSecondaryOf(context),
                              ),
                              onPressed: () => context.go('/search'),
                            ),
                            _refreshButton(filter),
                          ],
                        ],
                      ),
                      SizedBox(height: compactHeight ? 6 : 12),
                    ],
                  ),
                ),
              ),
            ],
            body: _reviewOnly
                ? _buildReviewBody(reviewResult!)
                : AsyncBody<Map<String, dynamic>>(
                    value: result!,
                    onRetry: () {
                      ref.invalidate(jobsProvider(filter));
                      if (ref.read(clientProvider) == null) {
                        context.go('/settings');
                      }
                    },
                    data: (data) {
                      final all = (data['jobs'] as List? ?? const [])
                          .whereType<Map>()
                          .map((j) => _withPending(j.cast<String, dynamic>()))
                          .toList();
                      final query = _search.text.trim().toLowerCase();
                      final visible = _visibleJobs(all);
                      final total = data['total'] as num?;
                      final start = all.isEmpty ? 0 : _offset + 1;
                      final end = _offset + all.length;
                      final selectable = {
                        for (final job in visible)
                          if (canSelectJob(job) && jobId(job) != null)
                            jobId(job)!: job,
                      };
                      final allSelected =
                          selectable.isNotEmpty &&
                          selectable.keys.every(_selected.containsKey);
                      return RefreshIndicator(
                        onRefresh: () async {
                          await ref
                              .refresh(jobsProvider(filter).future)
                              .then<void>((_) {});
                        },
                        child: ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.fromLTRB(
                            nrGutter,
                            0,
                            nrGutter,
                            28,
                          ),
                          children: [
                            if (_reviewOnly) const AttentionBanner(),
                            if (_lastRuns.isNotEmpty) ...[
                              ApplicationRunsNotice(
                                runIds: _lastRuns,
                                icon: Icons.timelapse_rounded,
                                singleMessage: 'Follow your latest task and review each application outcome.',
                                singleActionLabel: 'View latest task',
                              ),
                              const SizedBox(height: 16),
                            ],
                            Wrap(
                              key: const ValueKey('jobs-sort-toggle'),
                              spacing: 8,
                              children: [
                                for (final (value, label) in const [
                                  ('newest', 'Newest'),
                                  ('score', 'Best match'),
                                ])
                                  ChoiceChip(
                                    label: Text(label),
                                    selected: _sort == value,
                                    visualDensity: VisualDensity.compact,
                                    onSelected: _busy
                                        ? null
                                        : (_) => _filterChanged(
                                            () => _sort = value,
                                          ),
                                  ),
                              ],
                            ),
                            Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    total == null
                                        ? '${all.length} jobs loaded'
                                        : '$start–$end of $total jobs',
                                    style: Theme.of(context)
                                        .textTheme
                                        .bodySmall,
                                  ),
                                ),
                                if (selectable.isNotEmpty)
                                  TextButton(
                                    onPressed: _busy
                                        ? null
                                        : () => setState(() {
                                            if (allSelected) {
                                              selectable.keys.forEach(
                                                _selected.remove,
                                              );
                                            } else {
                                              _selected.addAll(selectable);
                                            }
                                          }),
                                    child: Text(
                                      allSelected
                                          ? 'Clear selection'
                                          : 'Select all',
                                    ),
                                  ),
                              ],
                            ),
                            if (query.isNotEmpty)
                              Text(
                                '${visible.length} match this page filter',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                            const SizedBox(height: 12),
                            if (visible.isEmpty)
                              EmptyState(
                                icon: _reviewOnly
                                    ? Icons.task_alt_rounded
                                    : Icons.work_outline_rounded,
                                title: query.isNotEmpty
                                    ? 'No matches on this page'
                                    : _reviewOnly
                                    ? 'No applications need review here'
                                    : switch (_status) {
                                        jobsAppliedGroup =>
                                          'No applied jobs yet',
                                        jobsArchivedGroup =>
                                          'No skipped or closed jobs',
                                        _ => 'No jobs to apply to right now',
                                      },
                                message: query.isNotEmpty
                                    ? 'Try another keyword or clear the filter.'
                                    : _reviewOnly
                                    ? 'Any sign-in requests or missing answers will appear above.'
                                    : switch (_status) {
                                        jobsAppliedGroup => 'Submitted and emailed applications will appear here.',
                                        jobsArchivedGroup => 'Skipped and closed postings are kept here so future searches do not re-add them.',
                                        _ => 'Run Search & Discover to find new matching roles.',
                                      },
                                action: query.isNotEmpty
                                    ? OutlinedButton(
                                        onPressed: () =>
                                            _searchChanged(_search.clear),
                                        child: const Text('Clear filter'),
                                      )
                                    : FilledButton.icon(
                                        onPressed: () => context.go('/search'),
                                        icon: const Icon(Icons.search_rounded),
                                        label: const Text('Discover jobs'),
                                      ),
                              ),
                            for (final job in visible)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 14),
                                child: JobCard(
                                  job: job,
                                  selected: _selected.containsKey(jobId(job)),
                                  busy: _busy,
                                  onSelect: (selected) => setState(() {
                                    final id = jobId(job);
                                    if (id == null) return;
                                    if (selected) {
                                      _selected[id] = job;
                                    } else {
                                      _selected.remove(id);
                                    }
                                  }),
                                  onReview: () => _review([job]),
                                ),
                              ),
                            if (_offset > 0 || data['has_more'] == true)
                              Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 12,
                                ),
                                child: Wrap(
                                  spacing: 12,
                                  runSpacing: 8,
                                  alignment: WrapAlignment.center,
                                  children: [
                                    OutlinedButton.icon(
                                      onPressed: _offset == 0 || _busy
                                          ? null
                                          : () => setState(() {
                                              _offset = (_offset - 30).clamp(
                                                0,
                                                _offset,
                                              );
                                              _selected.clear();
                                            }),
                                      icon: const Icon(
                                        Icons.chevron_left_rounded,
                                      ),
                                      label: const Text('Previous page'),
                                    ),
                                    FilledButton.tonalIcon(
                                      onPressed:
                                          data['has_more'] != true || _busy
                                          ? null
                                          : () => setState(() {
                                              _offset =
                                                  (data['next_offset'] as num?)
                                                      ?.toInt() ??
                                                  end;
                                              _selected.clear();
                                            }),
                                      icon: const Icon(
                                        Icons.chevron_right_rounded,
                                      ),
                                      label: const Text('Next page'),
                                    ),
                                  ],
                                ),
                              ),
                          ],
                        ),
                      );
                    },
                  ),
          ),
        ),
      ),
      bottomNavigationBar: _selected.isEmpty
          ? null
          : SafeArea(
              top: false,
              child: Container(
                width: double.infinity,
                decoration: BoxDecoration(
                  color: AppTheme.softOf(context),
                  border: Border(
                    top: BorderSide(color: AppTheme.borderOf(context)),
                  ),
                ),
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 10,
                ),
                child: ContentFrame(
                  child: Wrap(
                    spacing: 16,
                    runSpacing: 8,
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        '${_selected.length} selected',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          TextButton(
                            onPressed: _busy
                                ? null
                                : () => setState(_selected.clear),
                            child: const Text('Clear'),
                          ),
                          if (_reviewOnly) ...[
                            if (canRetryReviewSelection(_selected.values))
                              FilledButton.icon(
                                onPressed: _busy
                                    ? null
                                    : () => _runReviewAction(
                                        'retry',
                                        askPreview: true,
                                      ),
                                icon: _busy
                                    ? const SizedBox(
                                        width: 18,
                                        height: 18,
                                        child: CircularProgressIndicator(
                                          strokeWidth: 2,
                                        ),
                                      )
                                    : const Icon(Icons.refresh_rounded),
                                label: const Text('Retry'),
                              ),
                            if (canMarkNotSentSelection(_selected.values))
                              FilledButton.tonal(
                                onPressed: _busy
                                    ? null
                                    : () => _runReviewAction('not_applied'),
                                child: const Text('Not sent'),
                              ),
                            OutlinedButton(
                              onPressed: _busy
                                  ? null
                                  : () => _runReviewAction('mark_applied'),
                              child: const Text('Mark applied'),
                            ),
                            OutlinedButton(
                              onPressed: _busy
                                  ? null
                                  : () => _runReviewAction('skip'),
                              child: const Text('Skip'),
                            ),
                          ] else
                            FilledButton.icon(
                              onPressed: _busy
                                  ? null
                                  : () => _review(_selected.values.toList()),
                              icon: _busy
                                  ? const SizedBox(
                                      width: 18,
                                      height: 18,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                      ),
                                    )
                                  : const Icon(Icons.fact_check_outlined),
                              label: const Text('Review selected'),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),
    );
  }
}
