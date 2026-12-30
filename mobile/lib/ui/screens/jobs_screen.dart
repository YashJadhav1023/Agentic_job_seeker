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

  Widget _refreshButton(JobFilter filter) => NrIconButton(
    tooltip: 'Refresh applications',
    icon: 'refresh-cw',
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
    const stages = <(String, String, String?)>[
      ('to_apply', 'To apply', jobsToApplyGroup),
      ('review', 'Needs review', null),
      ('applied', 'Applied', jobsAppliedGroup),
      ('skipped', 'Skipped', jobsArchivedGroup),
    ];
    final counts = {
      for (final (key, _, status) in stages)
        key: key == 'review'
            ? _reviewTotal()
            : _stageTotal(
                key,
                JobFilter(status: status, runId: _runId, sort: _sort),
              ),
    };
    // The bar scrolls to the selected chip when it is first built, so build it
    // again once the counts have given the chips their final width.
    return KeyedSubtree(
      key: ValueKey('jobs-stages-counted:${!counts.values.contains(null)}'),
      child: NrChipBar<String>(
        key: const ValueKey('jobs-pipeline-pills'),
        items: [
          for (final (key, label, _) in stages)
            NrChipItem(
              key,
              label,
              count: counts[key],
              needsYou: key == 'review',
              key: ValueKey('jobs-stage:$key'),
            ),
        ],
        selected: _reviewStage
            ? 'review'
            : stages
                  .where((s) => s.$1 != 'review' && s.$3 == _status)
                  .firstOrNull
                  ?.$1,
        onSelected: (picked) {
          if (_busy) return;
          _filterChanged(() {
            _reviewStage = picked == 'review';
            _status = stages.firstWhere((s) => s.$1 == picked).$3;
          });
        },
      ),
    );
  }

  /// Quiet text button above the list; keeps its touch target at 48.
  Widget _listAction(String label, VoidCallback? onPressed, {Key? key}) =>
      TextButton(
        key: key,
        style: TextButton.styleFrom(
          padding: const EdgeInsets.symmetric(horizontal: 8),
        ),
        onPressed: _busy ? null : onPressed,
        child: Text(label),
      );

  Widget _sortMenu() {
    const labels = {'newest': 'Newest', 'score': 'Best match'};
    return PopupMenuButton<String>(
      key: const ValueKey('jobs-sort-toggle'),
      enabled: !_busy,
      tooltip: 'Sort jobs',
      initialValue: _sort,
      position: PopupMenuPosition.under,
      color: AppTheme.surfaceOf(context),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        side: BorderSide(color: AppTheme.borderOf(context)),
      ),
      onSelected: (value) => _filterChanged(() => _sort = value),
      itemBuilder: (context) => [
        for (final entry in labels.entries)
          PopupMenuItem(value: entry.key, child: Text(entry.value)),
      ],
      child: Container(
        constraints: const BoxConstraints(minHeight: 48),
        padding: const EdgeInsets.symmetric(horizontal: 8),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              labels[_sort]!,
              style: nrText(
                context,
                size: 14,
                weight: FontWeight.w700,
                color: AppTheme.primaryTextOf(context),
              ),
            ),
            const SizedBox(width: 4),
            LucideIcon(
              'chevron-down',
              size: 16,
              color: AppTheme.primaryTextOf(context),
            ),
          ],
        ),
      ),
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
            padding: nrPagePadding(context, top: 0),
            children: [
              const AttentionBanner(),
              if (visible.isNotEmpty || lowFitCount > 0)
                Wrap(
                  spacing: 12,
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      visible.length == 1
                          ? '1 job needs you'
                          : '${visible.length} jobs need you',
                      key: const ValueKey('review-items-count'),
                      style: nrText(
                        context,
                        size: 14,
                        color: AppTheme.textMutedOf(context),
                      ),
                    ),
                    if (lowFitCount > 0)
                      NrChip(
                        key: const ValueKey('review-hide-low-fit'),
                        label: 'Hide low fit',
                        count: lowFitCount,
                        selected: _hideLowFit,
                        onTap: () => setState(() {
                          _hideLowFit = !_hideLowFit;
                          _reconcileSelectionWith(_visibleReviewJobs(items));
                        }),
                      ),
                  ],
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
                query.isNotEmpty
                    ? _noMatches()
                    : NrEmpty(
                        kind: NrIllustrationKind.done,
                        title: 'Nothing needs you',
                        message: 'If a form asks something new or a site wants you to sign in, it will show up here.',
                        actionLabel: 'Find jobs',
                        onAction: () => context.go('/search'),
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
                      padding: const EdgeInsets.only(top: 12),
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
                                  vertical: 12,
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
                                    AnimatedRotation(
                                      turns: collapsed ? -.25 : 0,
                                      duration: nrMotion(context),
                                      child: LucideIcon(
                                        'chevron-down',
                                        size: 20,
                                        color: AppTheme.textMutedOf(context),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                          if (selectableGroup.isNotEmpty)
                            _listAction(
                              selectLabel,
                              () => setState(() {
                                if (groupAllSelected) {
                                  selectableGroup.keys.forEach(
                                    _selected.remove,
                                  );
                                } else {
                                  _collapsedReviewGroups.remove(need);
                                  _selected.addAll(selectableGroup);
                                }
                              }),
                              key: ValueKey('review-select-all:$need'),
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
                      if (need == 'answer' && groupItems.length > 1)
                        NrListRow(
                          key: const ValueKey('review-answer-all'),
                          icon: 'list-checks',
                          title: 'Answer everything in one list',
                          subtitle: 'The same question is asked only once.',
                          padding: const EdgeInsets.symmetric(vertical: 10),
                          onTap: () => context.push('/questions'),
                        ),
                      for (final job in groupItems.take(shown))
                        JobCard(
                          job: job,
                          selected: _selected.containsKey(jobId(job)),
                          busy: _busy,
                          onSelect: (selected) => _select(job, selected),
                        ),
                      if (remaining > 0 || shown > defaultCap)
                        Padding(
                          padding: const EdgeInsets.only(top: 12),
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

  void _select(Map<String, dynamic> job, bool selected) => setState(() {
    final id = jobId(job);
    if (id == null) return;
    if (selected) {
      _selected[id] = job;
    } else {
      _selected.remove(id);
    }
  });

  Widget _noMatches() => NrEmpty(
    kind: NrIllustrationKind.search,
    title: 'No matches on this page',
    message: 'Try another word, or clear the filter.',
    actionLabel: 'Clear filter',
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
    if (ref.watch(clientProvider) == null) {
      return Scaffold(
        appBar: widget.reviewOnly
            ? AppBar(title: const Text('Needs you'))
            : null,
        body: SafeArea(
          bottom: false,
          child: ContentFrame(
            maxWidth: 960,
            child: ListView(
              padding: nrPagePadding(context),
              children: [
                if (!widget.reviewOnly) ...[
                  const NrScreenHeader(title: 'Jobs'),
                  const SizedBox(height: nrBlockGap),
                ],
                const NotConnectedCard(
                  message: 'Connect your server to see the jobs it found, answer questions and follow your applications.',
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
              title: const Text('Needs you'),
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
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (!widget.reviewOnly) ...[
                      Padding(
                        padding: EdgeInsets.fromLTRB(
                          nrGutter,
                          compactHeight ? 8 : 12,
                          nrGutter,
                          compactHeight ? 4 : 8,
                        ),
                        child: NrScreenHeader(
                          title: 'Jobs',
                          trailing: Row(
                            children: [
                              _refreshButton(filter),
                              const SizedBox(width: 8),
                              NrIconButton(
                                icon: 'plus',
                                tooltip: 'Find jobs',
                                onPressed: () => context.go('/search'),
                              ),
                            ],
                          ),
                        ),
                      ),
                      _stagePills(),
                      if (_runId != null && _runId!.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.fromLTRB(
                            nrGutter,
                            4,
                            nrGutter,
                            0,
                          ),
                          child: Align(
                            alignment: Alignment.centerLeft,
                            child: InputChip(
                              key: const ValueKey('jobs-run-filter'),
                              avatar: const LucideIcon('search', size: 15),
                              label: Text(
                                'Found by search run $_runId',
                                overflow: TextOverflow.ellipsis,
                              ),
                              backgroundColor: AppTheme.primarySoftOf(context),
                              deleteButtonTooltipMessage: 'Show all jobs',
                              onDeleted: _busy
                                  ? null
                                  : () => _filterChanged(() => _runId = null),
                            ),
                          ),
                        ),
                    ] else
                      Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: nrGutter,
                        ),
                        child: Text(
                          'Answer what is missing, sign in where asked, and check anything that was not confirmed.',
                          style: nrText(
                            context,
                            size: 14,
                            color: AppTheme.textMutedOf(context),
                          ),
                        ),
                      ),
                    Padding(
                      padding: EdgeInsets.fromLTRB(
                        nrGutter,
                        compactHeight ? 6 : 8,
                        nrGutter,
                        compactHeight ? 4 : 8,
                      ),
                      child: TapRegion(
                        onTapOutside: _reviewOnly
                            ? (_) =>
                                  FocusManager.instance.primaryFocus?.unfocus()
                            : null,
                        child: NrSearchField(
                          controller: _search,
                          hint: 'Filter this page',
                          onChanged: (_) => _searchChanged(),
                        ),
                      ),
                    ),
                  ],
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
                          padding: nrPagePadding(context, top: 0),
                          children: [
                            if (_lastRuns.isNotEmpty) ...[
                              ApplicationRunsNotice(
                                runIds: _lastRuns,
                                icon: Icons.timelapse_rounded,
                                singleMessage: 'Follow your latest task and review each application outcome.',
                                singleActionLabel: 'View latest task',
                              ),
                              const SizedBox(height: 16),
                            ],
                            if (all.isNotEmpty)
                              Wrap(
                                alignment: WrapAlignment.spaceBetween,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    query.isNotEmpty
                                        ? '${visible.length} match on this page'
                                        : total == null
                                        ? '${all.length} jobs loaded'
                                        : '$start–$end of $total jobs',
                                    style: nrText(
                                      context,
                                      size: 14,
                                      color: AppTheme.textMutedOf(context),
                                    ),
                                  ),
                                  Wrap(
                                    crossAxisAlignment:
                                        WrapCrossAlignment.center,
                                    children: [
                                      _sortMenu(),
                                      if (selectable.isNotEmpty)
                                        _listAction(
                                          allSelected
                                              ? 'Clear selection'
                                              : 'Select all',
                                          () => setState(() {
                                            if (allSelected) {
                                              selectable.keys.forEach(
                                                _selected.remove,
                                              );
                                            } else {
                                              _selected.addAll(selectable);
                                            }
                                          }),
                                        ),
                                    ],
                                  ),
                                ],
                              ),
                            if (visible.isEmpty)
                              query.isNotEmpty
                                  ? _noMatches()
                                  : NrEmpty(
                                      title: switch (_status) {
                                        jobsAppliedGroup =>
                                          'No applications yet',
                                        jobsArchivedGroup =>
                                          'No skipped or closed jobs',
                                        _ => 'No jobs to apply to right now',
                                      },
                                      message: switch (_status) {
                                        jobsAppliedGroup => 'Jobs you applied to or emailed will be listed here.',
                                        jobsArchivedGroup => 'Skipped and closed jobs are kept here so a new search does not bring them back.',
                                        _ => 'Search for roles that fit your profile and they will be listed here.',
                                      },
                                      actionLabel: 'Find jobs',
                                      onAction: () => context.go('/search'),
                                    ),
                            for (final job in visible)
                              JobCard(
                                job: job,
                                selected: _selected.containsKey(jobId(job)),
                                busy: _busy,
                                onSelect: (selected) => _select(job, selected),
                                onReview: () => _review([job]),
                              ),
                            if (_offset > 0 || data['has_more'] == true)
                              Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 16,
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
                                      icon: const LucideIcon('chevron-left'),
                                      label: const Text('Previous page'),
                                    ),
                                    OutlinedButton.icon(
                                      iconAlignment: IconAlignment.end,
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
                                      icon: const LucideIcon('chevron-right'),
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
      bottomNavigationBar: _selected.isEmpty ? null : _selectionBar(),
    );
  }

  /// What can be done with every ticked job.
  Widget _selectionBar() {
    final selected = _selected.values;
    Widget action(String label, NrButtonKind kind, VoidCallback onPressed) =>
        NrButton(
          label: label,
          kind: kind,
          height: 48,
          expand: false,
          busy: _busy && kind == NrButtonKind.primary,
          onPressed: _busy ? null : onPressed,
        );
    return NrActionBar(
      child: ContentFrame(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '${_selected.length} selected',
                    style: nrText(context, size: 16, weight: FontWeight.w700),
                  ),
                ),
                _listAction('Clear', () => setState(_selected.clear)),
              ],
            ),
            const SizedBox(height: 4),
            if (!_reviewOnly)
              NrButton(
                label: 'Review selected',
                icon: 'send',
                busy: _busy,
                onPressed: () => _review(_selected.values.toList()),
              )
            else
              Wrap(
                spacing: 8,
                runSpacing: 8,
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
      ),
    );
  }
}
