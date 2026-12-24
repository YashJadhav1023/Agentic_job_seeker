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
  String? _status;
  String? _runId;
  String _sort = 'newest';
  bool _strongMatch = false;
  int _offset = 0;
  bool _busy = false;
  bool _openedInitialJob = false;
  final _selected = <int, Map<String, dynamic>>{};
  final _requested = <int, String>{};
  List<String> _lastRuns = const [];
  String? _reviewNeedFilter;
  final Set<String> _collapsedReviewGroups = {};
  final Map<String, int> _reviewGroupLimits = {};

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

  /// Server total for one stage (list_jobs `total`), null until loaded.
  int? _stageTotal(JobFilter filter) {
    final total = ref.watch(jobsProvider(filter)).value?['total'];
    return total is num ? total.toInt() : null;
  }

  int? _reviewTotal() {
    final items = ref.watch(reviewProvider).value?['items'] as List?;
    if (items == null) return null;
    return items.whereType<Map>().length;
  }

  Widget _stagePills() {
    final stages = <(String, String, String?, int?, Color)>[
      (
        'all',
        _runId == null ? 'Active' : 'All',
        null,
        _stageTotal(
          JobFilter(activeOnly: _runId == null, runId: _runId, sort: _sort),
        ),
        AppTheme.primaryDeepOf(context),
      ),
      (
        'ready',
        'Ready',
        'scored',
        _stageTotal(JobFilter(status: 'scored', runId: _runId, sort: _sort)),
        AppTheme.nextRoleBlue,
      ),
      (
        'review',
        'Needs Review',
        null,
        _reviewTotal(),
        AppTheme.warnAccentOf(context),
      ),
      (
        'previewed',
        'Drafts',
        'previewed',
        _stageTotal(JobFilter(status: 'previewed', runId: _runId, sort: _sort)),
        AppTheme.lavenderOf(context),
      ),
      (
        'emailed',
        'Emailed',
        'emailed',
        _stageTotal(JobFilter(status: 'emailed', runId: _runId, sort: _sort)),
        AppTheme.primaryDeepOf(context),
      ),
      (
        'applied',
        'Applied',
        'applied',
        _stageTotal(JobFilter(status: 'applied', runId: _runId, sort: _sort)),
        AppTheme.successOf(context),
      ),
      // One Failed tab: technical errors and retryable failures together,
      // each card offering Retry. (Retryable used to be a separate tab.)
      (
        'failed',
        'Failed',
        jobsFailedGroup,
        _stageTotal(
          JobFilter(status: jobsFailedGroup, runId: _runId, sort: _sort),
        ),
        const Color(0xFFDC2626),
      ),
      (
        'archived',
        'Skipped / Closed',
        jobsArchivedGroup,
        _stageTotal(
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
      final current = stages.firstWhere((s) => isOn(s.$1, s.$3), orElse: () => stages.first);
      String caption(String label, int? count) => count == null ? label : '$label ($count)';
      return OutlinedButton.icon(
        key: const ValueKey('jobs-stage-selector'),
        icon: const Icon(Icons.filter_list),
        label: Text(caption(current.$2, current.$4)),
        onPressed: _busy ? null : () async {
          final picked = await showModalBottomSheet<String>(
            context: context,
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
    return Wrap(
      key: const ValueKey('jobs-pipeline-pills'),
      spacing: 6,
      runSpacing: 6,
      children: [
        for (final (key, label, status, count, color) in stages)
          () {
            final on = isOn(key, status);
            final fill = selectedFill(key, color);
            return Semantics(
              selected: on,
              button: true,
              child: Material(
                key: ValueKey('jobs-stage:$key'),
                color: on ? fill : AppTheme.surfaceOf(context),
                shape: StadiumBorder(
                  side: BorderSide(
                    color: on ? Colors.transparent : AppTheme.borderOf(context),
                  ),
                ),
                child: InkWell(
                  customBorder: const StadiumBorder(),
                  onTap: _busy
                      ? null
                      : () => _filterChanged(() {
                          _reviewStage = key == 'review';
                          _status = status;
                        }),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 11,
                      vertical: 6,
                    ),
                    child: Text(
                      count == null ? label : '$label ($count)',
                      style: nrText(
                        context,
                        size: 11.5,
                        weight: FontWeight.w700,
                        color: on
                            ? selectedFg(fill)
                            : AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                ),
              ),
            );
          }(),
      ],
    );
  }

  JobFilter get _filter => JobFilter(
    status: _status,
    minScore: _strongMatch ? 45 : null,
    offset: _offset,
    needsReview: widget.reviewOnly,
    activeOnly: !widget.reviewOnly && !_reviewStage && _status == null && _runId == null,
    runId: _runId,
    sort: _sort,
  );

  @override
  void initState() {
    super.initState();
    _runId = widget.initialRunId;
    if (widget.initialStage == 'review') {
      _reviewStage = true;
      _status = null;
    } else if (widget.initialStage == 'ready') {
      _status = 'scored';
      _reviewStage = false;
    } else if (widget.initialStage == 'failed') {
      _status = jobsFailedGroup;
      _reviewStage = false;
    }
    if (_reviewOnly && widget.initialJobId != null) {
      Future.microtask(() {
        if (mounted) ref.invalidate(reviewProvider);
      });
    }
  }

  @override
  void didUpdateWidget(covariant _JobsView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialJobId != widget.initialJobId ||
        oldWidget.reviewOnly != widget.reviewOnly ||
        oldWidget.initialStage != widget.initialStage) {
      _openedInitialJob = false;
    }
    if (oldWidget.initialStage != widget.initialStage) {
      _reviewStage = widget.initialStage == 'review';
      if (widget.initialStage == 'ready') {
        _status = 'scored';
        _offset = 0;
        _selected.clear();
      } else if (widget.initialStage == 'failed') {
        _status = jobsFailedGroup;
        _offset = 0;
        _selected.clear();
      } else if (!_reviewStage) {
        _status = null;
        _offset = 0;
        _selected.clear();
      } else {
        _status = null;
        _offset = 0;
        _selected.clear();
        if (widget.initialJobId != null) {
          Future.microtask(() {
            if (mounted) ref.invalidate(reviewProvider);
          });
        }
      }
    }
    if (oldWidget.initialRunId != widget.initialRunId) {
      _runId = widget.initialRunId;
      // A run link shows that run's jobs, not the (unfiltered) review inbox.
      if (widget.initialStage != 'review') _reviewStage = false;
      _offset = 0;
      _selected.clear();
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
    if (_reviewOnly && _reviewNeedFilter != null) {
      final data = ref.read(reviewProvider).value;
      if (data != null) {
        final items = (data['items'] as List? ?? const [])
            .whereType<Map>()
            .map((j) => j.cast<String, dynamic>())
            .toList();
        final matched = _visibleReviewJobs(items, applyNeedFilter: false);
        if (!matched.any((j) => _reviewNeedKey(j) == _reviewNeedFilter)) {
          _reviewNeedFilter = null;
        }
      }
    }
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
      showReviewActionFeedback(context, result);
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

  String _reviewChipLabel(String need) => switch (need) {
    'answer' => 'Answers',
    'check_sent' => 'Check sent',
    'naukri_phone' => 'Naukri',
    'indeed_phone' => 'Indeed',
    'company_site' => 'Company site',
    'human_check' => 'Human check',
    'sign_in' => 'Sign in',
    'error' => 'Errors',
    _ => need.replaceAll('_', ' '),
  };

  String _reviewNeedKey(Map<String, dynamic> item) =>
      naukriPhoneUrl(item) != null
      ? 'naukri_phone'
      : indeedPhoneUrl(item) != null
      ? 'indeed_phone'
      : jobText(item, 'need', 'error');

  List<Map<String, dynamic>> _visibleReviewJobs(
    List<Map<String, dynamic>> items, {
    bool applyNeedFilter = true,
  }) {
    final query = _search.text.trim().toLowerCase();
    final matched = items
        .where(
          (job) =>
              query.isEmpty ||
              [
                'title',
                'company',
                'reason',
                'detail',
                'platform',
                'location',
              ].any((key) => jobText(job, key).toLowerCase().contains(query)),
        )
        .toList();
    if (!applyNeedFilter || _reviewNeedFilter == null) return matched;
    final filtered = matched
        .where((job) => _reviewNeedKey(job) == _reviewNeedFilter)
        .toList();
    return filtered.isEmpty ? matched : filtered;
  }

  void _reconcileCurrentSelection() {
    final selectable = _eligibleVisibleMap();
    if (selectable == null) return;
    _reconcileSelectableMap(selectable);
  }

  void _reconcileSelectableMap(Map<int, Map<String, dynamic>> selectable) {
    // A refreshed attempt requires a new selection before resolving its hold.
    _selected.removeWhere((id, old) =>
        !selectable.containsKey(id) ||
        (old['need'] == 'check_sent' && old['task_id'] != selectable[id]?['task_id']));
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
    if (_reviewNeedFilter != null) {
      final matched = _visibleReviewJobs(items, applyNeedFilter: false);
      if (!matched.any((j) => _reviewNeedKey(j) == _reviewNeedFilter)) {
        _reviewNeedFilter = null;
      }
    }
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
        final queryMatched = _visibleReviewJobs(items, applyNeedFilter: false);
        final allGrouped = <String, List<Map<String, dynamic>>>{};
        for (final item in queryMatched) {
          allGrouped.putIfAbsent(_reviewNeedKey(item), () => []).add(item);
        }
        final orderedAllNeeds = [
          ...reviewNeedOrder.where(allGrouped.containsKey),
          ...allGrouped.keys.where((k) => !reviewNeedOrder.contains(k)),
        ];
        final activeNeedFilter =
            _reviewNeedFilter != null && allGrouped.containsKey(_reviewNeedFilter)
            ? _reviewNeedFilter
            : null;
        final visible = activeNeedFilter == null
            ? queryMatched
            : (allGrouped[activeNeedFilter] ?? const []);
        final grouped = <String, List<Map<String, dynamic>>>{
          if (activeNeedFilter == null)
            ...allGrouped
          else
            activeNeedFilter: visible,
        };
        final orderedNeeds = activeNeedFilter == null
            ? orderedAllNeeds
            : [activeNeedFilter];
        final defaultCap = activeNeedFilter == null ? 5 : 15;

        return RefreshIndicator(
          onRefresh: () async {
            await ref.refresh(reviewProvider.future).then<void>((_) {});
          },
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(nrGutter, 0, nrGutter, 28),
            children: [
              const AttentionBanner(),
              if (queryMatched.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    '${queryMatched.length} review ${queryMatched.length == 1 ? 'item' : 'items'}',
                    key: const ValueKey('review-items-count'),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
              if (orderedAllNeeds.length > 1) ...[
                const SizedBox(height: 6),
                SingleChildScrollView(
                  key: const ValueKey('review-category-chips'),
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: ChoiceChip(
                          key: const ValueKey('review-chip:all'),
                          label: Text('All (${queryMatched.length})'),
                          selected: activeNeedFilter == null,
                          visualDensity: VisualDensity.compact,
                          onSelected: (_) => setState(() {
                            _reviewNeedFilter = null;
                            _reconcileSelectionWith(queryMatched);
                          }),
                        ),
                      ),
                      for (final need in orderedAllNeeds)
                        Padding(
                          padding: const EdgeInsets.only(right: 6),
                          child: ChoiceChip(
                            key: ValueKey('review-chip:$need'),
                            label: Text(
                              '${_reviewChipLabel(need)} (${allGrouped[need]!.length})',
                            ),
                            selected: activeNeedFilter == need,
                            visualDensity: VisualDensity.compact,
                            onSelected: (_) => setState(() {
                              _reviewNeedFilter =
                                  activeNeedFilter == need ? null : need;
                              _collapsedReviewGroups.remove(need);
                              final nextVisible = _reviewNeedFilter == null
                                  ? queryMatched
                                  : (allGrouped[_reviewNeedFilter] ?? const []);
                              _reconcileSelectionWith(nextVisible);
                            }),
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 6),
              ],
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
                    final splitCompanyGroup = need == 'company_site' &&
                        (allGrouped.containsKey('naukri_phone') ||
                            allGrouped.containsKey('indeed_phone'));
                    final count = query.isEmpty && !splitCompanyGroup && counts[need] is num
                        ? (counts[need] as num).toInt()
                        : groupItems.length;
                    final collapsed = _collapsedReviewGroups.contains(need);
                    return InkWell(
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
                        padding: const EdgeInsets.fromLTRB(4, 10, 4, 6),
                        child: Row(
                          children: [
                            Expanded(
                              child: SectionHeader(
                                title: '${reviewNeedLabel(need)} ($count)',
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
                    );
                  },
                ),
                if (!_collapsedReviewGroups.contains(need)) ...() {
                  final groupItems = grouped[need]!;
                  final limit = _reviewGroupLimits[need] ?? defaultCap;
                  final shown = limit < groupItems.length ? limit : groupItems.length;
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
                                  _reviewGroupLimits[need] = groupItems.length;
                                }),
                                child: Text('Show all (${groupItems.length})'),
                              ),
                            if (shown > defaultCap)
                              TextButton(
                                key: ValueKey('review-less:$need'),
                                onPressed: () => setState(() {
                                  _reviewGroupLimits.remove(need);
                                  for (final hidden in groupItems.skip(defaultCap)) {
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

  void _maybeOpenInitialJob(Map<String, dynamic> data) {
    if (!_reviewOnly ||
        widget.initialJobId == null ||
        _openedInitialJob) {
      return;
    }
    _openedInitialJob = true;
    final items = (data['items'] as List? ?? const []).whereType<Map>().map(
      (j) => j.cast<String, dynamic>(),
    );
    final match = items
        .where(
          (j) =>
              jobId(j) == widget.initialJobId &&
              (widget.initialTaskId == null ||
                  j['task_id'] == widget.initialTaskId ||
                  items.where((x) => jobId(x) == widget.initialJobId).length ==
                      1),
        )
        .firstOrNull;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (match != null) {
        showJobDetails(context, match);
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              'Job #${widget.initialJobId} has no pending review questions right now.',
            ),
          ),
        );
      }
    });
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
                    subtitle: 'Answer once — future matches autofill automatically',
                  ),
                  const SizedBox(height: nrBlockGap),
                ],
                const NotConnectedCard(
                  message:
                      'Connect your server to view saved jobs, review pending questions, and track applications.',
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
          if (!next.isLoading) _maybeOpenInitialJob(next.value);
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
    final reviewResult = _reviewOnly ? ref.watch(reviewProvider) : null;
    if (reviewResult is AsyncData<Map<String, dynamic>> &&
        !reviewResult.isLoading) {
      _maybeOpenInitialJob(reviewResult.value);
    }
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
                  padding: const EdgeInsets.fromLTRB(nrGutter, 12, nrGutter, 0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (!widget.reviewOnly) ...[
                        NrScreenHeader(
                          title: 'Jobs Pipeline',
                          subtitle: 'Answer once — future matches autofill automatically',
                        ),
                        const SizedBox(height: 14),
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
                        const SizedBox(height: 12),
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
                      if (!_reviewOnly)
                        Theme(
                          data: Theme.of(context)
                              .copyWith(dividerColor: Colors.transparent),
                          child: ExpansionTile(
                            dense: true,
                            visualDensity: VisualDensity.compact,
                            tilePadding: EdgeInsets.zero,
                            title: Text(
                              'Filters',
                              style: nrText(
                                context,
                                size: 12.5,
                                weight: FontWeight.w700,
                                color: AppTheme.textSecondaryOf(context),
                              ),
                            ),
                            subtitle: _status == null && !_strongMatch
                                ? null
                                : Text(
                                    [
                                      if (_status != null)
                                        statusLabel(_status!),
                                      if (_strongMatch) 'Match score 45+',
                                    ].join(' · '),
                                  ),
                            childrenPadding: const EdgeInsets.fromLTRB(
                              0,
                              8,
                              0,
                              12,
                            ),
                            children: [
                              DropdownButtonFormField<String>(
                                initialValue: _status ?? 'all',
                                key: ValueKey('jobs-status:${_status ?? 'all'}'),
                                decoration: const InputDecoration(
                                  labelText: 'Application status',
                                ),
                                isExpanded: true,
                                items: [
                                  const DropdownMenuItem(
                                    value: 'all',
                                    child: Text('All statuses'),
                                  ),
                                  for (final value in const [
                                    'new',
                                    'scored',
                                    'queued',
                                    'applied',
                                    'form_unconfirmed',
                                    'requires_input',
                                    'login_required',
                                    'needs_review',
                                    'retryable',
                                    'closed',
                                    'previewed',
                                    'emailed',
                                    'replied',
                                    'no_contact',
                                    'skip',
                                    'error',
                                  ])
                                    DropdownMenuItem(
                                      value: value,
                                      child: Text(statusLabel(value)),
                                    ),
                                  const DropdownMenuItem(
                                    value: jobsFailedGroup,
                                    child: Text('Failed or retryable'),
                                  ),
                                  const DropdownMenuItem(
                                    value: jobsArchivedGroup,
                                    child: Text('Skipped / Closed'),
                                  ),
                                ],
                                onChanged: _busy
                                    ? null
                                    : (value) => _filterChanged(
                                        () => _status = value == 'all'
                                            ? null
                                            : value,
                                      ),
                              ),
                              const SizedBox(height: 8),
                              SwitchListTile(
                                contentPadding: EdgeInsets.zero,
                                title: const Text('Match score at least 45'),
                                subtitle: const Text(
                                  'A score helps prioritize review; it does not verify eligibility.',
                                ),
                                value: _strongMatch,
                                onChanged: _busy
                                    ? null
                                    : (value) => _filterChanged(
                                        () => _strongMatch = value,
                                      ),
                              ),
                            ],
                          ),
                        )
                      else
                        const SizedBox(height: 12),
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
                                    materialTapTargetSize:
                                        MaterialTapTargetSize.shrinkWrap,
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
                                        'previewed' => 'No draft previews yet',
                                        'emailed' => 'No emailed applications yet',
                                        'applied' => 'No applied jobs yet',
                                        jobsFailedGroup || 'failed' || 'error' || 'retryable' => 'No failed applications',
                                        jobsArchivedGroup => 'No skipped or closed jobs',
                                        'scored' => 'No ready jobs right now',
                                        _ => 'Your next opportunity starts here',
                                      },
                                message: query.isNotEmpty
                                    ? 'Try another keyword or clear the filter.'
                                    : _reviewOnly
                                    ? 'Any sign-in requests or missing answers will appear above.'
                                    : switch (_status) {
                                        'previewed' => 'Run a preview search or review a job in preview mode to save a draft here.',
                                        'emailed' => 'Applications sent to recruiters by email will appear here.',
                                        'applied' => 'Confirmed applications you submit will appear here.',
                                        jobsFailedGroup || 'failed' || 'error' || 'retryable' => 'Great news — nothing is stuck in a failed state.',
                                        jobsArchivedGroup => 'Skipped and closed postings are kept here so future searches do not re-add them.',
                                        'scored' => 'Run Search & Discover to find new matching roles.',
                                        _ => 'Discover jobs that match your profile, then review the ones you want to pursue.',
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
                padding: const EdgeInsets.all(16),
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
