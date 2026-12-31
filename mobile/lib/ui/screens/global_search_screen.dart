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
  ('career', 'Company sites'),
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
  final _scroll = ScrollController();

  /// Why the saved roles and places are missing from the form.
  bool _profileFailed = false;
  bool _allRoles = false;

  /// Set by "Select several"; a long press on a job selects as well.
  bool _picking = false;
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
    if (_profileFailed) setState(() => _profileFailed = false);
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
      // The form stays usable; the server still has the profile itself.
      if (mounted) setState(() => _profileFailed = true);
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
    _scroll.dispose();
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
          scrollable: true,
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

  /// Back to the form with the reason at its top, in view.
  void _fail(String message) {
    setState(() {
      _error = message;
      _phase = _Phase.form;
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) _scroll.jumpTo(0);
    });
  }

  Future<void> _search() async {
    if (_phase == _Phase.searching) return;
    if (_sites.isEmpty) {
      _fail(_noBoards);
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
      _fail(_tooManyLinks);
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
      _picking = false;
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
        _fail(stopRefusalMessage(error) ?? '$error');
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
        if (run['state'] == 'ok' || run['state'] == 'failed') {
          // Asking goes on until the results are here: one lost answer must
          // not leave the page searching for ever.
          await _loadResults(id, generation);
          if (generation == _generation) _timer?.cancel();
        } else {
          _timer?.cancel();
          _fail(
            'Search ${statusLabel('${run['state'] ?? 'stopped'}').toLowerCase()}. Open Progress for details, then try again.',
          );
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
    if (result.isError && result.error == 'no results yet') {
      _fail(
        _run?['state'] == 'failed'
            ? 'Search failed before saving results. Open Progress for details, then try again.'
            : 'The search ended without saving results. Open Progress for details, then try again.',
      );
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
      _fail(
        'Search failed. $failure'
        '${refusalMessage == null ? '' : '\n$refusalMessage'}',
      );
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
        if (_picked.isEmpty) _picking = false;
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

  bool get _selecting => _picking || _picked.isNotEmpty;

  void _leaveSelection() => setState(() {
    _picking = false;
    _picked.clear();
  });

  @override
  Widget build(BuildContext context) {
    _visible = TickerMode.valuesOf(context).enabled;
    if (ref.watch(clientProvider) == null) {
      return const Scaffold(
        body: NrPage(
          header: NrHeader(title: 'Search', back: false),
          children: [
            NotConnectedCard(
              message: 'Then you can search job boards, company sites and hiring posts, and find recruiter emails.',
            ),
          ],
        ),
      );
    }
    final selecting = _phase == _Phase.results && _selecting;
    return PopScope(
      canPop: !selecting,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !_applying) _leaveSelection();
      },
      child: Scaffold(
        extendBody: true,
        bottomNavigationBar: selecting ? _selectionBar() : null,
        body: switch (_phase) {
          _Phase.form => _form(),
          _Phase.searching => _searching(),
          _Phase.results => _results(),
        },
      ),
    );
  }

  static const _progressLabel = 'View search progress';

  void _openProgress() => context.push('/runs/${Uri.encodeComponent(_runId!)}');

  void _newSearch() {
    _timer?.cancel();
    ++_generation;
    setState(() {
      _phase = _Phase.form;
      _error = null;
      _picking = false;
      _picked.clear();
    });
  }

  TextStyle get _small => nrType(
    context,
    NrType.small,
    color: AppTheme.textSecondaryOf(context),
  );

  Widget _form() => NrPage(
    key: const ValueKey('search-form'),
    controller: _scroll,
    maxWidth: 960,
    header: NrHeader(
      title: 'Search',
      back: false,
      actions: [
        if (_mode == _SearchMode.hr)
          Builder(
            builder: (button) => NrIconButton(
              key: const ValueKey('search-hr:more'),
              icon: 'ellipsis-vertical',
              tooltip: 'More for HR emails',
              onPressed: () => _hrMenu(button),
            ),
          ),
      ],
    ),
    children: [
      NrTabs<_SearchMode>(
        key: const ValueKey('search-mode-bar'),
        items: const [
          NrChipItem(
            _SearchMode.boards,
            'Boards',
            key: ValueKey('search-mode:boards'),
          ),
          NrChipItem(
            _SearchMode.posts,
            'Hiring posts',
            key: ValueKey('search-mode:posts'),
          ),
          NrChipItem(
            _SearchMode.hr,
            'HR emails',
            key: ValueKey('search-mode:hr'),
          ),
        ],
        selected: _mode,
        onSelected: (mode) => setState(() => _mode = mode),
      ),
      const SizedBox(height: nrBlockGap),
      ...switch (_mode) {
        _SearchMode.boards => _jobsForm(),
        _SearchMode.posts => _postsView(),
        _SearchMode.hr => _hrView(),
      },
    ],
  );

  /// Role names from the profile, two lines at most until "2 more" is tapped.
  /// Tapping the chosen one clears the field, so the search goes back to every
  /// role in the profile.
  Widget _roleChips(TextEditingController field, {bool several = false}) =>
      LayoutBuilder(
        builder: (context, box) => ListenableBuilder(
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

            final shown = _allRoles
                ? _roles.length
                : _rolesInTwoLines(context, box.maxWidth);
            return Padding(
              padding: const EdgeInsets.symmetric(vertical: s8),
              child: Wrap(
                spacing: s8,
                children: [
                  for (final role in _roles.take(shown))
                    NrChip(
                      label: role,
                      selected: chosen.contains(role.toLowerCase()),
                      onTap: () => toggle(role),
                    ),
                  if (shown < _roles.length)
                    NrChip(
                      key: const ValueKey('search-more-roles'),
                      label: '${_roles.length - shown} more',
                      onTap: () => setState(() => _allRoles = true),
                    ),
                ],
              ),
            );
          },
        ),
      );

  /// How many role chips fit in two lines with "2 more" after them.
  int _rolesInTwoLines(BuildContext context, double width) {
    final painter = TextPainter(
      textDirection: TextDirection.ltr,
      textScaler: MediaQuery.textScalerOf(context),
    );
    double chip(String label) {
      // The chosen chip is bold, so the bold width is the safe one.
      painter
        ..text = TextSpan(
          text: label,
          style: nrType(context, NrType.small, strong: true),
        )
        ..layout();
      return (painter.width.ceilToDouble() + 2 * s16).clamp(0, width);
    }

    bool fits(Iterable<double> chips) {
      var line = 1;
      var used = 0.0;
      for (final w in chips) {
        if (used > 0 && used + s8 + w > width) {
          line++;
          used = 0;
        }
        used += (used > 0 ? s8 : 0) + w;
      }
      return line <= 2;
    }

    final widths = [for (final role in _roles) chip(role)];
    var shown = _roles.length;
    while (shown > 1 &&
        !fits([
          ...widths.take(shown),
          if (shown < _roles.length) chip('${_roles.length - shown} more'),
        ])) {
      shown--;
    }
    painter.dispose();
    return shown;
  }

  List<Widget> _jobsForm() {
    final chosenBoards = [
      for (final (id, name) in _boards)
        if (_sites.contains(id)) name,
    ];
    return [
      if (_error != null) ...[
        InfoNotice(
          message: _error!,
          attention: true,
          action: _error == _noBoards || _error == _tooManyLinks
              ? NrLink('Open job boards', onPressed: _openBoards)
              : _runId == null
              ? null
              : NrLink(_progressLabel, onPressed: _openProgress),
        ),
        const SizedBox(height: nrBlockGap),
      ],
      NrSearchField(
        controller: _query,
        hint: nrVeryLargeText(context)
          ? 'All my roles'
          : 'All roles in my profile',
        clearTooltip: 'Clear role',
        onSubmitted: (_) => _search(),
      ),
      if (_roles.isNotEmpty) _roleChips(_query),
      if (_profileFailed)
        NrPartError(
          'Could not load your saved roles and places.',
          onRetry: _loadProfile,
        ),
      // The line of chips brings 8 of the 24 itself.
      SizedBox(height: _roles.isEmpty ? nrBlockGap : s8),
      NrGroup(
        children: [
          NrListRow(
            key: const ValueKey('search-where'),
            icon: 'map-pin',
            title: 'Where',
            subtitle: _cities.isNotEmpty
                ? _cities.join(', ')
                : 'Places from your profile',
            onTap: _openPlaces,
          ),
          NrListRow(
            key: const ValueKey('search-boards'),
            icon: 'globe',
            title: 'Job boards',
            subtitle: chosenBoards.isEmpty
                ? 'None chosen'
                : chosenBoards.join(', '),
            onTap: _openBoards,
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
      const SizedBox(height: nrBlockGap),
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
    ];
  }

  /// A sheet that changes the form under it at once.
  Future<void> _openSheet(
    Widget Function(BuildContext sheet, void Function(VoidCallback) change)
    build,
  ) => showNrSheet<void>(
    context,
    builder: (_) => StatefulBuilder(
      builder: (sheet, setSheet) => build(sheet, (change) {
        if (mounted) setState(change);
        setSheet(() {});
      }),
    ),
  );

  Future<void> _openPlaces() async {
    await _openSheet((sheet, change) {
      final small = nrType(
        sheet,
        NrType.small,
        color: AppTheme.textSecondaryOf(sheet),
      );
      void add() {
        _addCities();
        change(() {});
      }

      return NrSheet(
        title: 'Where',
        card: false,
        footer: NrButton(
          label: 'Done',
          onPressed: () => Navigator.pop(sheet),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            NrSearchField(
              fieldKey: const ValueKey('search-place-field'),
              controller: _location,
              icon: 'map-pin',
              hint: nrLargeText(sheet)
                  ? 'City or Remote'
                  : 'City, country or Remote',
              clearTooltip: 'Clear place',
              textInputAction: TextInputAction.done,
              onSubmitted: (_) => add(),
              trailing: NrIconButton(
                key: const ValueKey('search-add-place'),
                icon: 'plus',
                tooltip: 'Add location',
                onPressed: add,
              ),
            ),
            const SizedBox(height: s8),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: s8),
              child: Text(
                'Separate several places with commas.',
                style: small,
              ),
            ),
            const SizedBox(height: nrBlockGap),
            if (_cities.isEmpty)
              NrCard(
                child: Text(
                  'No place added. The search uses the places in your profile.',
                  style: nrType(sheet, NrType.text),
                ),
              )
            else
              NrGroup(
                dividerIndent: s16,
                children: [
                  for (final city in _cities)
                    NrListRow(
                      title: city,
                      trailing: NrIconButton(
                        icon: 'x',
                        tooltip: 'Remove $city',
                        onPressed: () => change(() => _cities.remove(city)),
                      ),
                    ),
                ],
              ),
          ],
        ),
      );
    });
    // A place that was typed but not added yet still counts.
    if (mounted && _location.text.trim().isNotEmpty) _addCities();
  }

  Future<void> _openBoards() => _openSheet((sheet, change) {
    final small = nrType(
      sheet,
      NrType.small,
      color: AppTheme.textSecondaryOf(sheet),
    );
    return NrSheet(
      title: 'Job boards',
      card: false,
      footer: NrButton(label: 'Done', onPressed: () => Navigator.pop(sheet)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrGroup(
            dividerIndent: s16,
            children: [
              for (final (id, name) in _boards)
                Semantics(
                  checked: _sites.contains(id),
                  child: NrListRow(
                    key: ValueKey('search-board:$id'),
                    minHeight: 56,
                    title: name,
                    subtitle: switch (id) {
                      'google' || 'glassdoor' =>
                        'Needs a key, add it in Settings',
                      'career' => 'Jobs on company career pages',
                      _ => null,
                    },
                    trailing: NrCheck(value: _sites.contains(id)),
                    onTap: () => change(() {
                      if (!_sites.remove(id)) _sites.add(id);
                      if (_error == _noBoards && _sites.isNotEmpty) {
                        _error = null;
                      }
                    }),
                  ),
                ),
            ],
          ),
          const SizedBox(height: s8),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: s8),
            child: Text(
              'The key comes from OpenWeb Ninja or SerpApi. Free Feeds need no key.',
              style: small,
            ),
          ),
          if (_sites.contains('career')) ...[
            const SizedBox(height: nrBlockGap),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: s8),
              child: Text(
                'Company or career page links (optional)',
                style: nrType(sheet, NrType.text, strong: true),
              ),
            ),
            const SizedBox(height: s8),
            TextField(
              key: const ValueKey('search-career-links'),
              controller: _careerLinks,
              style: nrType(sheet, NrType.text),
              // Multi-line so pasted line breaks are kept between links.
              minLines: 1,
              maxLines: 4,
              keyboardType: TextInputType.url,
              textInputAction: TextInputAction.done,
              onChanged: (_) {
                if (_error == _tooManyLinks) change(() => _error = null);
              },
              decoration: const InputDecoration(
                hintText: 'acme.com/careers, …',
              ),
            ),
            const SizedBox(height: s8),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: s8),
              child: Text(
                'Finds jobs on company career pages for your role and city.',
                style: small,
              ),
            ),
          ],
        ],
      ),
    );
  });

  List<String> _splitCsv(String raw) =>
      raw.split(',').map((e) => e.trim()).where((e) => e.isNotEmpty).toList();

  List<Widget> _postsView() => [
    NrSearchField(
      key: const ValueKey('search-posts-card'),
      controller: _postKeywords,
      hint: nrVeryLargeText(context)
          ? 'All my roles'
          : 'All roles in my profile',
      clearTooltip: 'Clear role',
    ),
    if (_roles.isNotEmpty) _roleChips(_postKeywords, several: true),
    if (_profileFailed)
      NrPartError(
        'Could not load your saved roles and places.',
        onRetry: _loadProfile,
      ),
    const SizedBox(height: s8),
    NrSearchField(
      controller: _postLocations,
      icon: 'map-pin',
      hint: nrLargeText(context) ? 'City or Remote' : 'City, region or Remote',
      clearTooltip: 'Clear place',
      textInputAction: TextInputAction.done,
    ),
    const SizedBox(height: s8),
    Text('Separate several roles or places with commas.', style: _small),
    const SizedBox(height: nrBlockGap),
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
    const SizedBox(height: s8),
    Text(
      'Practice mode: nothing is sent.',
      textAlign: TextAlign.center,
      style: _small,
    ),
    const SizedBox(height: nrBlockGap),
    Text(
      'Recruiters often post openings on LinkedIn before they reach a job board. We read recent posts that fit you and save the HR emails and apply links in them.',
      style: _small,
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

  Future<void> _hrMenu(BuildContext button) async {
    final box = button.findRenderObject()! as RenderBox;
    final overlay =
        Navigator.of(button).overlay!.context.findRenderObject()! as RenderBox;
    final corner = box.localToGlobal(
      box.size.bottomRight(Offset.zero),
      ancestor: overlay,
    );
    PopupMenuItem<String> item(Key? key, String value, String label) =>
        PopupMenuItem(
          key: key,
          value: value,
          child: Text(label, style: nrType(context, NrType.text)),
        );
    final picked = await showMenu<String>(
      context: button,
      position: RelativeRect.fromLTRB(
        corner.dx,
        corner.dy,
        overlay.size.width - corner.dx,
        0,
      ),
      items: [
        item(const ValueKey('search-hr:send'), 'send', 'Send HR emails'),
        item(null, 'all', 'All HR contacts'),
        item(null, 'add', 'Add a contact'),
      ],
    );
    if (!mounted) return;
    switch (picked) {
      // Opens the bulk sender in practice; live sending is confirmed there.
      case 'send':
        context.push('/tools/send_hr_emails', extra: {'dry_run': true});
      case 'all':
        context.push('/contacts');
      case 'add':
        context.push('/tools/add_hr_contact');
    }
  }

  List<Widget> _hrView() {
    final contacts = ref.watch(contactsProvider);
    final query = _company.text.trim().toLowerCase();
    return [
      NrSearchField(
        controller: _company,
        hint: 'Company or website',
        clearTooltip: 'Clear company',
        onChanged: (_) => setState(() {}),
        onSubmitted: (_) => _findHr(),
      ),
      const SizedBox(height: nrBlockGap),
      NrButton(
        key: const ValueKey('search-hr:find'),
        label: 'Find HR emails',
        icon: 'search',
        onPressed: _findHr,
      ),
      contacts.when(
        skipLoadingOnRefresh: true,
        loading: () => const Padding(
          padding: EdgeInsets.only(top: nrBlockGap),
          child: NrSkeletonList(rows: 5, padding: EdgeInsets.zero),
        ),
        error: (error, _) => Padding(
          padding: const EdgeInsets.only(top: nrBlockGap),
          child: NrPartError(
            'Your HR contacts could not be loaded. $error',
            onRetry: () => ref.invalidate(contactsProvider),
          ),
        ),
        data: (rows) {
          final best = rows
              .where((c) => '${c['confidence'] ?? ''}'.toLowerCase() == 'high')
              .where(
                (c) =>
                    query.isEmpty ||
                    '${c['email'] ?? ''} ${c['company'] ?? ''}'
                        .toLowerCase()
                        .contains(query),
              )
              .toList();
          final shown = best.take(10).toList();
          return NrSection(
            title: 'Best contacts (${best.length})',
            actionLabel: 'See all ${rows.length}',
            onAction: () => context.push('/contacts'),
            child: best.isEmpty
                ? NrCard(
                    child: Text(
                      query.isEmpty
                          ? 'No high-confidence contacts yet. Tap Find HR emails to look for them by city or company.'
                          : 'No contact matches "${_company.text.trim()}". Tap Find HR emails to look it up.',
                      style: nrType(context, NrType.text),
                    ),
                  )
                : NrGroup(
                    children: [for (final c in shown) HrContactRow(contact: c)],
                  ),
          );
        },
      ),
      const SizedBox(height: nrBlockGap),
      _whatsappRow(ref.watch(whatsappProvider)),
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
        : ('Linked', NrTone.neutral, 'Message a list of numbers.', open);
    return NrGroup(
      children: [
        NrListRow(
          key: const ValueKey('search-hr:whatsapp'),
          icon: 'message-circle',
          title: 'WhatsApp',
          subtitle: subtitle,
          lines: [NrStatusPill(badge, tone: tone)],
          onTap: onTap,
        ),
      ],
    );
  }

  Widget _searching() {
    final queued = _run?['queued'] == true || _run?['state'] == 'queued';
    final role = _query.text.trim();
    final boards = [
      for (final (id, name) in _boards)
        if (_sites.contains(id)) name,
    ];
    return NrPage(
      key: const ValueKey('search-progress'),
      maxWidth: 960,
      header: NrHeader(
        title: queued ? 'Waiting to start' : 'Searching',
        back: false,
      ),
      children: [
        NrCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                role.isEmpty ? 'Every role in your profile' : role,
                style: nrType(context, NrType.title),
              ),
              const SizedBox(height: s4),
              Text(
                _cities.isEmpty
                    ? 'Places from your profile'
                    : _cities.join(', '),
                style: nrType(context, NrType.text),
              ),
              const SizedBox(height: s16),
              // A moving bar would ignore the phone's reduced-motion setting.
              if (!MediaQuery.disableAnimationsOf(context)) ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(s4),
                  child: LinearProgressIndicator(
                    minHeight: s8,
                    color: AppTheme.primaryOf(context),
                    backgroundColor: AppTheme.softOf(context),
                  ),
                ),
                const SizedBox(height: s16),
              ],
              Text(
                queued
                    ? 'It starts when your server is free.'
                    : 'Looking on ${boards.join(', ')} and comparing each job with your profile.',
                style: _small,
              ),
              const SizedBox(height: s8),
              Text(
                'You can leave this screen. The search keeps going.',
                style: _small,
              ),
            ],
          ),
        ),
        if (_error != null) ...[
          const SizedBox(height: nrBlockGap),
          InfoNotice(
            message: _error!,
            attention: true,
            action: NrLink('Try again', onPressed: _poll),
          ),
        ],
        if (_runId != null) ...[
          const SizedBox(height: nrBlockGap),
          NrButton(
            label: _progressLabel,
            kind: NrButtonKind.tonal,
            onPressed: _openProgress,
          ),
        ],
      ],
    );
  }

  Widget _selectionBar() {
    final large = nrLargeText(context);
    final count = Text(
      '${_picked.length} selected',
      style: nrType(context, NrType.text, strong: true),
    );
    final review = NrButton(
      label: 'Review selected',
      busy: _applying,
      expand: large,
      onPressed: _picked.isEmpty
          ? null
          : () => _apply(
              _jobs.where((job) => _picked.contains(jobId(job))).toList(),
            ),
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

  Widget _line(Widget start, Widget? end) => nrLargeText(context)
      ? Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [start, ?end],
        )
      : Row(
          children: [
            Expanded(
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: start,
              ),
            ),
            ?end,
          ],
        );

  Widget _results() {
    final ready = {
      for (final job in _jobs)
        if (canApplyToJob(job)) ?jobId(job),
    };
    final count = _jobs.length;
    final found = '$count ${count == 1 ? 'job' : 'jobs'} found';
    final allPicked = ready.isNotEmpty && _picked.containsAll(ready);
    return NrPage(
      key: const ValueKey('search-results'),
      maxWidth: 960,
      onRefresh: () async {
        try {
          await _loadResults(_runId!, _generation);
        } catch (error) {
          if (mounted) setState(() => _error = '$error');
        }
      },
      header: NrHeader(
        title: 'Search',
        back: false,
        actions: _selecting
            ? [
                Padding(
                  padding: const EdgeInsets.only(right: s16),
                  child: NrHeaderCancel(
                    onPressed: _applying ? null : _leaveSelection,
                  ),
                ),
              ]
            : [
                NrIconButton(
                  icon: 'search',
                  tooltip: 'New search',
                  onPressed: _applying ? null : _newSearch,
                ),
              ],
      ),
      children: [
        if (count > 0) Text(found, style: nrType(context, NrType.display)),
        for (final message in [?_error, ?_searchWarning]) ...[
          const SizedBox(height: nrBlockGap),
          InfoNotice(message: message, attention: true),
        ],
        if (_applyRuns.isNotEmpty) ...[
          const SizedBox(height: nrBlockGap),
          ApplicationRunsNotice(
            runIds: _applyRuns,
            singleMessage: 'Started. Each job shows its real result here once it is confirmed.',
            singleActionLabel: 'Follow application progress',
          ),
        ],
        if (count > 0) ...[
          if (_selecting)
            _line(
              ready.isEmpty
                  ? Text('No job here can be selected', style: _small)
                  : NrLink(
                      allPicked ? 'Clear selection' : 'Select all',
                      onPressed: _applying
                          ? null
                          : () => setState(() {
                              _picking = true;
                              _picked.clear();
                              if (!allPicked) _picked.addAll(ready);
                            }),
                    ),
              null,
            )
          else
            _line(
              Text('Tap a job to read it and apply', style: _small),
              ready.isEmpty
                  ? null
                  : NrLink(
                      'Select several',
                      onPressed: _applying
                          ? null
                          : () => setState(() => _picking = true),
                    ),
            ),
          if (_selecting && _picked.isEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: s8),
              child: Text(
                'Tick jobs, then tap Review selected to apply.',
                style: _small,
              ),
            ),
          NrGroup(
            dividerIndent: JobCard.indentOf(context),
            children: [
              for (final job in _jobs)
                JobCard(
                  job: job,
                  selecting: _selecting,
                  selected: _picked.contains(jobId(job)),
                  busy: _applying,
                  onSelect: (selected) => setState(() {
                    final id = jobId(job);
                    if (id == null) return;
                    _picking = true;
                    selected ? _picked.add(id) : _picked.remove(id);
                  }),
                  onReview: () => _apply([job]),
                ),
            ],
          ),
          if (_runId != null) ...[
            const SizedBox(height: nrBlockGap),
            // Bug 11: the Jobs tab filtered to this search's jobs.
            NrButton(
              key: const ValueKey('search-results:open-jobs'),
              label: 'Open in Jobs',
              icon: 'briefcase',
              kind: NrButtonKind.tonal,
              onPressed: () => context.go(
                '/jobs?run_id=${Uri.encodeQueryComponent(_runId!)}',
              ),
            ),
          ],
        ] else ...[
          if (_error != null || _searchWarning != null)
            const SizedBox(height: nrBlockGap),
          NrCard(
            child: NrEmpty(
              kind: NrIllustrationKind.search,
              title: 'No matches this time',
              message: 'Try another role, another place or more job boards. The filters in your profile can also narrow the results.',
              actionLabel: 'Change the search',
              onAction: _newSearch,
            ),
          ),
        ],
      ],
    );
  }
}
