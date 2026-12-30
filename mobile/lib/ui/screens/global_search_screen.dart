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
import 'contacts_screen.dart' show HrContactRow;
import 'tool_run_screen.dart' show requireClientFrom;
import 'whatsapp_screen.dart' show whatsappGatewayMessage, whatsappProvider;

const _boards = [
  ('linkedin', 'LinkedIn'),
  ('indeed', 'Indeed'),
  ('naukri', 'Naukri'),
  ('feeds', 'Free Feeds'),
  ('google', 'Google Jobs'),
  ('glassdoor', 'Glassdoor'),
  ('career', 'Career'),
];

const _maxCareerLinks = 10;
const _noBoards = 'Choose at least one job board.';
const _tooManyLinks = 'Add $_maxCareerLinks links or fewer.';

enum _Phase { form, searching, results }

enum _SearchMode { boards, posts, hr }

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
  'posts' => _SearchMode.posts,
  'hr' => _SearchMode.hr,
  _ => _SearchMode.boards,
};

class _GlobalSearchScreenState extends ConsumerState<GlobalSearchScreen>
    with WidgetsBindingObserver {
  final _query = TextEditingController();
  final _location = TextEditingController();
  final _company = TextEditingController();
  final _careerLinks = TextEditingController();
  final _postKeywords = TextEditingController();
  final _postLocations = TextEditingController();
  _SearchMode _mode = _SearchMode.boards;
  final _cities = <String>[];
  final _roles = <String>[];
  bool _addingPlace = false;

  /// Raised to open the job board list for the owner.
  int _boardsOpened = 0;
  final _sites = <String>{'linkedin', 'indeed', 'naukri', 'feeds'};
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
    _openMode(widget.initialMode);
    WidgetsBinding.instance.addObserver(this);
    if (ref.read(clientProvider) != null) _loadProfile();
  }

  @override
  void didUpdateWidget(covariant GlobalSearchScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialMode != oldWidget.initialMode &&
        widget.initialMode != null) {
      setState(() => _openMode(widget.initialMode));
    }
  }

  /// `career` was a tab of its own; it now means Boards with Career selected.
  void _openMode(String? raw) {
    _mode = _parseSearchMode(raw);
    if (raw?.toLowerCase() == 'career') _sites.add('career');
  }

  List<String> _careerUrls() => _careerLinks.text
      .split(RegExp(r'[\s,;]+'))
      .where((e) => e.isNotEmpty)
      .toSet()
      .toList();

  Future<void> _loadProfile() async {
    try {
      final response = await requireClientFrom(ref).profile();
      final search = (response['profile'] as Map?)?['search'] as Map?;
      List<String> texts(String key) => [
        for (final e in search?[key] as List? ?? const [])
          if ('$e'.trim().isNotEmpty) '$e'.trim(),
      ];
      if (!mounted) return;
      setState(() {
        if (_cities.isEmpty) _cities.addAll(texts('locations'));
        _roles
          ..clear()
          ..addAll(texts('keywords').toSet().take(8));
      });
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
      _addingPlace = false;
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
    _careerLinks.dispose();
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
      setState(() {
        _error = _noBoards;
        _boardsOpened++;
      });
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
    final careerUrls = _sites.contains('career')
        ? _careerUrls()
        : const <String>[];
    if (careerUrls.length > _maxCareerLinks) {
      setState(() => _error = _tooManyLinks);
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
        if (careerUrls.isNotEmpty) 'career_urls': careerUrls,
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
      final warnings = [
        if (status == 'partial')
          'Partial search results. Some boards could not complete the search.'
              '${details.isEmpty ? '' : ' $details'}',
        if (refusalMessage == null &&
            autoRunIds.isEmpty &&
            const {
              'no_eligible_matches',
              'unverified_career_links',
            }.contains(automatic?['reason_code']) &&
            automatic?['note'] is String)
          automatic!['note'] as String,
      ];
      _searchWarning = warnings.isEmpty ? null : warnings.join('\n');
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
    final showSelection =
        configured && _phase == _Phase.results && _picked.isNotEmpty;
    return Scaffold(
      bottomNavigationBar: showSelection ? _selectionBar() : null,
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 960,
          child: !configured
              ? ListView(
                  padding: nrPagePadding(context),
                  children: const [
                    NrScreenHeader(title: 'Search'),
                    NotConnectedCard(
                      message: 'Then you can search job boards, company sites and hiring posts, and find recruiter emails.',
                    ),
                  ],
                )
              : switch (_phase) {
                  _Phase.form => LayoutBuilder(
                    builder: (context, box) => Column(
                      children: [
                        // Pinned so it stays visible after scrolling down.
                        if (_error != null && _mode == _SearchMode.boards)
                          ConstrainedBox(
                            constraints: BoxConstraints(
                              maxHeight: box.maxHeight * .45,
                            ),
                            child: SingleChildScrollView(
                              padding: const EdgeInsets.fromLTRB(
                                nrGutter,
                                8,
                                nrGutter,
                                0,
                              ),
                              child: InfoNotice(
                                message: _error!,
                                attention: true,
                                action: _runId == null ? null : _progressLink(),
                              ),
                            ),
                          ),
                        Expanded(child: _form()),
                      ],
                    ),
                  ),
                  _Phase.searching => _searching(),
                  _Phase.results => _results(),
                },
        ),
      ),
    );
  }

  static const _progressLabel = 'View search progress';

  void _openProgress() => context.push('/runs/${Uri.encodeComponent(_runId!)}');

  Widget _progressLink() =>
      TextButton(onPressed: _openProgress, child: const Text(_progressLabel));

  void _newSearch() {
    _timer?.cancel();
    ++_generation;
    setState(() {
      _phase = _Phase.form;
      _error = null;
    });
  }

  /// Side margin for blocks of the form; chip rows run edge to edge instead.
  Widget _pad(Widget child) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: nrGutter),
    child: child,
  );

  Widget _modeBar() {
    const items = <(_SearchMode, String)>[
      (_SearchMode.boards, 'Boards'),
      (_SearchMode.posts, 'Hiring posts'),
      (_SearchMode.hr, 'HR emails'),
    ];
    void select(_SearchMode mode) => setState(() => _mode = mode);
    return LayoutBuilder(
      key: const ValueKey('search-mode-bar'),
      builder: (context, box) {
        // Three equal parts only while the longest name fits in one.
        final part = (box.maxWidth - 2 * nrGutter - 16) / 3 - 16;
        final fits = MediaQuery.textScalerOf(context).scale(13.5) * 6.6 <= part;
        if (!fits) {
          return NrChipBar<_SearchMode>(
            items: [
              for (final (mode, label) in items)
                NrChipItem(
                  mode,
                  label,
                  key: ValueKey('search-mode:${mode.name}'),
                ),
            ],
            selected: _mode,
            onSelected: select,
          );
        }
        return _pad(
          NrSegmented<_SearchMode>(
            segments: [
              for (final (mode, label) in items)
                NrSegment(
                  mode,
                  label,
                  key: ValueKey('search-mode:${mode.name}'),
                ),
            ],
            selected: _mode,
            onChanged: select,
          ),
        );
      },
    );
  }

  Widget _form() => ListView(
    key: const ValueKey('search-form'),
    padding: nrPagePadding(context).copyWith(left: 0, right: 0),
    children: [
      _pad(const NrScreenHeader(title: 'Search')),
      const SizedBox(height: 16),
      _modeBar(),
      const SizedBox(height: 16),
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: switch (_mode) {
          _SearchMode.boards => _jobsForm(),
          _SearchMode.posts => _postsView(),
          _SearchMode.hr => _hrView(),
        },
      ),
    ],
  );

  Widget _helper(String text) => Padding(
    padding: const EdgeInsets.only(left: 4, top: 6),
    child: Text(
      text,
      style: nrText(context, size: 13, color: AppTheme.textMutedOf(context)),
    ),
  );

  Widget _fieldIcon(String icon) => Padding(
    padding: const EdgeInsets.only(left: 16, right: 10),
    child: LucideIcon(icon, size: 19, color: AppTheme.textMutedOf(context)),
  );

  /// Chips then outgrow the space a tap target leaves between two lines.
  bool get _bigText => nrLargeText(context);

  static const _iconBox = BoxConstraints(minWidth: 45, minHeight: 24);

  /// Role names from the profile. Tapping the chosen one clears the field, so
  /// the search goes back to every role in the profile.
  Widget _roleChips(TextEditingController field, {bool several = false}) =>
      ListenableBuilder(
        listenable: field,
        builder: (context, _) {
          final chosen = several
              ? _splitCsv(field.text).map((e) => e.toLowerCase()).toSet()
              : {field.text.trim().toLowerCase()};
          void toggle(String role) {
            final on = chosen.contains(role.toLowerCase());
            final text = !several
                ? (on ? '' : role)
                : on
                ? _splitCsv(field.text)
                      .where((e) => e.toLowerCase() != role.toLowerCase())
                      .join(', ')
                : [..._splitCsv(field.text), role].join(', ');
            field.value = TextEditingValue(
              text: text,
              selection: TextSelection.collapsed(offset: text.length),
            );
          }

          return SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(nrGutter, 8, nrGutter, 0),
            child: Row(
              children: [
                for (final (i, role) in _roles.indexed) ...[
                  if (i > 0) const SizedBox(width: 8),
                  NrChip(
                    label: role,
                    selected: chosen.contains(role.toLowerCase()),
                    onTap: () => toggle(role),
                  ),
                ],
              ],
            ),
          );
        },
      );

  List<Widget> _jobsForm() {
    final showPlaceField = _addingPlace || _cities.isEmpty;
    final chosenBoards = [
      for (final (id, name) in _boards)
        if (_sites.contains(id)) name,
    ];
    return [
      _pad(
        NrSearchField(
          controller: _query,
          hint: 'Role or keywords',
          clearTooltip: 'Clear role',
          onSubmitted: (_) => _search(),
        ),
      ),
      if (_roles.isNotEmpty) _roleChips(_query),
      _pad(_helper('Leave it empty to search every role in your profile.')),
      _pad(
        NrSection(
          title: 'Where',
          top: 20,
          trailing: showPlaceField
              ? null
              : TextButton(
                  key: const ValueKey('search-add-place'),
                  onPressed: () => setState(() => _addingPlace = true),
                  child: const Text('Add place'),
                ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_cities.isNotEmpty)
                Wrap(
                  spacing: 8,
                  runSpacing: _bigText ? 8 : 0,
                  children: [for (final city in _cities) _placeChip(city)],
                ),
              if (showPlaceField) ...[
                if (_cities.isNotEmpty) const SizedBox(height: 8),
                NrSearchField(
                  fieldKey: const ValueKey('search-place-field'),
                  controller: _location,
                  icon: 'map-pin',
                  hint: _bigText ? 'City or Remote' : 'City, country or Remote',
                  clearTooltip: 'Clear place',
                  autofocus: _addingPlace,
                  textInputAction: TextInputAction.done,
                  onSubmitted: (_) => _addCities(),
                  trailing: IconButton(
                    tooltip: 'Add location',
                    onPressed: _addCities,
                    icon: LucideIcon(
                      'plus',
                      size: 20,
                      color: AppTheme.primaryOf(context),
                    ),
                  ),
                ),
                _helper('Separate several places with commas.'),
              ],
            ],
          ),
        ),
      ),
      const SizedBox(height: 20),
      _pad(
        NrGroup(
          children: [
            NrDisclosure(
              key: ValueKey('search-boards:$_boardsOpened'),
              title: 'Job boards',
              icon: 'globe',
              subtitle: chosenBoards.isEmpty
                  ? 'None chosen'
                  : chosenBoards.join(', '),
              initiallyOpen: _sites.contains('career') || _boardsOpened > 0,
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              children: _boardOptions(),
            ),
            NrSwitchRow(
              title: 'Apply automatically',
              icon: 'zap',
              subtitle: !_autoApply
                  ? 'Off. You pick the jobs.'
                  : _preview
                  ? 'Matching applications are filled in after the search, but not sent.'
                  : 'Real applications are sent to matching jobs after the search.',
              value: _autoApply,
              onChanged: (value) => setState(() => _autoApply = value),
            ),
            if (_autoApply)
              NrSwitchRow(
                title: 'Practice mode',
                icon: 'shield-check',
                switchKey: const ValueKey('search-practice'),
                subtitle: _preview
                    ? 'Nothing is sent or submitted.'
                    : 'Off. We ask you to confirm before the search starts.',
                value: _preview,
                onChanged: (value) => setState(() => _preview = value),
              ),
          ],
        ),
      ),
      const SizedBox(height: 20),
      _pad(
        NrButton(
          key: const ValueKey('search-start'),
          label: !_autoApply
              ? 'Find jobs'
              : _preview
              ? 'Find jobs and practice applying'
              : 'Find jobs and apply for real',
          icon: 'search',
          onPressed: _search,
        ),
      ),
    ];
  }

  Widget _placeChip(String city) => InputChip(
    label: Text(city),
    labelStyle: nrText(
      context,
      size: 14,
      weight: FontWeight.w600,
      color: AppTheme.textSecondaryOf(context),
    ),
    backgroundColor: AppTheme.softOf(context),
    side: BorderSide.none,
    shape: const StadiumBorder(),
    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 10),
    labelPadding: const EdgeInsets.only(left: 9, right: 2),
    deleteButtonTooltipMessage: 'Remove $city',
    deleteIcon: LucideIcon('x', size: 16, color: AppTheme.textMutedOf(context)),
    onDeleted: () => setState(() => _cities.remove(city)),
  );

  List<Widget> _boardOptions() => [
    Wrap(
      spacing: 8,
      runSpacing: _bigText ? 8 : 0,
      children: [for (final (id, name) in _boards) _boardChip(id, name)],
    ),
    _helper(
      'Google Jobs and Glassdoor need an OpenWeb Ninja or SerpApi key, which you add in Settings. Free Feeds need no key.',
    ),
    if (_sites.contains('career')) ...[
      const SizedBox(height: 16),
      Text(
        'Company or career page links (optional)',
        style: nrText(context, size: 15, weight: FontWeight.w600),
      ),
      const SizedBox(height: 8),
      TextField(
        key: const ValueKey('search-career-links'),
        controller: _careerLinks,
        style: nrText(context, size: 15),
        // Multi-line so pasted line breaks are kept between links.
        minLines: 1,
        maxLines: 4,
        keyboardType: TextInputType.url,
        textInputAction: TextInputAction.done,
        onChanged: (_) {
          if (_error == _tooManyLinks) setState(() => _error = null);
        },
        decoration: nrInputDecoration(
          context,
          hintText: 'acme.com/careers, …',
          prefixIcon: _fieldIcon('building-2'),
        ).copyWith(prefixIconConstraints: _iconBox),
      ),
      _helper('Finds jobs on company career pages for your role and city.'),
    ],
  ];

  Widget _boardChip(String id, String name) {
    final on = _sites.contains(id);
    final ink = on ? Colors.white : AppTheme.textSecondaryOf(context);
    return FilterChip(
      label: Text(name),
      selected: on,
      showCheckmark: false,
      avatar: LucideIcon(on ? 'check' : 'plus', size: 16, color: ink),
      labelPadding: const EdgeInsets.only(left: 4, right: 8),
      labelStyle: nrText(
        context,
        size: 14,
        weight: FontWeight.w600,
        color: ink,
      ),
      backgroundColor: AppTheme.bgOf(context),
      selectedColor: AppTheme.primary,
      side: BorderSide.none,
      shape: const StadiumBorder(),
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 10),
      onSelected: (selected) => setState(() {
        if (selected) {
          _sites.add(id);
          if (_error == _noBoards) _error = null;
        } else {
          _sites.remove(id);
        }
      }),
    );
  }

  List<String> _splitCsv(String raw) =>
      raw.split(',').map((e) => e.trim()).where((e) => e.isNotEmpty).toList();

  List<Widget> _postsView() => [
    _pad(
      NrSearchField(
        key: const ValueKey('search-posts-card'),
        controller: _postKeywords,
        hint: 'Role or skill',
        clearTooltip: 'Clear role',
      ),
    ),
    if (_roles.isNotEmpty) _roleChips(_postKeywords, several: true),
    _pad(
      _helper('Separate with commas, or leave it empty to use your profile.'),
    ),
    const SizedBox(height: 16),
    _pad(
      NrSearchField(
        controller: _postLocations,
        icon: 'map-pin',
        hint: _bigText ? 'City or Remote' : 'City, region or Remote',
        clearTooltip: 'Clear place',
        textInputAction: TextInputAction.done,
      ),
    ),
    const SizedBox(height: 20),
    _pad(
      NrButton(
        key: const ValueKey('search-posts:open'),
        label: 'Look through hiring posts',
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
    ),
    const SizedBox(height: 28),
    const Center(child: NrIllustration(NrIllustrationKind.search, width: 168)),
    const SizedBox(height: 16),
    _pad(
      Text(
        'Recruiters often post openings on LinkedIn before they reach a job board.',
        textAlign: TextAlign.center,
        style: nrText(context, size: 15, weight: FontWeight.w600),
      ),
    ),
    const SizedBox(height: 6),
    _pad(
      Text(
        'We read recent posts that fit you and save the HR emails and apply links in them. It starts in practice mode: nothing is sent and no job is applied to.',
        textAlign: TextAlign.center,
        style: nrText(
          context,
          size: 13,
          color: AppTheme.textSecondaryOf(context),
        ),
      ),
    ),
  ];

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
    final find = NrButton(
      key: const ValueKey('search-hr:find'),
      label: 'Find HR emails',
      onPressed: _findHr,
    );
    final send = NrButton(
      key: const ValueKey('search-hr:send'),
      label: 'Send HR emails',
      kind: NrButtonKind.tonal,
      // Opens the bulk sender in preview; live sending is confirmed there.
      onPressed: () =>
          context.push('/tools/send_hr_emails', extra: {'dry_run': true}),
    );
    return [
      _pad(
        NrSearchField(
          controller: _company,
          hint: 'Company or website',
          clearTooltip: 'Clear company',
          onChanged: (_) => setState(() {}),
          onSubmitted: (_) => _findHr(),
        ),
      ),
      const SizedBox(height: 12),
      _pad(
        LayoutBuilder(
          builder: (context, box) =>
              MediaQuery.textScalerOf(context).scale(15) * 21 > box.maxWidth
              ? Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [find, const SizedBox(height: 8), send],
                )
              : Row(
                  children: [
                    Expanded(child: find),
                    const SizedBox(width: 8),
                    Expanded(child: send),
                  ],
                ),
        ),
      ),
      if (contacts == null)
        _hrEmpty('Connect your server in More to see your HR contacts.')
      else
        contacts.when(
          skipLoadingOnRefresh: true,
          loading: () => const NrSkeletonList(
            rows: 5,
            padding: EdgeInsets.fromLTRB(nrGutter, 28, nrGutter, 0),
          ),
          error: (error, _) => _hrEmpty(
            'Your HR contacts could not be loaded. $error',
            action: NrButton(
              label: 'Try again',
              kind: NrButtonKind.tonal,
              expand: false,
              onPressed: () => ref.invalidate(contactsProvider),
            ),
          ),
          data: (rows) {
            final best = rows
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
                const SizedBox(height: 20),
                _pad(
                  NrSectionTitle(
                    'Best contacts (${best.length})',
                    trailing: TextButton(
                      onPressed: () => context.push('/contacts'),
                      child: Text('See all ${rows.length}'),
                    ),
                  ),
                ),
                if (best.isEmpty)
                  _hrEmpty(
                    query.isEmpty
                        ? 'No high-confidence contacts yet. Tap Find HR emails to look for them by city or company.'
                        : 'No contact matches "${_company.text.trim()}". Tap Find HR emails to look it up.',
                  ),
                for (final c in best.take(10))
                  HrContactRow(
                    contact: c,
                    showDivider: c != best.take(10).last,
                  ),
              ],
            );
          },
        ),
      const SizedBox(height: 20),
      _pad(_whatsappRow(ref.watch(whatsappProvider))),
    ];
  }

  Widget _whatsappRow(AsyncValue<Map<String, dynamic>> whatsapp) {
    final data = whatsapp.value;
    final ready = data?['configured'] == true;
    final hasGatewayError =
        ready && '${data?['gateway_error'] ?? ''}'.trim().isNotEmpty;
    void open() => context.push('/whatsapp');
    final (
      String badge,
      NrTone tone,
      String subtitle,
      VoidCallback? onTap,
    ) = whatsapp.isLoading && !whatsapp.hasValue
        ? ('Checking…', NrTone.neutral, 'Checking the connection.', null)
        : whatsapp.hasError && !whatsapp.hasValue
        ? (
            'Unavailable',
            NrTone.neutral,
            'Could not check WhatsApp. Tap to try again.',
            () => ref.invalidate(whatsappProvider),
          )
        : !ready
        ? (
            'Not set up',
            NrTone.neutral,
            'WhatsApp is not set up on your server.',
            null,
          )
        : hasGatewayError
        ? (
            'Unavailable',
            NrTone.needsYou,
            whatsappGatewayMessage('${data?['gateway_error']}'),
            open,
          )
        : data?['linked'] != true
        ? (
            'Not linked',
            NrTone.needsYou,
            'Link your number before you send.',
            open,
          )
        : ('Ready', NrTone.success, 'Message a list of numbers.', open);
    return Material(
      color: AppTheme.softOf(context),
      borderRadius: BorderRadius.circular(AppTheme.radiusObject),
      child: InkWell(
        key: const ValueKey('search-hr:whatsapp'),
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 64),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 12, 12),
            child: Row(
              children: [
                LucideIcon(
                  'message-circle',
                  size: 21,
                  color: AppTheme.textMutedOf(context),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          Text(
                            'WhatsApp',
                            style: nrText(
                              context,
                              size: 15,
                              weight: FontWeight.w600,
                            ),
                          ),
                          NrStatusPill(badge, tone: tone),
                        ],
                      ),
                      const SizedBox(height: 2),
                      Text(
                        subtitle,
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                    ],
                  ),
                ),
                if (onTap != null) ...[
                  const SizedBox(width: 6),
                  LucideIcon(
                    'chevron-right',
                    size: 18,
                    color: AppTheme.textMutedOf(context),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _hrEmpty(String message, {Widget? action}) => Padding(
    padding: const EdgeInsets.fromLTRB(nrGutter, 20, nrGutter, 8),
    child: Column(
      children: [
        const NrIllustration(NrIllustrationKind.search, width: 140),
        const SizedBox(height: 14),
        Text(
          message,
          textAlign: TextAlign.center,
          style: nrText(
            context,
            size: 15,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
        if (action != null) ...[const SizedBox(height: 16), action],
      ],
    ),
  );

  Widget _searching() {
    final queued = _run?['queued'] == true || _run?['state'] == 'queued';
    final role = _query.text.trim();
    final boards = [
      for (final (id, name) in _boards)
        if (_sites.contains(id)) name,
    ];
    return ListView(
      key: const ValueKey('search-progress'),
      padding: nrPagePadding(context),
      children: [
        NrScreenHeader(title: queued ? 'Waiting to start' : 'Searching'),
        const SizedBox(height: 16),
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: AppTheme.primary,
            borderRadius: BorderRadius.circular(AppTheme.radiusField),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                role.isEmpty ? 'Every role in your profile' : role,
                style: nrText(
                  context,
                  size: 22,
                  weight: FontWeight.w800,
                  color: Colors.white,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                _cities.isEmpty
                    ? 'Places from your profile'
                    : _cities.join(', '),
                style: nrText(context, size: 15, color: Colors.white),
              ),
              const SizedBox(height: 20),
              // A moving bar would ignore the phone's reduced-motion setting.
              if (!MediaQuery.disableAnimationsOf(context)) ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(999),
                  child: const LinearProgressIndicator(
                    minHeight: 6,
                    color: Colors.white,
                    backgroundColor: AppTheme.primaryPressed,
                  ),
                ),
                const SizedBox(height: 12),
              ],
              Text(
                queued
                    ? 'It starts when your server is free.'
                    : 'Looking on ${boards.join(', ')} and comparing each job with your profile.',
                style: nrText(context, size: 13, color: Colors.white),
              ),
            ],
          ),
        ),
        if (_error != null) ...[
          const SizedBox(height: 16),
          InfoNotice(
            message: _error!,
            attention: true,
            action: TextButton(
              onPressed: _poll,
              child: const Text('Try again'),
            ),
          ),
        ],
        const SizedBox(height: 16),
        Text(
          'You can leave this screen. The search keeps going.',
          textAlign: TextAlign.center,
          style: nrText(
            context,
            size: 13,
            color: AppTheme.textMutedOf(context),
          ),
        ),
        if (_runId != null) ...[
          const SizedBox(height: 12),
          NrButton(
            label: _progressLabel,
            kind: NrButtonKind.tonal,
            onPressed: _openProgress,
          ),
        ],
        const SizedBox(height: 12),
        const NrSkeletonList(rows: 4, padding: EdgeInsets.zero),
      ],
    );
  }

  Widget _selectionBar() => NrActionBar(
    child: Row(
      children: [
        Expanded(
          child: NrButton(
            label: 'Review selected (${_picked.length})',
            busy: _applying,
            onPressed: () => _apply(
              _jobs.where((job) => _picked.contains(jobId(job))).toList(),
            ),
          ),
        ),
        const SizedBox(width: 8),
        NrButton(
          label: 'Clear',
          kind: NrButtonKind.plain,
          expand: false,
          onPressed: _applying ? null : () => setState(_picked.clear),
        ),
      ],
    ),
  );

  Widget _results() {
    final ready = _jobs.where(canApplyToJob).toList();
    final count = _jobs.length;
    return RefreshIndicator(
      onRefresh: () async {
        try {
          await _loadResults(_runId!, _generation);
        } catch (error) {
          if (mounted) setState(() => _error = '$error');
        }
      },
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: nrPagePadding(context),
        children: [
          NrScreenHeader(
            title: count == 0
                ? 'Search'
                : '$count ${count == 1 ? 'job' : 'jobs'} found',
            trailing: NrSoftButton(
              label: 'New search',
              onPressed: _applying ? null : _newSearch,
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _error!, attention: true),
          ],
          if (_searchWarning != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _searchWarning!, attention: true),
          ],
          if (_applyRuns.isNotEmpty) ...[
            const SizedBox(height: 12),
            ApplicationRunsNotice(
              runIds: _applyRuns,
              singleMessage: 'Started. Each job shows its real result here once it is confirmed.',
              singleActionLabel: 'Follow application progress',
            ),
          ],
          if (count > 0) ...[
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              children: [
                NrChip(
                  label: 'Select available',
                  icon: 'list-checks',
                  onTap: ready.isEmpty || _applying
                      ? null
                      : () => setState(() {
                          _picked
                            ..clear()
                            ..addAll(ready.map(jobId).whereType<int>());
                        }),
                ),
                if (_runId != null)
                  // Bug 11: the Jobs tab filtered to this search's jobs.
                  NrChip(
                    key: const ValueKey('search-results:open-jobs'),
                    label: 'Open in Jobs',
                    icon: 'briefcase',
                    onTap: () => context.go(
                      '/jobs?run_id=${Uri.encodeQueryComponent(_runId!)}',
                    ),
                  ),
              ],
            ),
            if (_picked.isEmpty)
              _helper(
                'Tick jobs, then tap Review selected to apply. Tap a job to check the posting and your match first.',
              ),
            const SizedBox(height: 4),
          ],
          if (count == 0)
            NrEmpty(
              kind: NrIllustrationKind.search,
              title: 'No matches this time',
              message: 'Try another role, another place or more job boards. The filters in your profile can also narrow the results.',
              actionLabel: 'Change the search',
              onAction: _newSearch,
            ),
          for (final job in _jobs)
            JobCard(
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
        ],
      ),
    );
  }
}
