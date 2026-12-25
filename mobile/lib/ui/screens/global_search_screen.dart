import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'career_page_finder_section.dart';
import 'tool_run_screen.dart' show requireClientFrom;
import 'whatsapp_screen.dart' show whatsappGatewayMessage, whatsappProvider;

const _boards = [
  ('linkedin', 'LinkedIn'),
  ('indeed', 'Indeed'),
  ('naukri', 'Naukri'),
  ('google', 'Google Jobs'),
  ('glassdoor', 'Glassdoor'),
];

enum _Phase { form, searching, results }

enum _SearchMode { boards, career, posts, hr }

class GlobalSearchScreen extends ConsumerStatefulWidget {
  const GlobalSearchScreen({
    super.key,
    this.now = DateTime.now,
    this.initialMode,
  });

  final DateTime Function() now;
  final String? initialMode;

  @override
  ConsumerState<GlobalSearchScreen> createState() => _GlobalSearchScreenState();
}

_SearchMode _parseSearchMode(String? raw) => switch (raw?.toLowerCase()) {
  'career' => _SearchMode.career,
  'posts' => _SearchMode.posts,
  'hr' => _SearchMode.hr,
  _ => _SearchMode.boards,
};

class _GlobalSearchScreenState extends ConsumerState<GlobalSearchScreen>
    with WidgetsBindingObserver {
  final _query = TextEditingController();
  final _location = TextEditingController();
  final _company = TextEditingController();
  final _careerCompanies = TextEditingController();
  final _postKeywords = TextEditingController();
  final _postLocations = TextEditingController();
  _SearchMode _mode = _SearchMode.boards;
  final _cities = <String>[];
  final _sites = <String>{'linkedin', 'indeed', 'naukri'};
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
    _mode = _parseSearchMode(widget.initialMode);
    WidgetsBinding.instance.addObserver(this);
    if (ref.read(clientProvider) != null) _loadCities();
  }

  @override
  void didUpdateWidget(covariant GlobalSearchScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialMode != oldWidget.initialMode &&
        widget.initialMode != null) {
      setState(() => _mode = _parseSearchMode(widget.initialMode));
    }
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
    _company.dispose();
    _careerCompanies.dispose();
    _postKeywords.dispose();
    _postLocations.dispose();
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
        _error = 'Search failed before saving results. Open Progress for details, then try again.';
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
      _picked.retainAll(_jobs.where(canSelectJob).map(jobId).whereType<int>());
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
    final configured = ref.watch(clientProvider) != null;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 960,
          child: !configured
              ? ListView(
                  padding: nrScreenPadding,
                  children: [
                    _header(),
                    const SizedBox(height: nrBlockGap),
                    const NotConnectedCard(
                      message:
                          'Connect your server to search job boards, career sites, hiring posts, and HR emails.',
                    ),
                  ],
                )
              : switch (_phase) {
                  _Phase.form => Column(
                    children: [
                      // Pinned so it stays visible after scrolling to the button.
                      if (_error != null && _mode == _SearchMode.boards)
                        Padding(
                          padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                          child: InfoNotice(message: _error!, attention: true),
                        ),
                      Expanded(child: _form()),
                    ],
                  ),
                  _Phase.searching => _searching(),
                  _Phase.results => _results(),
                },
        ),
      ),
    );
  }

  Widget _header({Widget? trailing}) => NrScreenHeader(
    title: 'Search & Discover',
    subtitle: switch (_mode) {
      _SearchMode.boards => 'Find your next right-fit role across boards.',
      _SearchMode.career => 'Scan company career pages directly.',
      _SearchMode.posts => 'Find recent LinkedIn hiring posts.',
      _SearchMode.hr => 'Discover & reach HR contacts directly.',
    },
    trailing: trailing,
  );

  void _newSearch() {
    _timer?.cancel();
    ++_generation;
    setState(() {
      _phase = _Phase.form;
      _error = null;
    });
  }

  Widget _modeBar() {
    const items = <(_SearchMode, String, String)>[
      (_SearchMode.boards, 'Boards', 'search'),
      (_SearchMode.career, 'Career', 'building-2'),
      (_SearchMode.posts, 'Hiring Posts', 'newspaper'),
      (_SearchMode.hr, 'HR Emails', 'user-search'),
    ];
    return Container(
      key: const ValueKey('search-mode-bar'),
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: AppTheme.softOf(context),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Wrap(
        spacing: 4,
        runSpacing: 4,
        children: [
          for (var i = 0; i < items.length; i++)
            Builder(
              builder: (context) {
                final (mode, label, icon) = items[i];
                final on = _mode == mode;
                final fg = on
                    ? AppTheme.textOf(context)
                    : AppTheme.textMutedOf(context);
                return Semantics(
                  selected: on,
                  button: true,
                  child: Material(
                    key: ValueKey('search-mode:${mode.name}'),
                    color: on
                        ? AppTheme.surfaceOf(context)
                        : Colors.transparent,
                    elevation: 0,
                    shadowColor: Colors.transparent,
                    borderRadius: BorderRadius.circular(12),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: () => setState(() => _mode = mode),
                      child: Container(
                        constraints: const BoxConstraints(minHeight: 36),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 11,
                          vertical: 8,
                        ),
                        decoration: on
                            ? BoxDecoration(
                                borderRadius: BorderRadius.circular(12),
                                boxShadow: const [
                                  BoxShadow(
                                    color: Color(0x0D0F172A),
                                    blurRadius: 2,
                                    offset: Offset(0, 1),
                                  ),
                                ],
                              )
                            : null,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            LucideIcon(icon, size: 13.5, color: fg),
                            const SizedBox(width: 5),
                            Flexible(
                              child: Text(
                                label,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: nrText(
                                  context,
                                  size: 12,
                                  weight: FontWeight.w700,
                                  color: fg,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                );
              },
            ),
        ],
      ),
    );
  }

  Widget _form() => ListView(
    key: const ValueKey('search-form'),
    padding: nrScreenPadding,
    children: [
      _header(),
      const SizedBox(height: 14),
      _modeBar(),
      const SizedBox(height: 14),
      ...switch (_mode) {
        _SearchMode.boards => _jobsForm(),
        _SearchMode.career => _careerView(),
        _SearchMode.posts => _postsView(),
        _SearchMode.hr => _hrView(),
      },
    ],
  );

  Widget _helper(String text) => Padding(
    padding: const EdgeInsets.only(left: 4, top: 4),
    child: Text(
      text,
      style: nrText(context, size: 10.5, color: AppTheme.textMutedOf(context)),
    ),
  );

  Widget _fieldIcon(String icon) => Padding(
    padding: const EdgeInsets.only(left: 14, right: 8),
    child: LucideIcon(icon, size: 16, color: AppTheme.textMutedOf(context)),
  );

  static const _iconBox = BoxConstraints(minWidth: 38, minHeight: 20);

  List<Widget> _jobsForm() {
    final fieldStyle = nrText(context, size: 13);
    return [
      NrCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'What are you looking for?',
              style: nrText(context, size: 14.5, weight: FontWeight.w800),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: _query,
              style: fieldStyle,
              textInputAction: TextInputAction.next,
              decoration: nrInputDecoration(
                context,
                hintText: 'Role or keywords',
                prefixIcon: _fieldIcon('briefcase'),
              ).copyWith(prefixIconConstraints: _iconBox),
            ),
            _helper('Leave empty to use roles from your profile.'),
            const SizedBox(height: 14),
            TextField(
              controller: _location,
              style: fieldStyle,
              textInputAction: TextInputAction.done,
              onSubmitted: (_) => _addCities(),
              decoration:
                  nrInputDecoration(
                    context,
                    hintText: 'City or Remote',
                    prefixIcon: _fieldIcon('map-pin'),
                    suffixIcon: Padding(
                      padding: const EdgeInsets.only(right: 6),
                      child: Material(
                        color: AppTheme.softOf(context),
                        borderRadius: BorderRadius.circular(8),
                        child: InkWell(
                          borderRadius: BorderRadius.circular(8),
                          onTap: _addCities,
                          child: Tooltip(
                            message: 'Add location',
                            child: SizedBox(
                              width: 32,
                              height: 32,
                              child: Center(
                                child: LucideIcon(
                                  'plus',
                                  size: 16,
                                  color: AppTheme.textOf(context),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ).copyWith(
                    prefixIconConstraints: _iconBox,
                    suffixIconConstraints: const BoxConstraints(
                      minWidth: 38,
                      minHeight: 32,
                    ),
                  ),
            ),
            _helper('Add several locations, separated by commas.'),
            if (_cities.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final city in _cities)
                    InputChip(
                      label: Text(city),
                      labelStyle: nrText(
                        context,
                        size: 11.5,
                        weight: FontWeight.w600,
                      ),
                      backgroundColor: AppTheme.softOf(context),
                      side: BorderSide(color: AppTheme.borderOf(context)),
                      shape: const StadiumBorder(),
                      visualDensity: VisualDensity.compact,
                      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      padding: const EdgeInsets.symmetric(horizontal: 2),
                      labelPadding: const EdgeInsets.only(left: 6),
                      deleteIcon: LucideIcon(
                        'x',
                        size: 12,
                        color: AppTheme.textMutedOf(context),
                      ),
                      onDeleted: () => setState(() => _cities.remove(city)),
                    ),
                ],
              ),
            ],
            const SizedBox(height: 18),
            Text(
              'Search these boards',
              style: nrText(context, size: 12.5, weight: FontWeight.w800),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final (id, name) in _boards) _boardChip(id, name),
              ],
            ),
            const SizedBox(height: 6),
            _helper('Google Jobs and Glassdoor often block the server.'),
          ],
        ),
      ),
      const SizedBox(height: 14),
      _preferences(),
      if (_error != null && _runId != null)
        TextButton(
          onPressed: () =>
              context.push('/runs/${Uri.encodeComponent(_runId!)}'),
          child: const Text('View search progress'),
        ),
      const SizedBox(height: 14),
      NrGradientButton(
        label: _autoApply
            ? (_preview
                  ? 'Search and prepare previews'
                  : 'Search and apply live')
            : 'Find matching jobs',
        icon: 'search',
        onPressed: _search,
      ),
    ];
  }

  List<String> _splitCsv(String raw) => raw
      .split(',')
      .map((e) => e.trim())
      .where((e) => e.isNotEmpty)
      .toList();

  List<Widget> _careerView() {
    final fieldStyle = nrText(context, size: 13);
    final subMode = ref.watch(careerPageFinderProvider).subMode;
    final subNotifier = ref.read(careerPageFinderProvider.notifier);
    return [
      Container(
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(
          color: AppTheme.softOf(context),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Wrap(
          spacing: 4,
          runSpacing: 4,
          children: [
            for (final (mode, keyName, label) in const [
              (CareerSubMode.sites, 'career-submode:sites', 'Career sites'),
              (
                CareerSubMode.findOnPage,
                'career-submode:find',
                'Find jobs on career page',
              ),
            ])
              Builder(
                builder: (context) {
                  final on = subMode == mode;
                  return Semantics(
                    selected: on,
                    button: true,
                    child: Material(
                      key: ValueKey(keyName),
                      color: on
                          ? AppTheme.surfaceOf(context)
                          : Colors.transparent,
                      borderRadius: BorderRadius.circular(10),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(10),
                        onTap: () => subNotifier.setSubMode(mode),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 12,
                            vertical: 8,
                          ),
                          child: Text(
                            label,
                            style: nrText(
                              context,
                              size: 12,
                              weight: FontWeight.w700,
                              color: on
                                  ? AppTheme.textOf(context)
                                  : AppTheme.textMutedOf(context),
                            ),
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
          ],
        ),
      ),
      const SizedBox(height: 12),
      if (subMode == CareerSubMode.findOnPage)
        const CareerPageFinderSection()
      else ...[
        NrCard(
          key: const ValueKey('search-career-card'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  NrIconTile(
                    'building-2',
                    size: 36,
                    iconSize: 18,
                    background: AppTheme.primarySoftOf(context),
                    foreground: AppTheme.primaryDeepOf(context),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Company Career Sites',
                      style: nrText(context, size: 14.5, weight: FontWeight.w800),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                'Scan employer career pages for open roles and add matches to your Jobs pipeline. No applications are sent automatically.',
                style: nrText(
                  context,
                  size: 12,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _careerCompanies,
                style: fieldStyle,
                textInputAction: TextInputAction.done,
                decoration: nrInputDecoration(
                  context,
                  hintText: 'Companies or domains (e.g. acme.com, stripe.com)',
                  prefixIcon: _fieldIcon('building-2'),
                ).copyWith(prefixIconConstraints: _iconBox),
              ),
              _helper(
                'Separate multiple entries with commas, or leave empty to scan known companies.',
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        NrGradientButton(
          key: const ValueKey('search-career:open'),
          label: 'Scan career sites',
          icon: 'building-2',
          onPressed: () {
            final companies = _splitCsv(_careerCompanies.text);
            context.push(
              '/tools/career_scan',
              extra: {if (companies.isNotEmpty) 'companies': companies},
            );
          },
        ),
      ],
    ];
  }

  List<Widget> _postsView() {
    final fieldStyle = nrText(context, size: 13);
    return [
      NrCard(
        key: const ValueKey('search-posts-card'),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                NrIconTile(
                  'newspaper',
                  size: 36,
                  iconSize: 18,
                  background: AppTheme.primarySoftOf(context),
                  foreground: AppTheme.primaryDeepOf(context),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'LinkedIn Hiring Posts',
                    style: nrText(context, size: 14.5, weight: FontWeight.w800),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'Scan recent LinkedIn hiring posts for roles that fit your profile, saving published HR emails and apply links in preview.',
              style: nrText(
                context,
                size: 12,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: _postKeywords,
              style: fieldStyle,
              textInputAction: TextInputAction.next,
              decoration: nrInputDecoration(
                context,
                hintText: 'Role or keywords (e.g. DevOps, SRE)',
                prefixIcon: _fieldIcon('briefcase'),
              ).copyWith(prefixIconConstraints: _iconBox),
            ),
            _helper('Separate with commas, or leave empty to use your profile.'),
            const SizedBox(height: 12),
            TextField(
              controller: _postLocations,
              style: fieldStyle,
              textInputAction: TextInputAction.done,
              decoration: nrInputDecoration(
                context,
                hintText: 'Locations (any city, region, or Remote)',
                prefixIcon: _fieldIcon('map-pin'),
              ).copyWith(prefixIconConstraints: _iconBox),
            ),
            _helper('Opens the scanner in preview mode with auto-apply off.'),
          ],
        ),
      ),
      const SizedBox(height: 14),
      NrGradientButton(
        key: const ValueKey('search-posts:open'),
        label: 'Scan hiring posts',
        icon: 'newspaper',
        onPressed: () {
          final keywords = _splitCsv(_postKeywords.text);
          final locations = _splitCsv(_postLocations.text);
          context.push(
            '/tools/scan_hiring_posts',
            extra: {
              'auto_apply': false,
              'dry_run': true,
              if (keywords.isNotEmpty) 'keywords': keywords,
              if (locations.isNotEmpty) 'locations': locations,
            },
          );
        },
      ),
    ];
  }

  Widget _boardChip(String id, String name) {
    final on = _sites.contains(id);
    return FilterChip(
      label: Text(name),
      selected: on,
      showCheckmark: false,
      avatar: on
          ? LucideIcon(
              'check',
              size: 14,
              color: AppTheme.primaryTextOf(context),
            )
          : const SizedBox.square(dimension: 14),
      labelPadding: const EdgeInsets.only(left: 2, right: 4),
      labelStyle: nrText(
        context,
        size: 11.5,
        weight: FontWeight.w700,
        color: on
            ? AppTheme.primaryTextOf(context)
            : AppTheme.textSecondaryOf(context),
      ),
      backgroundColor: AppTheme.surfaceOf(context),
      selectedColor: AppTheme.primarySoftOf(context),
      side: BorderSide(
        color: on ? AppTheme.primarySkyOf(context) : AppTheme.borderOf(context),
      ),
      shape: const StadiumBorder(),
      visualDensity: VisualDensity.compact,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      onSelected: (selected) => setState(() {
        if (selected) {
          _sites.add(id);
          if (_error == 'Choose at least one job board.') _error = null;
        } else {
          _sites.remove(id);
        }
      }),
    );
  }

  Widget _preferences() {
    Widget row(
      String title,
      String subtitle,
      bool value,
      ValueChanged<bool> on,
    ) => InkWell(
      onTap: () => on(!value),
      borderRadius: BorderRadius.circular(10),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: nrText(context, size: 12, weight: FontWeight.w700),
                ),
                Text(
                  subtitle,
                  style: nrText(
                    context,
                    size: 10.5,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          NrSwitch(value: value, onChanged: on, semanticLabel: title),
        ],
      ),
    );
    return NrCard(
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          row(
            'Apply to matching jobs automatically',
            _autoApply
                ? (_preview
                      ? 'On: matching previews are prepared after search.'
                      : 'On: live applications require confirmation before search.')
                : 'Off: you pick the jobs, then tap Review selected.',
            _autoApply,
            (value) => setState(() => _autoApply = value),
          ),
          if (_autoApply) ...[
            const SizedBox(height: 12),
            row(
              'Preview only',
              _preview
                  ? 'Nothing is sent or submitted.'
                  : 'Live applications require confirmation before search.',
              _preview,
              (value) => setState(() => _preview = value),
            ),
          ],
        ],
      ),
    );
  }

  void _findHr() {
    final text = _company.text.trim();
    if (text.isEmpty) {
      context.push('/tools/find_hr_emails');
      return;
    }
    final isDomain = RegExp(
      r'^[^\s/]+\.[a-z]{2,}$',
      caseSensitive: false,
    ).hasMatch(text);
    context.push(
      '/tools/find_company_emails',
      extra: {isDomain ? 'domain' : 'company': text},
    );
  }

  List<Widget> _hrView() {
    final contacts = ref.watch(clientProvider) == null
        ? null
        : ref.watch(contactsProvider);
    final query = _company.text.trim().toLowerCase();
    return [
      TextField(
        controller: _company,
        style: nrText(context, size: 13),
        textInputAction: TextInputAction.search,
        onChanged: (_) => setState(() {}),
        onSubmitted: (_) => _findHr(),
        decoration: nrInputDecoration(
          context,
          hintText: 'Company or domain (e.g. particle41.com)...',
          prefixIcon: _fieldIcon('search'),
          fillColor: AppTheme.surfaceOf(context),
        ).copyWith(prefixIconConstraints: _iconBox),
      ),
      const SizedBox(height: 14),
      Row(
        children: [
          Expanded(
            child: NrGradientButton(
              key: const ValueKey('search-hr:find'),
              label: 'Find HR Emails',
              icon: 'user-search',
              height: 40,
              onPressed: _findHr,
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: _softAction(
              const ValueKey('search-hr:send'),
              'send',
              'Send HR Emails',
              // Opens the bulk sender in preview; live sending is confirmed there.
              () => context.push(
                '/tools/send_hr_emails',
                extra: {'dry_run': true},
              ),
            ),
          ),
        ],
      ),
      const SizedBox(height: 8),
      _whatsappCard(ref.watch(whatsappProvider)),
      const SizedBox(height: 14),
      if (contacts == null)
        _hrEmpty('Connect your server in Menu to see saved HR contacts.')
      else
        contacts.when(
          loading: () => const Padding(
            padding: EdgeInsets.all(24),
            child: Center(child: CircularProgressIndicator()),
          ),
          error: (error, _) =>
              _hrEmpty('HR contacts could not be loaded: $error'),
          data: (rows) {
            final verified = rows
                .where(
                  (c) => '${c['confidence'] ?? ''}'.toLowerCase() == 'high',
                )
                .where(
                  (c) =>
                      query.isEmpty ||
                      '${c['email'] ?? ''} ${c['company'] ?? ''}'
                          .toLowerCase()
                          .contains(query),
                )
                .toList();
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      'Verified contacts (${verified.length})',
                      style: nrText(
                        context,
                        size: 12.5,
                        weight: FontWeight.w800,
                      ),
                    ),
                    TextButton(
                      onPressed: () => context.push('/contacts'),
                      style: TextButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                      ),
                      child: Text('All ${rows.length} contacts'),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                if (verified.isEmpty)
                  _hrEmpty(
                    query.isEmpty
                        ? 'No high-confidence HR contacts yet. Find HR Emails discovers them by city or company.'
                        : 'No verified contact matches "${_company.text.trim()}". Tap Find HR Emails to look it up.',
                  ),
                for (final c in verified.take(20)) ...[
                  _contactCard(c),
                  const SizedBox(height: 10),
                ],
              ],
            );
          },
        ),
    ];
  }

  Widget _whatsappCard(AsyncValue<Map<String, dynamic>> whatsapp) {
    final data = whatsapp.value;
    final evoConfigured = data?['configured'] == true;
    final linked = evoConfigured && data?['linked'] == true;
    final hasGatewayError =
        evoConfigured &&
        '${data?['gateway_error'] ?? ''}'.trim().isNotEmpty;
    final isLoading = whatsapp.isLoading && !whatsapp.hasValue;
    final isError = whatsapp.hasError && !whatsapp.hasValue;

    final Color bg;
    final Color fg;
    final String badgeText;
    final String subtitle;
    final VoidCallback? onTap;

    if (isLoading) {
      bg = AppTheme.softOf(context);
      fg = AppTheme.textMutedOf(context);
      badgeText = 'Checking…';
      subtitle = 'Checking Evolution Go gateway status.';
      onTap = null;
    } else if (isError) {
      bg = AppTheme.softOf(context);
      fg = AppTheme.textMutedOf(context);
      badgeText = 'Unavailable';
      subtitle = 'Could not check Evolution Go status. Tap to retry.';
      onTap = () => ref.invalidate(whatsappProvider);
    } else if (!evoConfigured) {
      bg = AppTheme.softOf(context);
      fg = AppTheme.textMutedOf(context);
      badgeText = 'Not configured';
      subtitle = 'Evolution Go gateway is not configured on this server.';
      onTap = null;
    } else if (hasGatewayError) {
      bg = AppTheme.warnSoftOf(context);
      fg = AppTheme.warnOf(context);
      badgeText = 'Unavailable';
      subtitle = whatsappGatewayMessage('${data?['gateway_error']}');
      onTap = () => context.push('/whatsapp');
    } else if (!linked) {
      bg = AppTheme.warnSoftOf(context);
      fg = AppTheme.warnOf(context);
      badgeText = 'Unlinked';
      subtitle = 'Gateway ready — link your WhatsApp number before sending.';
      onTap = () => context.push('/whatsapp');
    } else {
      final isDark = Theme.of(context).brightness == Brightness.dark;
      bg = AppTheme.successSoftOf(context);
      fg = isDark ? AppTheme.successOf(context) : const Color(0xFF047857);
      badgeText = 'Ready';
      subtitle = 'Evolution Go connected — open bulk outreach.';
      onTap = () => context.push('/whatsapp');
    }

    return Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: AppTheme.borderOf(context)),
      ),
      child: InkWell(
        key: const ValueKey('search-hr:whatsapp'),
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 12),
          child: Row(
            children: [
              LucideIcon('message-circle', size: 15, color: fg),
              const SizedBox(width: 8),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'WhatsApp Bulk Outreach',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: 12,
                        weight: FontWeight.w700,
                        color: fg,
                      ),
                    ),
                    Text(
                      subtitle,
                      style: nrText(
                        context,
                        size: 10.5,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              NrBadge(
                badgeText,
                background: AppTheme.surfaceOf(context),
                foreground: fg,
                fontSize: 10,
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _hrEmpty(String message) => NrCard(
    padding: const EdgeInsets.all(20),
    child: Text(
      message,
      textAlign: TextAlign.center,
      style: nrText(context, size: 12, color: AppTheme.textMutedOf(context)),
    ),
  );

  Widget _softAction(Key key, String icon, String label, VoidCallback onTap) =>
      Material(
        key: key,
        color: AppTheme.primarySoftOf(context),
        borderRadius: BorderRadius.circular(12),
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: SizedBox(
            height: 40,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                LucideIcon(
                  icon,
                  size: 14,
                  color: AppTheme.primaryTextOf(context),
                ),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(
                      context,
                      size: 12,
                      weight: FontWeight.w700,
                      color: AppTheme.primaryTextOf(context),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      );

  Widget _contactCard(Map<String, dynamic> c) {
    final email = '${c['email'] ?? ''}';
    final company = '${c['company'] ?? ''}'.trim();
    final sent = '${c['status'] ?? ''}' == 'emailed';
    return NrCard(
      padding: const EdgeInsets.all(14),
      child: Row(
        children: [
          NrIconTile(
            'shield-check',
            background: AppTheme.successSoftOf(context),
            foreground: AppTheme.successOf(context),
            size: 40,
            iconSize: 20,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  email,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(context, size: 12.5, weight: FontWeight.w700),
                ),
                Text.rich(
                  TextSpan(
                    children: [
                      if (company.isNotEmpty) TextSpan(text: '$company · '),
                      TextSpan(
                        text: 'High confidence',
                        style: TextStyle(
                          color: AppTheme.successOf(context),
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(
                    context,
                    size: 11,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          NrSoftButton(
            label: sent ? 'Sent' : 'Email',
            fontSize: 11.5,
            // Drafts in preview first; sending is confirmed in the tool.
            onPressed: sent
                ? null
                : () => context.push(
                    '/tools/send_email',
                    extra: {'to': email, 'dry_run': true},
                  ),
          ),
        ],
      ),
    );
  }

  Widget _searching() {
    final queued = _run?['queued'] == true || _run?['state'] == 'queued';
    return ListView(
      key: const ValueKey('search-progress'),
      padding: nrScreenPadding,
      children: [
        _header(),
        const SizedBox(height: 40),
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
          style: nrText(context, size: 17, weight: FontWeight.w800),
        ),
        const SizedBox(height: 6),
        Text(
          queued ? 'It will begin when the server is ready.' : 'Searching selected boards and comparing results with your profile.',
          textAlign: TextAlign.center,
          style: nrText(
            context,
            size: 12,
            color: AppTheme.textMutedOf(context),
          ),
        ),
        const SizedBox(height: 24),
        NrCard(
          child: Padding(
            padding: EdgeInsets.zero,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _query.text.trim().isEmpty
                      ? 'Roles from your profile'
                      : _query.text.trim(),
                  style: nrText(context, size: 14.5, weight: FontWeight.w800),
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
        padding: nrScreenPadding,
        children: [
          _header(
            trailing: NrSoftButton(
              label: 'New search',
              onPressed: _applying ? null : _newSearch,
            ),
          ),
          const SizedBox(height: 14),
          Text(
            '${_jobs.length} opportunities to explore',
            style: nrText(context, size: 14.5, weight: FontWeight.w800),
          ),
          Text(
            'Review the original posting and your match details before applying. Pull down to refresh application outcomes.',
            style: nrText(
              context,
              size: 12,
              color: AppTheme.textMutedOf(context),
            ),
          ),
          if (_runId != null) ...[
            const SizedBox(height: 8),
            // Bug 11: the Jobs tab filtered to this search run's found jobs.
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: const ValueKey('search-results:open-jobs'),
                onPressed: () => context.go(
                  '/jobs?run_id=${Uri.encodeQueryComponent(_runId!)}',
                ),
                icon: const LucideIcon('briefcase', size: 14),
                label: const Text('Open these jobs in the Jobs tab'),
              ),
            ),
          ],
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
              singleMessage: 'An application task has started. Each job will show its actual outcome when confirmed.',
              singleActionLabel: 'Follow application progress',
            ),
          ],
          const SizedBox(height: 20),
          if (_jobs.isNotEmpty && _picked.isEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text(
                'Tick jobs, then tap Review selected to apply.',
                style: nrText(
                  context,
                  size: 12,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
            ),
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
