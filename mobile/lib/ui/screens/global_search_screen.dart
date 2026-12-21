import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart';
import 'tool_run_screen.dart' show requireClientFrom;

const _boards = [
  ('linkedin', 'LinkedIn'),
  ('indeed', 'Indeed'),
  ('naukri', 'Naukri'),
  ('google', 'Google Jobs'),
  ('glassdoor', 'Glassdoor'),
];

enum _Phase { form, searching, results }

class GlobalSearchScreen extends ConsumerStatefulWidget {
  const GlobalSearchScreen({super.key, this.now = DateTime.now});

  final DateTime Function() now;

  @override
  ConsumerState<GlobalSearchScreen> createState() => _GlobalSearchScreenState();
}

class _GlobalSearchScreenState extends ConsumerState<GlobalSearchScreen>
    with WidgetsBindingObserver {
  final _query = TextEditingController();
  final _location = TextEditingController();
  final _cities = <String>[];
  final _sites = <String>{'linkedin', 'indeed', 'naukri', 'google'};
  bool _autoApply = false;
  bool _preview = true;
  bool _applying = false;
  bool _polling = false;
  bool _foreground = true;
  bool _visible = true;
  int _generation = 0;
  _Phase _phase = _Phase.form;
  String? _runId;
  List<String> _applyRuns = const [];
  String? _error;
  String? _searchWarning;
  final _retryUntilBySite = <String, DateTime>{};
  bool _retryDeadlinesRecorded = false;
  Map<String, dynamic>? _run;
  List<Map<String, dynamic>> _jobs = [];
  final _picked = <int>{};
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadCities();
  }

  Future<void> _loadCities() async {
    try {
      final response = await requireClientFrom(ref).profile();
      final locations =
          (((response['profile'] as Map?)?['search'] as Map?)?['locations']
              as List?) ??
          const [];
      if (!mounted || _cities.isNotEmpty) return;
      setState(
        () => _cities.addAll(
          locations.map((e) => '$e').where((e) => e.trim().isNotEmpty),
        ),
      );
    } catch (_) {
      // The form remains usable when profile loading is unavailable.
    }
  }

  void _addCities() {
    setState(() {
      for (final value in _location.text.split(',')) {
        final city = value.trim();
        if (city.isNotEmpty &&
            !_cities.any((c) => c.toLowerCase() == city.toLowerCase())) {
          _cities.add(city);
        }
      }
      _location.clear();
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground && _phase == _Phase.searching) _poll();
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _query.dispose();
    _location.dispose();
    super.dispose();
  }

  Future<bool> _confirmAutomaticApply() async =>
      await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Apply to new matches automatically?'),
          content: const Text(
            'This search can submit forms and send application emails for matching jobs using your saved resume and profile. You can follow the actual outcome of each application in Progress.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Keep reviewing'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Confirm live search'),
            ),
          ],
        ),
      ) ??
      false;

  Future<void> _search() async {
    if (_phase == _Phase.searching) return;
    if (_sites.isEmpty) {
      setState(() => _error = 'Choose at least one job board.');
      showLaunchError(context, 'Pick at least one job board');
      return;
    }
    final now = widget.now();
    var remaining = Duration.zero;
    for (final site in _sites) {
      final until = _retryUntilBySite[site];
      if (until == null) continue;
      final siteRemaining = until.difference(now);
      if (siteRemaining > remaining) remaining = siteRemaining;
    }
    if (remaining > Duration.zero) {
      final minutes = (remaining.inMilliseconds / 60000).ceil().clamp(
        1,
        1 << 31,
      );
      showLaunchError(
        context,
        'Try again in $minutes min. A search provider requested a wait.',
      );
      return;
    }
    if (_location.text.trim().isNotEmpty) _addCities();
    if (_autoApply && !_preview && !await _confirmAutomaticApply()) return;
    if (!mounted) return;
    final generation = ++_generation;
    _timer?.cancel();
    setState(() {
      _phase = _Phase.searching;
      _error = null;
      _searchWarning = null;
      _run = null;
      _runId = null;
      _retryDeadlinesRecorded = false;
      _applyRuns = const [];
      _picked.clear();
      _jobs = [];
    });
    try {
      final result = await requireClientFrom(ref).call('global_search', {
        if (_query.text.trim().isNotEmpty) 'query': _query.text.trim(),
        if (_cities.isNotEmpty) 'locations': _cities.toList(),
        'sites': _sites.toList(),
        'auto_apply': _autoApply,
        'dry_run': _preview,
      });
      if (!mounted || generation != _generation) return;
      if (result.isError || result.runId == null) {
        throw ApiException(result.error ?? 'Search could not be started.');
      }
      setState(() => _runId = result.runId);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      _timer = Timer.periodic(const Duration(seconds: 4), (_) => _poll());
      await _poll();
    } catch (error) {
      if (mounted && generation == _generation) {
        setState(() {
          _error = stopRefusalMessage(error) ?? '$error';
          _phase = _Phase.form;
        });
      }
    }
  }

  Future<void> _poll() async {
    final id = _runId;
    final generation = _generation;
    if (!mounted || id == null || _polling || !_foreground || !_visible) return;
    _polling = true;
    try {
      final run = await requireClientFrom(ref).run(id, tail: 12);
      if (!mounted || generation != _generation) return;
      setState(() {
        _run = run;
        _error = null;
      });
      if (run['queued'] != true && run['running'] != true) {
        _timer?.cancel();
        if (run['state'] == 'ok' || run['state'] == 'failed') {
          await _loadResults(id, generation);
        } else {
          setState(() {
            _error =
                'Search ${statusLabel('${run['state'] ?? 'stopped'}').toLowerCase()}. Open Progress for details, then try again.';
            _phase = _Phase.form;
          });
        }
      }
    } catch (error) {
      if (mounted && generation == _generation) {
        setState(() => _error = 'Progress is temporarily unavailable: $error');
      }
    } finally {
      _polling = false;
    }
  }

  Future<void> _loadResults(String id, int generation) async {
    final result = await requireClientFrom(ref)
        .call('search_results', {'run_id': id});
    if (!mounted || generation != _generation) return;
    if (_run?['state'] == 'failed' &&
        result.isError &&
        result.error == 'no results yet') {
      setState(() {
        _error =
            'Search failed before saving results. Open Progress for details, then try again.';
        _phase = _Phase.form;
      });
      return;
    }
    if (result.result is! Map) {
      throw ApiException(result.error ?? 'Search results could not be loaded.');
    }
    final data = (result.result as Map).cast<String, dynamic>();
    final status = data['search_status'];
    final details = _providerFailureMessage(data);
    if (status != 'failed' && result.isError) {
      throw ApiException(result.error ?? 'Search results could not be loaded.');
    }
    final automatic = data['auto_apply'] is Map
        ? (data['auto_apply'] as Map).cast<String, dynamic>()
        : null;
    final autoRunIds = automatic == null
        ? const <String>[]
        : ApplicationLaunch.fromResult(automatic, const []).runIds;
    final refusal = automatic?['error'];
    final refusalMessage = refusal == null
        ? null
        : stopRefusalMessage(refusal) ?? '$refusal';
    if (status == 'failed') {
      final failure = details.isEmpty
          ? (result.error ?? 'No provider completed the search.')
          : details;
      setState(() {
        _error =
            'Search failed. $failure'
            '${refusalMessage == null ? '' : '\n$refusalMessage'}';
        _phase = _Phase.form;
      });
      return;
    }
    setState(() {
      _jobs = (data['jobs'] as List? ?? const [])
          .whereType<Map>()
          .map((j) => j.cast<String, dynamic>())
          .toList();
      _picked.retainAll(
        _jobs.where(canSelectJob).map(jobId).whereType<int>(),
      );
      _phase = _Phase.results;
      _error = refusalMessage;
      _searchWarning = status == 'partial'
          ? 'Partial search results. Some boards could not complete the search.'
                '${details.isEmpty ? '' : ' $details'}'
          : null;
      if (_applyRuns.isEmpty && autoRunIds.isNotEmpty) {
        _applyRuns = autoRunIds;
      }
    });
    ref.invalidate(jobsProvider);
  }

  String _providerFailureMessage(Map<String, dynamic> data) {
    final outcomes = data['provider_outcomes'];
    if (outcomes is! List) return '';
    final messages = <String>{};
    // Refreshes re-read the same provider outcomes for this run.
    final responseTime = _retryDeadlinesRecorded
        ? null
        : DateTime.tryParse('${data['finished'] ?? ''}') ?? widget.now();
    for (final outcome in outcomes.whereType<Map>()) {
      if (outcome['status'] != 'failed' && outcome['status'] != 'partial') {
        continue;
      }
      final site = '${outcome['site'] ?? ''}'.toLowerCase();
      final board = _boards.where((b) => b.$1 == site).firstOrNull?.$2 ?? site;
      final reason =
          '${outcome['error'] ?? 'Provider did not complete the search'}';
      final normalized = reason.toLowerCase().replaceAll(RegExp(r'[_-]'), ' ');
      final retry =
          int.tryParse('${outcome['retry_after_seconds'] ?? ''}') ??
          int.tryParse(
            RegExp(
                  r'retry[- ]after\s*[:=]?\s*(\d+)',
                  caseSensitive: false,
                ).firstMatch(reason)?.group(1) ??
                '',
          ) ??
          0;
      if (retry > 0 && responseTime != null) {
        final until = responseTime.add(Duration(seconds: retry));
        final previous = _retryUntilBySite[site];
        if (previous == null || until.isAfter(previous)) {
          _retryUntilBySite[site] = until;
        }
      }
      final limited =
          normalized.contains('rate limit') ||
          normalized.contains('throttl') ||
          RegExp(r'\b(429|406)\b').hasMatch(normalized);
      final timeout =
          normalized.contains('timeout') || normalized.contains('timed out');
      final wait = retry > 0
          ? 'Try again in ${(retry / 60).ceil()} min.'
          : limited
          ? 'Wait until the provider lifts its rate limit before retrying.'
          : timeout
          ? 'Try again in 1 min.'
          : 'Check the provider before retrying.';
      messages.add(
        '$board: ${limited
            ? 'rate limit'
            : timeout
            ? 'network timeout'
            : reason}. $wait',
      );
    }
    _retryDeadlinesRecorded = true;
    return messages.join('\n');
  }

  Future<void> _apply(List<Map<String, dynamic>> selected) async {
    final ids = selected.map(jobId).whereType<int>().toList();
    if (_applying || ids.isEmpty || exceedsSelectionLimit(context, ids)) return;
    setState(() => _applying = true);
    try {
      final preview = await reviewApplications(
        context,
        selected,
        preview: _preview,
      );
      if (!mounted || preview == null) return;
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
          _applyRuns = launch.runIds;
        }
        _picked.removeAll(launch.acceptedIds);
        _jobs = _jobs.map((job) {
          final id = jobId(job);
          final jobRunId = id == null ? null : launch.runIdFor(id);
          if (id != null &&
              launch.acceptedIds.contains(id) &&
              jobRunId != null &&
              jobRunId.isNotEmpty) {
            return {
              ...job,
              'application_state': 'queued',
              'active_run_id': jobRunId,
            };
          }
          return job;
        }).toList();
      });
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      ref.invalidate(jobsProvider);
      showApplicationLaunchFeedback(
        context,
        launch,
        selected,
        preview: preview,
        runId: result.runId,
      );
    } catch (error) {
      if (mounted) {
        showLaunchError(context, error);
      }
    } finally {
      if (mounted) setState(() => _applying = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    _visible = TickerMode.valuesOf(context).enabled;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Search Jobs'),
        actions: [
          if (_phase == _Phase.results)
            TextButton.icon(
              onPressed: _applying
                  ? null
                  : () {
                      _timer?.cancel();
                      ++_generation;
                      setState(() {
                        _phase = _Phase.form;
                        _error = null;
                      });
                    },
              icon: const Icon(Icons.add_rounded, size: 18),
              label: const Text('New search'),
            ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: switch (_phase) {
          _Phase.form => Column(
            children: [
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
                  child: InfoNotice(message: _error!, attention: true),
                ),
              Expanded(child: _form()),
            ],
          ),
          _Phase.searching => _searching(),
          _Phase.results => _results(),
        },
      ),
    );
  }

  Widget _form() => ListView(
    key: const ValueKey('search-form'),
    padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
    children: [
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        key: const ValueKey('search-mode-bar'),
        child: Row(
          children: [
            ChoiceChip(
              key: const ValueKey('search-mode:jobs'),
              label: const Text('Jobs'),
              selected: true,
              onSelected: (_) {},
            ),
            const SizedBox(width: 8),
            ActionChip(
              key: const ValueKey('search-mode:hr'),
              avatar: const Icon(Icons.person_search_outlined, size: 18),
              label: const Text('HR Emails'),
              onPressed: () => context.push('/tools/find_hr_emails'),
            ),
            const SizedBox(width: 8),
            ActionChip(
              key: const ValueKey('search-mode:career'),
              avatar: const Icon(Icons.domain_outlined, size: 18),
              label: const Text('Career Scan'),
              onPressed: () => context.push('/tools/career_scan'),
            ),
            const SizedBox(width: 8),
            ActionChip(
              key: const ValueKey('search-mode:posts'),
              avatar: const Icon(Icons.feed_outlined, size: 18),
              label: const Text('Hiring Posts'),
              onPressed: () => context.push(
                '/tools/scan_hiring_posts',
                extra: {'auto_apply': false, 'dry_run': true},
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: 16),
      Text(
        'Find your next\nright-fit role.',
        style: Theme.of(context).textTheme.displaySmall,
      ),
      const SizedBox(height: 12),
      const Text(
        'Search across boards, compare matches to your resume, then choose the applications you want to pursue.',
      ),
      const SizedBox(height: 28),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'What are you looking for?',
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 20),
              TextField(
                controller: _query,
                textInputAction: TextInputAction.next,
                decoration: const InputDecoration(
                  labelText: 'Role or keywords',
                  hintText: 'For example, Flutter developer',
                  helperText: 'Leave empty to use roles from your profile.',
                  helperMaxLines: 2,
                  prefixIcon: Icon(Icons.work_outline_rounded),
                ),
              ),
              const SizedBox(height: 20),
              TextField(
                controller: _location,
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _addCities(),
                decoration: InputDecoration(
                  labelText: 'City or Remote',
                  helperText: 'Add several locations, separated by commas.',
                  helperMaxLines: 2,
                  prefixIcon: const Icon(Icons.place_outlined),
                  suffixIcon: IconButton(
                    tooltip: 'Add location',
                    onPressed: _addCities,
                    icon: const Icon(Icons.add_rounded),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                children: [
                  for (final city in _cities)
                    InputChip(
                      label: Text(city),
                      onDeleted: () => setState(() => _cities.remove(city)),
                    ),
                ],
              ),
              if (_cities.isEmpty)
                const Text(
                  'Your profile locations will be used when available. Add a location to make the search specific.',
                ),
              const SizedBox(height: 20),
              Text(
                'Search these boards',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final (id, name) in _boards)
                    FilterChip(
                      label: Text(name),
                      selected: _sites.contains(id),
                      onSelected: (selected) => setState(
                        () => selected ? _sites.add(id) : _sites.remove(id),
                      ),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      ExpansionTile(
        title: const Text('Application preferences'),
        subtitle: Text(
          _autoApply
              ? (_preview
                    ? 'Prepare matching applications in preview'
                    : 'Apply to matching jobs live')
              : 'Review matches before applying',
        ),
        children: [
          SwitchListTile(
            title: const Text('Prepare matching applications automatically'),
            subtitle: const Text(
              'Optional. The default search lets you choose jobs first.',
            ),
            value: _autoApply,
            onChanged: (value) => setState(() => _autoApply = value),
          ),
          if (_autoApply)
            SwitchListTile(
              title: const Text('Preview only'),
              value: _preview,
              subtitle: Text(
                _preview
                    ? 'Nothing is sent or submitted.'
                    : 'Live applications require confirmation before search.',
              ),
              onChanged: (value) => setState(() => _preview = value),
            ),
        ],
      ),
      if (_error != null && _runId != null)
        TextButton(
          onPressed: () =>
              context.push('/runs/${Uri.encodeComponent(_runId!)}'),
          child: const Text('View search progress'),
        ),
      const SizedBox(height: 20),
      FilledButton.icon(
        onPressed: _search,
        icon: const Icon(Icons.search_rounded),
        label: Text(
          _autoApply
              ? (_preview
                    ? 'Search and prepare previews'
                    : 'Search and apply live')
              : 'Find matching jobs',
        ),
      ),
    ],
  );

  Widget _searching() {
    final queued = _run?['queued'] == true || _run?['state'] == 'queued';
    return ListView(
      key: const ValueKey('search-progress'),
      padding: const EdgeInsets.all(24),
      children: [
        const SizedBox(height: 32),
        const Center(
          child: SizedBox(
            width: 52,
            height: 52,
            child: CircularProgressIndicator(strokeWidth: 3),
          ),
        ),
        const SizedBox(height: 32),
        Text(
          queued
              ? 'Your search is queued.'
              : 'Looking for your next opportunity.',
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 12),
        Text(
          queued ? 'It will begin when the server is ready.' : 'Searching selected boards and comparing results with your profile.',
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 28),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _query.text.trim().isEmpty
                      ? 'Roles from your profile'
                      : _query.text.trim(),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 8),
                Text(
                  _cities.isEmpty ? 'Profile locations' : _cities.join(' · '),
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final (_, name) in _boards.where(
                      (b) => _sites.contains(b.$1),
                    ))
                      StatusChip(name),
                  ],
                ),
              ],
            ),
          ),
        ),
        if (_error != null) ...[
          const SizedBox(height: 16),
          InfoNotice(message: _error!, attention: true),
        ],
        if (_error != null)
          TextButton(
            onPressed: _poll,
            child: const Text('Retry progress update'),
          ),
        const SizedBox(height: 20),
        if (_runId != null)
          OutlinedButton.icon(
            onPressed: () =>
                context.push('/runs/${Uri.encodeComponent(_runId!)}'),
            icon: const Icon(Icons.timelapse_rounded),
            label: const Text('View search progress'),
          ),
        const SizedBox(height: 12),
        const Text(
          'You can leave this screen while the search continues on your server.',
          textAlign: TextAlign.center,
        ),
      ],
    );
  }

  Widget _results() {
    final ready = _jobs.where(canApplyToJob).toList();
    return RefreshIndicator(
      onRefresh: () async {
        try {
          await _loadResults(_runId!, _generation);
        } catch (error) {
          if (mounted) setState(() => _error = '$error');
        }
      },
      child: ListView(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
        children: [
          Text(
            '${_jobs.length} opportunities to explore',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 8),
          const Text(
            'Review the original posting and your match details before applying. Pull down to refresh application outcomes.',
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _error!, attention: true),
          ],
          if (_searchWarning != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _searchWarning!, attention: true),
          ],
          const SizedBox(height: 16),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              OutlinedButton(
                onPressed: ready.isEmpty || _applying
                    ? null
                    : () => setState(() {
                        _picked
                          ..clear()
                          ..addAll(ready.map(jobId).whereType<int>());
                      }),
                child: const Text('Select available'),
              ),
              if (_picked.isNotEmpty)
                TextButton(
                  onPressed: _applying ? null : () => setState(_picked.clear),
                  child: const Text('Clear'),
                ),
              FilledButton.icon(
                onPressed: _picked.isEmpty || _applying
                    ? null
                    : () => _apply(
                        _jobs
                            .where((job) => _picked.contains(jobId(job)))
                            .toList(),
                      ),
                icon: _applying
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.fact_check_outlined),
                label: Text('Review selected (${_picked.length})'),
              ),
            ],
          ),
          if (_applyRuns.isNotEmpty) ...[
            const SizedBox(height: 16),
            ApplicationRunsNotice(
              runIds: _applyRuns,
              singleMessage:
                  'An application task has started. Each job will show its actual outcome when confirmed.',
              singleActionLabel: 'Follow application progress',
            ),
          ],
          const SizedBox(height: 20),
          if (_jobs.isEmpty)
            const EmptyState(
              icon: Icons.search_off_rounded,
              title: 'No matches this time',
              message: 'Try a different title, another location or more job boards. Your profile filters may also narrow the results.',
            ),
          for (final job in _jobs)
            Padding(
              padding: const EdgeInsets.only(bottom: 14),
              child: JobCard(
                job: job,
                selected: _picked.contains(jobId(job)),
                busy: _applying,
                onSelect: (selected) => setState(() {
                  final id = jobId(job);
                  if (id == null) return;
                  selected ? _picked.add(id) : _picked.remove(id);
                }),
                onReview: () => _apply([job]),
              ),
            ),
        ],
      ),
    );
  }
}
