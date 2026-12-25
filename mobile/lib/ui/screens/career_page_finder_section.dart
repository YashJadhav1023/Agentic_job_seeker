import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'tool_run_screen.dart' show requireClientFrom;

enum CareerSubMode { sites, findOnPage }

enum CareerFinderPhase { idle, scanning, done }

class CareerPageFinderState {
  const CareerPageFinderState({
    this.subMode = CareerSubMode.sites,
    this.urlsText = '',
    this.roleText = '',
    this.locationText = '',
    this.profilePrefilled = false,
    this.phase = CareerFinderPhase.idle,
    this.runId,
    this.pagesDone = 0,
    this.pagesTotal = 0,
    this.currentTarget = '',
    this.pages = const [],
    this.jobs = const [],
    this.selectedIds = const {},
    this.dryRun = true,
    this.applying = false,
    this.error,
    this.applyRuns = const [],
    this.skippedReasons = const {},
    this.savedNew = 0,
    this.initializedSelection = false,
  });

  final CareerSubMode subMode;
  final String urlsText;
  final String roleText;
  final String locationText;
  final bool profilePrefilled;
  final CareerFinderPhase phase;
  final String? runId;
  final int pagesDone;
  final int pagesTotal;
  final String currentTarget;
  final List<Map<String, dynamic>> pages;
  final List<Map<String, dynamic>> jobs;
  final Set<int> selectedIds;
  final bool dryRun;
  final bool applying;
  final String? error;
  final List<String> applyRuns;
  final Map<int, String> skippedReasons;
  final int savedNew;
  final bool initializedSelection;

  CareerPageFinderState copyWith({
    CareerSubMode? subMode,
    String? urlsText,
    String? roleText,
    String? locationText,
    bool? profilePrefilled,
    CareerFinderPhase? phase,
    String? runId,
    bool clearRunId = false,
    int? pagesDone,
    int? pagesTotal,
    String? currentTarget,
    List<Map<String, dynamic>>? pages,
    List<Map<String, dynamic>>? jobs,
    Set<int>? selectedIds,
    bool? dryRun,
    bool? applying,
    String? error,
    bool clearError = false,
    List<String>? applyRuns,
    Map<int, String>? skippedReasons,
    int? savedNew,
    bool? initializedSelection,
  }) => CareerPageFinderState(
    subMode: subMode ?? this.subMode,
    urlsText: urlsText ?? this.urlsText,
    roleText: roleText ?? this.roleText,
    locationText: locationText ?? this.locationText,
    profilePrefilled: profilePrefilled ?? this.profilePrefilled,
    phase: phase ?? this.phase,
    runId: clearRunId ? null : (runId ?? this.runId),
    pagesDone: pagesDone ?? this.pagesDone,
    pagesTotal: pagesTotal ?? this.pagesTotal,
    currentTarget: currentTarget ?? this.currentTarget,
    pages: pages ?? this.pages,
    jobs: jobs ?? this.jobs,
    selectedIds: selectedIds ?? this.selectedIds,
    dryRun: dryRun ?? this.dryRun,
    applying: applying ?? this.applying,
    error: clearError ? null : (error ?? this.error),
    applyRuns: applyRuns ?? this.applyRuns,
    skippedReasons: skippedReasons ?? this.skippedReasons,
    savedNew: savedNew ?? this.savedNew,
    initializedSelection: initializedSelection ?? this.initializedSelection,
  );
}

List<String> parseCareerTargets(String raw) => raw
    .split(RegExp(r'[\s,;]+'))
    .map((e) => e.trim())
    .where((e) => e.isNotEmpty)
    .toSet()
    .toList();

bool _canPickCareerJob(Map<String, dynamic> job) {
  final id = jobId(job);
  if (id == null || id <= 0) return false;
  return !const {
    'applied',
    'already_applied',
    'queued',
    'running',
  }.contains(jobState(job));
}

class CareerPageFinderNotifier extends Notifier<CareerPageFinderState> {
  Timer? _timer;
  bool _polling = false;
  int _generation = 0;

  @override
  CareerPageFinderState build() {
    ref.onDispose(() {
      _timer?.cancel();
      _timer = null;
    });
    return const CareerPageFinderState();
  }

  void setSubMode(CareerSubMode mode) {
    state = state.copyWith(subMode: mode);
  }

  void setUrlsText(String value) {
    state = state.copyWith(urlsText: value, clearError: true);
  }

  void setRoleText(String value) {
    state = state.copyWith(roleText: value);
  }

  void setLocationText(String value) {
    state = state.copyWith(locationText: value);
  }

  void prefillFromProfile({required String role, required String location}) {
    if (state.profilePrefilled) return;
    state = state.copyWith(
      profilePrefilled: true,
      roleText: state.roleText.isEmpty ? role : state.roleText,
      locationText: state.locationText.isEmpty ? location : state.locationText,
    );
  }

  void setDryRun(bool dryRun) {
    state = state.copyWith(dryRun: dryRun);
  }

  void toggleJob(int id, bool selected) {
    final next = {...state.selectedIds};
    if (selected) {
      next.add(id);
    } else {
      next.remove(id);
    }
    state = state.copyWith(selectedIds: next);
  }

  void selectMatching() {
    final next = state.jobs
        .where((j) => j['matches_profile'] == true && _canPickCareerJob(j))
        .map(jobId)
        .whereType<int>()
        .toSet();
    state = state.copyWith(selectedIds: next);
  }

  void selectAll() {
    final next = state.jobs
        .where(_canPickCareerJob)
        .map(jobId)
        .whereType<int>()
        .toSet();
    state = state.copyWith(selectedIds: next);
  }

  void clearSelection() {
    state = state.copyWith(selectedIds: const {});
  }

  void setApplying(bool applying) {
    state = state.copyWith(applying: applying);
  }

  void recordLaunch(ApplicationLaunch launch) {
    final skipMap = {...state.skippedReasons};
    for (final item in launch.skipped) {
      final id = int.tryParse('${item['job_id'] ?? ''}');
      final reason = '${item['reason'] ?? 'Skipped'}'.trim();
      if (id != null && reason.isNotEmpty) {
        skipMap[id] = reason;
      }
    }
    final nextJobs = state.jobs.map((job) {
      final id = jobId(job);
      final jobRunId = id == null ? null : launch.runIdFor(id);
      if (id != null &&
          launch.acceptedIds.contains(id) &&
          jobRunId != null &&
          jobRunId.isNotEmpty) {
        skipMap.remove(id);
        return {
          ...job,
          'application_state': 'queued',
          'active_run_id': jobRunId,
        };
      }
      return job;
    }).toList();
    final nextSelected = {...state.selectedIds}..removeAll(launch.acceptedIds);
    state = state.copyWith(
      jobs: nextJobs,
      selectedIds: nextSelected,
      skippedReasons: skipMap,
      applyRuns: launch.runIds.isNotEmpty ? launch.runIds : state.applyRuns,
    );
  }

  Future<void> startScan(ApiClient client) async {
    final urls = parseCareerTargets(state.urlsText);
    if (urls.isEmpty) {
      state = state.copyWith(
        error: 'Enter at least one career page link, ATS board link, or company domain.',
      );
      return;
    }
    final gen = ++_generation;
    _timer?.cancel();
    state = state.copyWith(
      phase: CareerFinderPhase.scanning,
      clearError: true,
      clearRunId: true,
      pagesDone: 0,
      pagesTotal: urls.length,
      currentTarget: urls.first,
      pages: const [],
      jobs: const [],
      selectedIds: const {},
      applyRuns: const [],
      skippedReasons: const {},
      savedNew: 0,
      initializedSelection: false,
    );
    try {
      final res = await client.call('career_page_scan', {
        'urls': urls,
        if (state.roleText.trim().isNotEmpty) 'role': state.roleText.trim(),
        if (state.locationText.trim().isNotEmpty)
          'location': state.locationText.trim(),
      });
      if (gen != _generation) return;
      if (res.isError || res.runId == null) {
        throw ApiException(res.error ?? 'Career page scan could not be started.');
      }
      state = state.copyWith(runId: res.runId);
      _timer = Timer.periodic(
        const Duration(seconds: 3),
        (_) => unawaited(poll(client)),
      );
      await poll(client);
    } catch (e) {
      if (gen == _generation) {
        state = state.copyWith(
          phase: CareerFinderPhase.idle,
          error: stopRefusalMessage(e) ?? '$e',
        );
      }
    }
  }

  Future<void> poll(ApiClient client) async {
    final id = state.runId;
    final gen = _generation;
    if (id == null || _polling) return;
    _polling = true;
    try {
      final run = await client.run(id, tail: 8);
      if (gen != _generation) return;
      final stillActive = run['queued'] == true || run['running'] == true;
      await _loadResults(client, id, gen, finished: !stillActive, run: run);
      if (!stillActive) {
        _timer?.cancel();
        _timer = null;
      }
    } catch (e) {
      if (gen == _generation) {
        state = state.copyWith(
          error: 'Progress is temporarily unavailable: $e',
        );
      }
    } finally {
      _polling = false;
    }
  }

  Future<void> refreshResults(ApiClient client) async {
    final id = state.runId;
    if (id == null) return;
    await _loadResults(client, id, _generation, finished: true);
  }

  Future<void> _loadResults(
    ApiClient client,
    String id,
    int gen, {
    required bool finished,
    Map<String, dynamic>? run,
  }) async {
    final res = await client.call('career_page_results', {'run_id': id});
    if (gen != _generation) return;
    if (res.result is! Map) {
      if (finished && run != null && run['state'] != 'ok') {
        state = state.copyWith(
          phase: CareerFinderPhase.done,
          error: res.error ?? 'Scan stopped before saving results.',
        );
      }
      return;
    }
    final data = (res.result as Map).cast<String, dynamic>();
    if (data['error'] == 'no results yet' && !finished) {
      return;
    }
    final pages = (data['pages'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
    final jobs = (data['jobs'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
    final pagesDone = int.tryParse('${data['pages_done'] ?? pages.length}') ?? pages.length;
    final pagesTotal = int.tryParse('${data['pages_total'] ?? state.pagesTotal}') ?? state.pagesTotal;
    final savedNew = int.tryParse('${data['saved_new'] ?? state.savedNew}') ?? state.savedNew;
    final currentTarget = '${data['current_target'] ?? state.currentTarget}';

    var nextSelected = state.selectedIds;
    var initSel = state.initializedSelection;
    if (finished && !initSel) {
      nextSelected = jobs
          .where((j) => j['matches_profile'] == true && _canPickCareerJob(j))
          .map(jobId)
          .whereType<int>()
          .toSet();
      initSel = true;
    } else if (finished) {
      final validIds = jobs.where(_canPickCareerJob).map(jobId).whereType<int>().toSet();
      nextSelected = nextSelected.intersection(validIds);
    }

    final runError = finished && data['status'] == 'failed' && jobs.isEmpty
        ? '${data['error'] ?? 'None of the career pages could be read.'}'
        : null;

    state = state.copyWith(
      phase: finished ? CareerFinderPhase.done : CareerFinderPhase.scanning,
      pagesDone: pagesDone,
      pagesTotal: pagesTotal,
      currentTarget: currentTarget,
      pages: pages,
      jobs: jobs,
      savedNew: savedNew,
      selectedIds: nextSelected,
      initializedSelection: initSel,
      error: runError,
      clearError: runError == null,
    );
  }
}

final careerPageFinderProvider =
    NotifierProvider<CareerPageFinderNotifier, CareerPageFinderState>(
      CareerPageFinderNotifier.new,
    );

class CareerPageFinderSection extends ConsumerStatefulWidget {
  const CareerPageFinderSection({super.key});

  @override
  ConsumerState<CareerPageFinderSection> createState() =>
      _CareerPageFinderSectionState();
}

class _CareerPageFinderSectionState
    extends ConsumerState<CareerPageFinderSection> {
  late final TextEditingController _urls;
  late final TextEditingController _role;
  late final TextEditingController _location;

  @override
  void initState() {
    super.initState();
    final st = ref.read(careerPageFinderProvider);
    _urls = TextEditingController(text: st.urlsText);
    _role = TextEditingController(text: st.roleText);
    _location = TextEditingController(text: st.locationText);
    if (ref.read(clientProvider) != null && !st.profilePrefilled) {
      unawaited(_prefillProfile());
    }
  }

  Future<void> _prefillProfile() async {
    try {
      final response = await requireClientFrom(ref).profile();
      if (!mounted) return;
      final search = (response['profile'] as Map?)?['search'] as Map?;
      final kws = ((search?['keywords'] as List?) ?? const [])
          .map((e) => '$e'.trim())
          .where((e) => e.isNotEmpty)
          .toList();
      final locs = ((search?['locations'] as List?) ?? const [])
          .map((e) => '$e'.trim())
          .where((e) => e.isNotEmpty && e.toLowerCase() != 'all')
          .toList();
      final role = kws.take(2).join(', ');
      final loc = locs.take(2).join(', ');
      ref
          .read(careerPageFinderProvider.notifier)
          .prefillFromProfile(role: role, location: loc);
      final updated = ref.read(careerPageFinderProvider);
      if (_role.text.isEmpty && updated.roleText.isNotEmpty) {
        _role.text = updated.roleText;
      }
      if (_location.text.isEmpty && updated.locationText.isNotEmpty) {
        _location.text = updated.locationText;
      }
    } catch (_) {
      // Form stays usable without profile prefill.
    }
  }

  @override
  void dispose() {
    _urls.dispose();
    _role.dispose();
    _location.dispose();
    super.dispose();
  }

  Future<void> _startScan() async {
    final notifier = ref.read(careerPageFinderProvider.notifier);
    notifier.setUrlsText(_urls.text);
    notifier.setRoleText(_role.text);
    notifier.setLocationText(_location.text);
    await notifier.startScan(requireClientFrom(ref));
  }

  Future<void> _reviewAndApply() async {
    final st = ref.read(careerPageFinderProvider);
    final selected = st.jobs
        .where((j) => st.selectedIds.contains(jobId(j)))
        .toList();
    final ids = selected.map(jobId).whereType<int>().toList();
    if (st.applying || ids.isEmpty || exceedsSelectionLimit(context, ids)) {
      return;
    }
    final notifier = ref.read(careerPageFinderProvider.notifier);
    final preview = await reviewApplications(
      context,
      selected,
      preview: st.dryRun,
    );
    if (!mounted || preview == null) return;
    notifier.setApplying(true);
    try {
      final res = await requireClientFrom(ref).call('apply_to_jobs', {
        'job_ids': ids,
        'dry_run': preview,
      });
      if (!mounted) return;
      final hasRun = res.runId != null || res.runIds.isNotEmpty;
      final launch = ApplicationLaunch.fromResult(
        res.result,
        ids,
        failed: res.isError || !hasRun,
      );
      if ((res.isError && launch.skipped.isEmpty) ||
          (!hasRun && launch.skipped.isEmpty)) {
        throw ApiException(
          res.error ?? 'The application task could not be started.',
        );
      }
      notifier.recordLaunch(launch);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      ref.invalidate(jobsProvider);
      showApplicationLaunchFeedback(
        context,
        launch,
        selected,
        preview: preview,
        runId: res.runId,
      );
    } catch (e) {
      if (mounted) {
        showLaunchError(context, e);
      }
    } finally {
      if (mounted) notifier.setApplying(false);
    }
  }

  Future<void> _openUrl(String raw) async {
    final uri = Uri.tryParse(raw.trim());
    if (uri == null || (uri.scheme != 'http' && uri.scheme != 'https')) return;
    await launchUrl(uri, mode: LaunchMode.externalApplication);
  }

  Widget _fieldIcon(String icon) => Padding(
    padding: const EdgeInsets.only(left: 14, right: 8),
    child: LucideIcon(icon, size: 16, color: AppTheme.textMutedOf(context)),
  );

  static const _iconBox = BoxConstraints(minWidth: 38, minHeight: 20);

  @override
  Widget build(BuildContext context) {
    final st = ref.watch(careerPageFinderProvider);
    final notifier = ref.read(careerPageFinderProvider.notifier);
    final fieldStyle = nrText(context, size: 13);
    final failedPages = st.pages
        .where(
          (p) =>
              p['status'] == 'error' ||
              '${p['error'] ?? ''}'.trim().isNotEmpty,
        )
        .toList();
    final matchingCount = st.jobs
        .where((j) => j['matches_profile'] == true)
        .length;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        NrCard(
          key: const ValueKey('career-finder-card'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  NrIconTile(
                    'link-2',
                    size: 36,
                    iconSize: 18,
                    background: AppTheme.primarySoftOf(context),
                    foreground: AppTheme.primaryDeepOf(context),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Find jobs on career page',
                      style: nrText(
                        context,
                        size: 14.5,
                        weight: FontWeight.w800,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                'Paste career page links, Greenhouse / Lever / Ashby / Workday board links, or company domains. Every open role is listed below and saved without duplicates.',
                style: nrText(
                  context,
                  size: 12,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 14),
              TextField(
                key: const ValueKey('career-finder-urls'),
                controller: _urls,
                style: fieldStyle,
                minLines: 2,
                maxLines: 4,
                onChanged: notifier.setUrlsText,
                decoration: nrInputDecoration(
                  context,
                  hintText:
                      'e.g. https://boards.greenhouse.io/acme, stripe.com',
                  prefixIcon: _fieldIcon('globe'),
                ).copyWith(prefixIconConstraints: _iconBox),
              ),
              Padding(
                padding: const EdgeInsets.only(left: 4, top: 4),
                child: Text(
                  'Separate multiple links or domains with commas or new lines.',
                  style: nrText(
                    context,
                    size: 10.5,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                key: const ValueKey('career-finder-role'),
                controller: _role,
                style: fieldStyle,
                onChanged: notifier.setRoleText,
                decoration: nrInputDecoration(
                  context,
                  hintText: 'Role (optional, prefilled from profile)',
                  prefixIcon: _fieldIcon('briefcase'),
                ).copyWith(prefixIconConstraints: _iconBox),
              ),
              const SizedBox(height: 10),
              TextField(
                key: const ValueKey('career-finder-location'),
                controller: _location,
                style: fieldStyle,
                onChanged: notifier.setLocationText,
                decoration: nrInputDecoration(
                  context,
                  hintText: 'Location (optional, prefilled from profile)',
                  prefixIcon: _fieldIcon('map-pin'),
                ).copyWith(prefixIconConstraints: _iconBox),
              ),
            ],
          ),
        ),
        if (st.error != null) ...[
          const SizedBox(height: 12),
          InfoNotice(message: st.error!, attention: true),
        ],
        const SizedBox(height: 14),
        NrGradientButton(
          key: const ValueKey('career-finder-submit'),
          label: st.phase == CareerFinderPhase.scanning
              ? 'Reading career pages…'
              : 'Find jobs',
          icon: 'search',
          onPressed: st.phase == CareerFinderPhase.scanning ? null : _startScan,
        ),
        if (st.phase == CareerFinderPhase.scanning) ...[
          const SizedBox(height: 14),
          NrCard(
            key: const ValueKey('career-finder-progress'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Reading ${st.pagesDone} of ${st.pagesTotal} page${st.pagesTotal == 1 ? '' : 's'}…',
                  style: nrText(context, size: 13, weight: FontWeight.w700),
                ),
                if (st.currentTarget.isNotEmpty) ...[
                  const SizedBox(height: 4),
                  Text(
                    st.currentTarget,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(
                      context,
                      size: 11.5,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ],
                const SizedBox(height: 10),
                LinearProgressIndicator(
                  value: st.pagesTotal > 0 ? st.pagesDone / st.pagesTotal : null,
                ),
                if (st.jobs.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Text(
                    '${st.jobs.length} job${st.jobs.length == 1 ? '' : 's'} found so far',
                    style: nrText(
                      context,
                      size: 11.5,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
        if (failedPages.isNotEmpty) ...[
          const SizedBox(height: 14),
          NrCard(
            key: const ValueKey('career-finder-page-errors'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Could not read ${failedPages.length} page${failedPages.length == 1 ? '' : 's'}',
                  style: nrText(
                    context,
                    size: 12.5,
                    weight: FontWeight.w800,
                    color: AppTheme.warnOf(context),
                  ),
                ),
                const SizedBox(height: 6),
                for (final p in failedPages)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(
                      '${p['target']}: ${p['error']}',
                      style: nrText(
                        context,
                        size: 11.5,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ],
        if (st.phase == CareerFinderPhase.done || st.jobs.isNotEmpty) ...[
          const SizedBox(height: 16),
          NrCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    Text(
                      '${st.jobs.length} job${st.jobs.length == 1 ? '' : 's'} found · $matchingCount matching · ${st.savedNew} new saved',
                      style: nrText(context, size: 13, weight: FontWeight.w800),
                    ),
                    if (st.runId != null)
                      TextButton.icon(
                        key: const ValueKey('career-finder-refresh'),
                        onPressed: () =>
                            notifier.refreshResults(requireClientFrom(ref)),
                        icon: const Icon(Icons.refresh_rounded, size: 16),
                        label: const Text('Refresh results'),
                      ),
                  ],
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    ChoiceChip(
                      key: const ValueKey('career-finder-mode:dry'),
                      label: const Text('Dry run'),
                      selected: st.dryRun,
                      onSelected: (_) => notifier.setDryRun(true),
                    ),
                    ChoiceChip(
                      key: const ValueKey('career-finder-mode:live'),
                      label: const Text('Auto apply'),
                      selected: !st.dryRun,
                      onSelected: (_) => notifier.setDryRun(false),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  st.dryRun
                      ? 'Dry run: fills and previews forms, never presses Submit.'
                      : 'Auto apply: submits live applications with confirmation and all safety guards.',
                  style: nrText(
                    context,
                    size: 11,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton(
                      onPressed: matchingCount == 0 || st.applying
                          ? null
                          : notifier.selectMatching,
                      child: const Text('Select matching'),
                    ),
                    OutlinedButton(
                      onPressed: st.jobs.isEmpty || st.applying
                          ? null
                          : notifier.selectAll,
                      child: const Text('Select all'),
                    ),
                    if (st.selectedIds.isNotEmpty)
                      TextButton(
                        onPressed: st.applying ? null : notifier.clearSelection,
                        child: const Text('Clear'),
                      ),
                    FilledButton.icon(
                      key: const ValueKey('career-finder-review'),
                      onPressed: st.selectedIds.isEmpty || st.applying
                          ? null
                          : _reviewAndApply,
                      icon: st.applying
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.fact_check_outlined, size: 18),
                      label: Text('Review selected (${st.selectedIds.length})'),
                    ),
                  ],
                ),
              ],
            ),
          ),
          if (st.applyRuns.isNotEmpty) ...[
            const SizedBox(height: 12),
            ApplicationRunsNotice(
              runIds: st.applyRuns,
              singleMessage:
                  'Application task started. Tap Refresh results above to see each job outcome.',
              singleActionLabel: 'Follow application progress',
            ),
          ],
          const SizedBox(height: 12),
          if (st.jobs.isEmpty)
            const EmptyState(
              icon: Icons.search_off_rounded,
              title: 'No open jobs found',
              message:
                  'Try another career page link or ATS board URL. Any unreadable pages are listed above.',
            ),
          for (final job in st.jobs) ...[
            _CareerFoundJobCard(
              job: job,
              selected: st.selectedIds.contains(jobId(job)),
              skipReason: st.skippedReasons[jobId(job)],
              busy: st.applying,
              onToggle: (val) {
                final id = jobId(job);
                if (id != null) notifier.toggleJob(id, val);
              },
              onOpenLink: () => _openUrl('${job['url'] ?? ''}'),
            ),
            const SizedBox(height: 10),
          ],
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: () => context.go('/jobs'),
              icon: const LucideIcon('briefcase', size: 14),
              label: const Text('Open Jobs pipeline'),
            ),
          ),
        ],
      ],
    );
  }
}

class _CareerFoundJobCard extends StatelessWidget {
  const _CareerFoundJobCard({
    required this.job,
    required this.selected,
    required this.skipReason,
    required this.busy,
    required this.onToggle,
    required this.onOpenLink,
  });

  final Map<String, dynamic> job;
  final bool selected;
  final String? skipReason;
  final bool busy;
  final ValueChanged<bool> onToggle;
  final VoidCallback onOpenLink;

  ({String label, String detail, Color bg, Color fg})? _resultChip(
    BuildContext context,
  ) {
    final state = jobState(job);
    final outcome = job['application_outcome'] is Map
        ? (job['application_outcome'] as Map).cast<String, dynamic>()
        : const <String, dynamic>{};
    final reason = '${outcome['reason'] ?? job['reason'] ?? ''}'.trim();
    if (skipReason != null && skipReason!.isNotEmpty) {
      return (
        label: 'Skipped',
        detail: skipReason!,
        bg: AppTheme.softOf(context),
        fg: AppTheme.textSecondaryOf(context),
      );
    }
    return switch (state) {
      'previewed' || 'dry_filled' || 'preview_ready' => (
        label: 'Previewed',
        detail: reason,
        bg: AppTheme.primarySoftOf(context),
        fg: AppTheme.primaryTextOf(context),
      ),
      'applied' || 'already_applied' => (
        label: state == 'already_applied' ? 'Already applied' : 'Applied',
        detail: reason,
        bg: AppTheme.successSoftOf(context),
        fg: AppTheme.successOf(context),
      ),
      'queued' || 'running' => (
        label: state == 'running' ? 'Running' : 'Queued',
        detail: '',
        bg: AppTheme.primarySoftOf(context),
        fg: AppTheme.primaryTextOf(context),
      ),
      'requires_input' ||
      'human_check' ||
      'login_required' ||
      'needs_review' ||
      'form_unconfirmed' ||
      'form_submitted' ||
      'failed' ||
      'error' => (
        label: 'Needs review',
        detail: reason,
        bg: AppTheme.warnSoftOf(context),
        fg: AppTheme.warnOf(context),
      ),
      _ => null,
    };
  }

  @override
  Widget build(BuildContext context) {
    final title = jobText(job, 'title', 'Untitled role');
    final company = jobText(job, 'company', 'Unknown company');
    final location = jobText(job, 'location');
    final url = jobText(job, 'url');
    final score = (job['score'] as num?)?.round() ?? 0;
    final matches = job['matches_profile'] == true;
    final matchReason = jobText(job, 'match_reason');
    final selectable = _canPickCareerJob(job);
    final result = _resultChip(context);

    return NrCard(
      padding: const EdgeInsets.all(12),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Checkbox(
            value: selected,
            onChanged: (!selectable || busy)
                ? null
                : (v) => onToggle(v == true),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: nrText(context, size: 13.5, weight: FontWeight.w800),
                ),
                const SizedBox(height: 2),
                Text(
                  [company, if (location.isNotEmpty) location].join(' · '),
                  style: nrText(
                    context,
                    size: 11.5,
                    color: AppTheme.textSecondaryOf(context),
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    NrBadge(
                      '$score% match',
                      fontSize: 10.5,
                      background: AppTheme.softOf(context),
                      foreground: AppTheme.textOf(context),
                    ),
                    NrBadge(
                      matches ? 'Matches profile' : 'No match',
                      fontSize: 10.5,
                      background: matches
                          ? AppTheme.successSoftOf(context)
                          : AppTheme.softOf(context),
                      foreground: matches
                          ? AppTheme.successOf(context)
                          : AppTheme.textMutedOf(context),
                    ),
                    if (result != null)
                      NrBadge(
                        result.label,
                        fontSize: 10.5,
                        background: result.bg,
                        foreground: result.fg,
                      ),
                  ],
                ),
                if (!matches && matchReason.isNotEmpty) ...[
                  const SizedBox(height: 4),
                  Text(
                    'Reason: $matchReason',
                    style: nrText(
                      context,
                      size: 11,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ],
                if (result != null && result.detail.isNotEmpty) ...[
                  const SizedBox(height: 4),
                  Text(
                    result.detail,
                    style: nrText(
                      context,
                      size: 11,
                      color: result.fg,
                    ),
                  ),
                ],
                if (url.isNotEmpty) ...[
                  const SizedBox(height: 4),
                  InkWell(
                    onTap: onOpenLink,
                    child: Text(
                      url,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: 11,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}
