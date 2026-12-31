import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/automation_status.dart';
import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/decision_widgets.dart';
import '../widgets/direct_update.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/polling_helper.dart';
import '../widgets/queue_banner.dart';
import '../widgets/review_widgets.dart';
import '../widgets/today_activity_sheet.dart';
import 'feature_menu_screen.dart'
    show confirmAutomaticModeOff, fullAutopilot, setAutomatedRuns;
import 'runs_screen.dart'
    show cancelTask, runNotice, runOutcomes, runPhase, runProgress, runTitle;

/// Job sites the hub keeps a saved sign-in for, in display order.
const homePlatforms = <(String, String)>[
  ('linkedin', 'LinkedIn'),
  ('naukri', 'Naukri'),
  ('indeed', 'Indeed'),
];

List<String> linkedPlatforms(Map<String, dynamic> status) {
  final sessions = status['login_sessions_saved'] as Map? ?? const {};
  return [
    for (final p in homePlatforms)
      if (sessions[p.$1] == true) p.$2,
  ];
}

/// Home tab. Answers, in order: what needs the owner, what runs now, what
/// happened today, what happens by itself. Everything comes from live server
/// state; what did not load is said, never shown as nothing.
class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});
  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with WidgetsBindingObserver {
  late final AdaptivePoller _poller;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _poller = AdaptivePoller(
      onPoll: () {
        if (!mounted || ref.read(clientProvider) == null) return;
        if (!ref.read(runsProvider).isLoading) {
          ref.invalidate(runsProvider);
        }
        // While a run is active only the runs list is polled, as before.
        // The heavier status call is refreshed on the idle tick.
        if (!_poller.isActive) _refreshStatus();
      },
    )..start();
  }

  void _refreshStatus() {
    if (!mounted || ref.read(clientProvider) == null) return;
    if (!ref.read(statusProvider).isLoading) {
      ref.invalidate(statusProvider);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _poller.handleLifecycle(state);
    if (state == AppLifecycleState.resumed) _refreshStatus();
  }

  @override
  void dispose() {
    _poller.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _refresh() async {
    ref.invalidate(runsProvider);
    ref.invalidate(attentionProvider);
    ref.invalidate(queueProvider);
    ref.invalidate(pendingQuestionsProvider);
    ref.invalidate(reviewProvider);
    ref.invalidate(waitingDecisionsProvider);
    try {
      await ref.refresh(statusProvider.future).then<void>((_) {});
    } catch (_) {
      // The watched provider renders the failure and a retry action.
    }
  }

  @override
  Widget build(BuildContext context) {
    _poller.setVisible(TickerMode.valuesOf(context).enabled);
    final configured = ref.watch(clientProvider) != null;
    if (!configured) {
      _poller.setActive(false);
      return const Scaffold(
        body: NrPage(
          light: NrLight.home,
          header: _HomeHeader(greeting: 'Welcome', connected: false),
          children: [_FirstSteps(null), DirectUpdatePanel()],
        ),
      );
    }
    final status = ref.watch(statusProvider);
    final runs = ref.watch(runsProvider);
    final statusRuns = status.value?['runs'] as Map?;
    final hasActiveStatusRuns =
        ((statusRuns?['running'] as List?)?.isNotEmpty ?? false) ||
        ((statusRuns?['queued'] as List?)?.isNotEmpty ?? false);
    final running =
        runs.value?.any((run) => runPhase(run) == 'running') ?? false;
    final queued = runs.value?.any((run) => runPhase(run) == 'queued') ?? false;
    // The runs list is the live source once it has loaded. The status snapshot is not refreshed while a run is
    // active, so it would keep the fast timer on after the run ends; it is only used before the list loads.
    final active = runs.hasValue ? running || queued : hasActiveStatusRuns;
    final wasActive = _poller.isActive;
    _poller.setActive(active);
    if (wasActive && !active) {
      // The run just ended: bring the status counts up to date once.
      WidgetsBinding.instance.addPostFrameCallback((_) => _refreshStatus());
    }
    return Scaffold(
      body: status.when(
        skipLoadingOnRefresh: true,
        skipLoadingOnReload: true,
        skipError: status.keepsOldValue,
        loading: () => _loadingPage(_greeting(null)),
        error: (e, _) => NrPage(
          onRefresh: _refresh,
          light: NrLight.home,
          header: _HomeHeader(greeting: _greeting(null)),
          children: [
            ErrorPanel(error: e, onRetry: _refresh),
            const DirectUpdatePanel(),
          ],
        ),
        data: (data) {
          final setup = _SetupState(data);
          if (setup.incomplete && !runs.hasValue && !runs.hasError) {
            return _loadingPage(_greeting(data));
          }
          // Once a task has run, the app is in use: a step that breaks later
          // comes back alone and the rest of Home stays.
          final first =
              setup.incomplete &&
              (runs.value?.every(
                    (r) => '${r['kind'] ?? ''}'.startsWith('login'),
                  ) ??
                  false);
          final header = _HomeHeader(greeting: _greeting(data));
          final old = [
            if (status.keepsOldValue)
              Padding(
                key: const ValueKey('page-old'),
                padding: const EdgeInsets.only(bottom: s8),
                child: NrPartError(
                  'This page may be old. It could not be refreshed.',
                  onRetry: _refresh,
                ),
              )
            else // Holds the place, so the parts below keep what is typed.
              const SizedBox.shrink(),
          ];
          if (first) {
            return NrPage(
              onRefresh: _refresh,
              light: NrLight.home,
              header: header,
              children: [
                const AttentionBanner(oneAtATime: true),
                ...old,
                _FirstSteps(setup, onRefresh: _refresh),
                const DirectUpdatePanel(),
              ],
            );
          }
          final waiting = _Waiting(ref);
          return NrPage(
            onRefresh: _refresh,
            light: running ? NrLight.running : NrLight.home,
            header: header,
            children: [
              const AttentionBanner(
                oneAtATime: true,
                titleType: NrType.display,
              ),
              ...old,
              _NeedsYouBlock(urgent: waiting.requests > 0),
              _PausedServices(data),
              if (setup.incomplete) ...[
                _BrokenStep(setup, filled: !waiting.any),
                const SizedBox(height: nrBlockGap),
              ],
              _NowCard(
                data: data,
                runs: runs,
                waiting: waiting.any || setup.incomplete,
              ),
              const SizedBox(height: nrBlockGap),
              // Not while there is no resume or site to work with.
              if (!setup.incomplete) const _CaughtUp(),
              _TodayTiles(data),
              const SizedBox(height: s8),
              _FindAndWeek(
                data: data,
                runs: runs.value,
                // The card above then has its own way to only find jobs.
                offersFind:
                    active ||
                    waiting.any ||
                    setup.incomplete ||
                    !runs.hasValue ||
                    AutomationStatus(data).paused,
              ),
              _AutomaticCard(data),
              const DirectUpdatePanel(),
              const _RunNotices(),
            ],
          );
        },
      ),
    );
  }

  Widget _loadingPage(String greeting) => NrPage(
    onRefresh: _refresh,
    light: NrLight.home,
    header: _HomeHeader(greeting: greeting),
    children: [
      Semantics(
        label: 'Loading',
        child: const Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: nrBlockGap,
          children: [
            NrSkeleton(height: 152, radius: AppTheme.radiusObject),
            NrSkeleton(height: 104, radius: AppTheme.radiusObject),
            NrPair(
              NrSkeleton(height: s64, radius: AppTheme.radiusObject),
              NrSkeleton(height: s64, radius: AppTheme.radiusObject),
              stack: false,
            ),
            NrSkeleton(height: 128, radius: AppTheme.radiusObject),
          ],
        ),
      ),
      const DirectUpdatePanel(),
    ],
  );

  String _greeting(Map<String, dynamic>? data) {
    if (data == null) return 'NextRole';
    final name = '${data['candidate'] ?? ''}'.trim();
    return name.isEmpty || name.toLowerCase() == 'your name'
        ? 'Hi there'
        : 'Hi ${name.split(RegExp(r'\s+')).first}';
  }
}

/// What waits for the owner right now, by what has loaded.
class _Waiting {
  _Waiting(WidgetRef ref)
    : requests = ref.watch(attentionProvider).value?.length ?? 0,
      jobs = reviewNeedsCount(ref.watch(reviewProvider).value) ?? 0,
      questions = _openQuestions(ref),
      messages =
          ref.watch(waitingDecisionsProvider).value?.messages.length ?? 0;
  final int requests;
  final int jobs;
  final int questions;

  /// Messages that may or may not have gone out. Old jobs that can be tried
  /// again are an offer and do not count.
  final int messages;

  int get total => requests + jobs + questions + messages;
  bool get any => total > 0;
}

/// Form questions still without an answer.
int _openQuestions(WidgetRef ref) => openQuestionCount(ref) ?? 0;

String _count(int n, String one, [String? many]) =>
    '$n ${n == 1 ? one : many ?? '${one}s'}';

class _HomeHeader extends ConsumerWidget {
  const _HomeHeader({required this.greeting, this.connected = true});
  final String greeting;
  final bool connected;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pending = connected ? _Waiting(ref).total : 0;
    return NrHeader(
      title: greeting,
      // The name of the app stands there once.
      overline: greeting == 'NextRole' ? null : 'NextRole',
      mark: true,
      back: false,
      actions: [
        Semantics(
          value: pending > 0 ? '$pending waiting' : null,
          child: NrIconButton(
            key: const ValueKey('home-bell'),
            icon: 'bell',
            tooltip: 'Review pending actions',
            badge: pending > 0,
            onPressed: () => showNrSheet<void>(
              context,
              builder: (_) => _HomeAlertsSheet(connected: connected),
            ),
          ),
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// What needs you

/// [reviewSplit] that breaks after a comma, never between a number and its word.
String _reviewLine(Map<String, dynamic>? review) =>
    reviewSplit(review).replaceAll(' ', '\u00A0').replaceAll(',\u00A0', ', ');

/// "2 to answer, 1 to sign in, 1 not confirmed, 3 others". Always adds up to
/// the number of jobs in the title, whatever kinds the server sends.
@visibleForTesting
String reviewSplit(Map<String, dynamic>? review) {
  final total = reviewNeedsCount(review) ?? 0;
  final counts = <String, int>{};
  final items = review?['items'];
  if (items is List) {
    for (final item in items.whereType<Map>()) {
      counts.update('${item['need']}', (n) => n + 1, ifAbsent: () => 1);
    }
  } else if (review?['counts'] case final Map raw) {
    for (final e in raw.entries) {
      if (e.value is num) counts['${e.key}'] = (e.value as num).toInt();
    }
  }
  final named = [
    for (final (key, words) in const [
      ('answer', 'to answer'),
      ('sign_in', 'to sign in'),
      // The site did not say the application arrived, so it is always named.
      ('check_sent', 'not confirmed'),
    ])
      if (counts[key] case final int n when n > 0) (n, words),
  ];
  final others = total - named.fold<int>(0, (sum, p) => sum + p.$1);
  if (named.isEmpty) return 'Open them to finish these applications.';
  return [
    for (final (n, words) in named) '$n $words',
    if (others > 0) '$others other${others == 1 ? '' : 's'}',
  ].join(', ');
}

/// The orange block: jobs that need the owner (the same number as the Jobs tab
/// and its dot) and unanswered questions. Says so when one did not load.
class _NeedsYouBlock extends ConsumerWidget {
  const _NeedsYouBlock({required this.urgent});

  /// A request with a time limit stands above and has the large size. The jobs
  /// and questions then are two plain rows.
  final bool urgent;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final review = ref.watch(reviewProvider);
    final open = ref.watch(pendingQuestionsProvider);
    final questions = _openQuestions(ref);
    final jobs = reviewNeedsCount(review.value) ?? 0;
    void openReview() => context.go('/jobs?stage=review');
    void openQuestions() => context.push('/questions');
    final waiting = ref.watch(waitingDecisionsProvider);
    final messages = waiting.value?.messages.length ?? 0;
    final jobsTitle = jobs == 1 ? '1 job needs you' : '$jobs jobs need you';

    final Widget? block;
    if (urgent) {
      block = jobs == 0 && questions == 0
          ? null
          : NrGroup(
              children: [
                if (jobs > 0)
                  NrListRow(
                    key: const ValueKey('home-pending'),
                    icon: 'list-checks',
                    tint: NrTint.needsYou,
                    title: jobsTitle,
                    subtitle: _reviewLine(review.value),
                    onTap: openReview,
                  ),
                if (questions > 0)
                  NrListRow(
                    key: const ValueKey('home-answer'),
                    icon: 'message-circle',
                    tint: NrTint.needsYou,
                    title: 'Answer ${_count(questions, 'question')}',
                    subtitle: 'Used again for the same question',
                    onTap: openQuestions,
                  ),
              ],
            );
    } else if (jobs > 0) {
      block = GestureDetector(
        key: const ValueKey('home-pending'),
        behavior: HitTestBehavior.opaque,
        excludeFromSemantics: true,
        onTap: openReview,
        child: questions == 0
            ? NrNeedsYou(
                title: jobsTitle,
                message: _reviewLine(review.value),
                actionLabel: jobs == 1 ? 'Show the job' : 'Show the jobs',
                actionKey: const ValueKey('home-review'),
                onAction: openReview,
              )
            : _JobsAndQuestions(
                title: jobsTitle,
                split: _reviewLine(review.value),
                action: jobs == 1 ? 'Show the job' : 'Show the jobs',
                onJobs: openReview,
                second: 'Answer ${_count(questions, 'question')}',
                onQuestions: openQuestions,
              ),
      );
    } else if (questions > 0) {
      block = NrNeedsYou(
        key: const ValueKey('home-questions'),
        title: '${_count(questions, 'question')} for you',
        message: 'Answer once and it is used again for the same question.',
        actionLabel: questions == 1 ? 'Answer it' : 'Answer them',
        actionKey: const ValueKey('home-answer'),
        onAction: openQuestions,
      );
    } else if (messages > 0) {
      block = NrNeedsYou(
        key: const ValueKey('home-messages'),
        title: unsureTitle(messages),
        message:
            'We don\'t know. Look where ${messages == 1 ? 'it' : 'they'} would be, then tell us.',
        actionLabel: messages == 1 ? 'Check it' : 'Check them',
        actionKey: const ValueKey('decide-messages'),
        onAction: () => context.push('/decisions'),
      );
    } else {
      block = null;
    }

    final receipts = openReceipts(
      review.value,
      ref.watch(refusedReceiptsProvider),
    );
    final rows = [
      if (receipts.isNotEmpty)
        NrListRow(
          key: const ValueKey('home-receipt'),
          icon: 'mail',
          tint: NrTint.needsYou,
          title: receipts.length == 1
              ? 'Is this mail for this job?'
              : 'Are these ${receipts.length} mails for your jobs?',
          subtitle: receipts.length == 1
              ? [
                  '${receipts.first['title'] ?? ''}'.trim(),
                  '${receipts.first['company'] ?? ''}'.trim(),
                ].where((s) => s.isNotEmpty).join(', ')
              : 'A Yes marks the job as applied.',
          // The question itself shows the whole name.
          subtitleMaxLines: 2,
          onTap: receipts.length == 1
              ? () => _askReceipt(context, receipts.first)
              : openReview,
        ),
      ...decisionRows(
        context,
        waiting.value,
        // Alone they are the orange block above.
        withMessages: urgent || jobs > 0 || questions > 0,
      ),
    ];

    final failed = [
      if (review.hasError)
        NrPartError(
          'Jobs that need you could not be loaded.',
          onRetry: () => ref.invalidate(reviewProvider),
        ),
      if (open.hasError)
        NrPartError(
          'Your open questions could not be loaded.',
          onRetry: () => ref.invalidate(pendingQuestionsProvider),
        ),
      if (waiting.hasError)
        NrPartError(
          'Messages that may not have been sent could not be loaded.',
          onRetry: () => ref.invalidate(waitingDecisionsProvider),
        ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (block != null) ...[block, const SizedBox(height: nrBlockGap)],
        if (rows.isNotEmpty) ...[
          NrGroup(key: const ValueKey('home-decisions'), children: rows),
          const SizedBox(height: nrBlockGap),
        ],
        if (failed.isNotEmpty) ...[
          NrCard(
            padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
            child: Column(children: failed),
          ),
          const SizedBox(height: nrBlockGap),
        ],
      ],
    );
  }
}

void _askReceipt(BuildContext context, Map<String, dynamic> job) {
  final messenger = ScaffoldMessenger.of(context);
  showNrSheet<void>(
    context,
    builder: (context) => NrSheet(
      title: 'One question',
      card: false,
      child: ReceiptQuestion(
        job: job,
        messenger: messenger,
        onAnswered: () => Navigator.pop(context),
      ),
    ),
  );
}

/// The orange block with both ways forward side by side, or one under the
/// other when the words do not fit.
class _JobsAndQuestions extends StatelessWidget {
  const _JobsAndQuestions({
    required this.title,
    required this.split,
    required this.action,
    required this.onJobs,
    required this.second,
    required this.onQuestions,
  });
  final String title;
  final String split;
  final String action;
  final VoidCallback onJobs;
  final String second;
  final VoidCallback onQuestions;

  @override
  Widget build(BuildContext context) => NrCard(
    color: NrColors.of(context).needsYouSoft,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(title, style: nrType(context, NrType.display)),
        const SizedBox(height: s8),
        Text(split, style: nrType(context, NrType.small)),
        const SizedBox(height: s16),
        LayoutBuilder(
          builder: (context, box) {
            double width(String text) {
              final painter = TextPainter(
                text: TextSpan(
                  text: text,
                  style: nrType(context, NrType.text, strong: true),
                ),
                textDirection: TextDirection.ltr,
                textScaler: MediaQuery.textScalerOf(context),
              )..layout();
              final width = painter.width;
              painter.dispose();
              return width;
            }

            final show = NrButton(
              key: const ValueKey('home-review'),
              label: action,
              kind: NrButtonKind.needsYou,
              onPressed: onJobs,
            );
            final answer = WarmLink(
              second,
              key: const ValueKey('home-answer'),
              centred: true,
              onPressed: onQuestions,
            );
            final fits =
                width(action) + s48 + s16 + width(second) <= box.maxWidth;
            return fits
                ? Row(
                    children: [
                      Expanded(child: show),
                      const SizedBox(width: s16),
                      answer,
                    ],
                  )
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: s8,
                    children: [show, answer],
                  );
          },
        ),
      ],
    ),
  );
}

/// Shared services that are down or paused: what stands still, that it goes on
/// by itself, and what the owner can do.
class _PausedServices extends StatelessWidget {
  const _PausedServices(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final services = pausedServices(data);
    if (services.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: nrBlockGap),
      child: NrGroup(
        key: const ValueKey('home-paused'),
        children: [
          for (final service in services) _pausedRow(context, service),
        ],
      ),
    );
  }
}

Widget _pausedRow(
  BuildContext context,
  PausedService service, {
  void Function(void Function() go)? leave,
}) {
  final route = service.route;
  return NrListRow(
    key: ValueKey('paused-${service.id}'),
    icon: service.icon,
    title: service.title,
    subtitle: service.line,
    onTap: route == null
        ? null
        : () {
            final router = GoRouter.of(context);
            void open() => router.push(route);
            leave == null ? open() : leave(open);
          },
  );
}

/// Only when every list really loaded and is empty.
class _CaughtUp extends ConsumerWidget {
  const _CaughtUp();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final lists = [
      ref.watch(reviewProvider),
      ref.watch(pendingQuestionsProvider),
      ref.watch(attentionProvider),
      ref.watch(waitingDecisionsProvider),
    ];
    if (_Waiting(ref).any || lists.any((l) => l.hasError || !l.hasValue)) {
      return const SizedBox.shrink();
    }
    return const Padding(
      padding: EdgeInsets.only(bottom: nrBlockGap),
      child: NrGroup(
        key: ValueKey('home-caught-up'),
        children: [
          NrListRow(
            leading: NrIconTile('circle-check', bare: true),
            title: 'Nothing needs you',
            subtitle: 'No job or question is waiting',
          ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// What runs now

String _nowTitle(String kind) => switch (kind) {
  'apply-linkedin' => 'Applying on LinkedIn',
  'apply-naukri' => 'Applying on Naukri',
  'apply-indeed' => 'Applying on Indeed',
  _ => runTitle(kind),
};

/// One card: the task that runs, or how to start one, or that automatic mode
/// is off.
class _NowCard extends ConsumerStatefulWidget {
  const _NowCard({
    required this.data,
    required this.runs,
    required this.waiting,
  });
  final Map<String, dynamic> data;
  final AsyncValue<List<Map<String, dynamic>>> runs;

  /// Something above needs the owner and has the large size and the only
  /// filled button.
  final bool waiting;

  @override
  ConsumerState<_NowCard> createState() => _NowCardState();
}

class _NowCardState extends ConsumerState<_NowCard> {
  bool _busy = false;

  Future<void> _stop(Map<String, dynamic> run) async {
    if (_busy) return;
    try {
      final stopped = await cancelTask(
        context,
        ref,
        run,
        onConfirmed: () => setState(() => _busy = true),
      );
      if (!stopped || !mounted) return;
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      ref.invalidate(jobsProvider);
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$error')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final runs = widget.runs.value;
    final off = AutomationStatus(widget.data).paused;
    if (runs == null) {
      return NrCard(
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
        child: widget.runs.hasError
            ? NrPartError(
                'Could not check what is running.',
                onRetry: () => ref.invalidate(runsProvider),
              )
            : ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48),
                child: Align(
                  alignment: Alignment.centerLeft,
                  heightFactor: 1,
                  child: Text(
                    'Checking what is running',
                    style: nrType(context, NrType.small),
                  ),
                ),
              ),
      );
    }
    Map<String, dynamic>? of(String phase) =>
        runs.where((r) => runPhase(r) == phase).firstOrNull;
    final running = of('running');
    final run = running ?? of('queued');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: nrBlockGap,
      children: [
        if (run != null) _task(run, queued: running == null),
        if (off)
          _OffCard(filled: !widget.waiting, queue: run == null)
        else if (run == null)
          _idle(),
      ],
    );
  }

  Widget _idle() {
    final start = NrButton(
      key: const ValueKey('home-run-cycle'),
      label: 'Start applying',
      icon: 'play',
      kind: widget.waiting ? NrButtonKind.tonal : NrButtonKind.primary,
      onPressed: () => fullAutopilot.open(context),
    );
    return _NowShell(
      children: [
        if (widget.waiting) ...[
          const _NowWords(
            icon: 'briefcase',
            tint: NrTint.jobs,
            title: 'Nothing is running',
            line: 'Start finds jobs, applies and emails recruiters.',
          ),
          const SizedBox(height: s16),
          start,
        ] else ...[
          Text('Nothing is running', style: nrType(context, NrType.display)),
          const SizedBox(height: s8),
          Text(
            'Start finds jobs, applies and emails recruiters.',
            style: nrType(
              context,
              NrType.text,
              color: NrColors.of(context).text2,
            ),
          ),
          const SizedBox(height: s16),
          start,
          const SizedBox(height: s8),
          NrButton(
            key: const ValueKey('home-hero-search'),
            label: 'Only find jobs',
            kind: NrButtonKind.plain,
            onPressed: () => context.go('/search'),
          ),
        ],
      ],
    );
  }

  Widget _task(Map<String, dynamic> run, {required bool queued}) {
    final kind = '${run['kind'] ?? ''}';
    final runId = '${run['run_id'] ?? ''}';
    final name = _nowTitle(kind);
    final since = nrTime(run['started']);
    final progress = queued ? null : runProgress(run);
    final total = runOutcomes(run).length;
    final done = progress == null
        ? null
        : '${(progress * total).round()} of $total finished';
    // Practice never reads like real work.
    final practice = run['dry_run'] == true
        ? 'Practice, nothing is sent. '
        : '';
    final large = nrLargeText(context);
    final compact = widget.waiting;
    final started = queued
        ? 'Waiting to start'
        : since.isEmpty
        ? 'Working on it'
        : 'Started $since';
    final stop = NrButton(
      key: const ValueKey('home-stop'),
      label: 'Stop',
      kind: NrButtonKind.outlined,
      expand: large,
      busy: _busy,
      onPressed: runId.isEmpty ? null : () => _stop(run),
    );
    final words = compact
        ? _NowWords(
            icon: 'briefcase',
            tint: NrTint.jobs,
            title: name,
            line: '$practice${done ?? started}',
          )
        : Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(done ?? name, style: nrType(context, NrType.display)),
              const SizedBox(height: s8),
              Text(
                '$practice${done == null
                    ? started
                    : since.isEmpty
                    ? name
                    : '$name, since $since'}',
                style: nrType(
                  context,
                  NrType.small,
                  color: NrColors.of(context).text2,
                ),
              ),
            ],
          );
    return NrCard(
      padding: EdgeInsets.zero,
      onTap: runId.isEmpty
          ? null
          : () => context.push('/runs/${Uri.encodeComponent(runId)}'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: compact
                ? const EdgeInsets.fromLTRB(s16, s8, s16, s16)
                : const EdgeInsets.all(s16),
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
                SizedBox(height: compact && !large ? s8 : s16),
                Row(
                  spacing: s16,
                  children: [
                    if (progress != null)
                      Expanded(
                        child: Semantics(
                          label: done,
                          child: NrProgressBar(value: progress),
                        ),
                      ),
                    Text(
                      'See progress',
                      style: nrType(
                        context,
                        NrType.small,
                        strong: true,
                        color: NrColors.of(context).link,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          QueueBanner(
            inCard: true,
            shownRunning: queued ? 0 : 1,
            shownWaiting: queued ? 1 : 0,
          ),
        ],
      ),
    );
  }
}

/// Card of the "now" part while no task is in it, with the queue under it.
class _NowShell extends StatelessWidget {
  const _NowShell({required this.children, this.queue = true});
  final List<Widget> children;
  final bool queue;

  @override
  Widget build(BuildContext context) => NrCard(
    padding: EdgeInsets.zero,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: EdgeInsets.fromLTRB(
            s16,
            s16,
            s16,
            // Words to tap at the end bring their own room.
            children.last is NrButton &&
                    (children.last as NrButton).kind == NrButtonKind.plain
                ? s8
                : s16,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children,
          ),
        ),
        if (queue) const QueueBanner(inCard: true),
      ],
    ),
  );
}

/// Tile, name and one line.
class _NowWords extends StatelessWidget {
  const _NowWords({
    required this.icon,
    required this.title,
    required this.line,
    this.tint = NrTint.neutral,
  });
  final String icon;
  final NrTint tint;
  final String title;
  final String line;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: const BoxConstraints(minHeight: s48),
    child: Row(
      children: [
        if (!nrVeryLargeText(context)) ...[
          NrIconTile(icon, tint: tint),
          const SizedBox(width: s16),
        ],
        Expanded(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: nrType(context, NrType.text, strong: true)),
              Text(
                line,
                style: nrType(
                  context,
                  NrType.small,
                  color: NrColors.of(context).text2,
                ),
              ),
            ],
          ),
        ),
      ],
    ),
  );
}

/// Turns automatic mode on or off. Asks first when that would stop work.
Future<void> _setAutomatic(
  BuildContext context,
  WidgetRef ref,
  bool allow,
) async {
  final messenger = ScaffoldMessenger.of(context);
  try {
    if (!allow && !await confirmAutomaticModeOff(context, ref)) return;
    if (!context.mounted) return;
    await setAutomatedRuns(ref, allow);
    if (!context.mounted) return;
    ref.invalidate(statusProvider);
    ref.invalidate(runsProvider);
  } catch (error) {
    messenger.showSnackBar(SnackBar(content: Text('$error')));
  }
}

class _OffCard extends ConsumerStatefulWidget {
  const _OffCard({required this.filled, required this.queue});
  final bool filled;

  /// The card of a task above already tells about the others.
  final bool queue;
  @override
  ConsumerState<_OffCard> createState() => _OffCardState();
}

class _OffCardState extends ConsumerState<_OffCard> {
  bool _busy = false;

  @override
  Widget build(BuildContext context) => _NowShell(
    queue: widget.queue,
    children: [
      const _NowWords(
        icon: 'circle-pause',
        title: 'Automatic mode is off',
        line: 'Nothing is applied or emailed, even if you tap Apply.',
      ),
      const SizedBox(height: s16),
      NrButton(
        key: const ValueKey('home-autopilot-toggle'),
        label: 'Turn on automatic mode',
        kind: widget.filled ? NrButtonKind.primary : NrButtonKind.tonal,
        busy: _busy,
        onPressed: () async {
          setState(() => _busy = true);
          await _setAutomatic(context, ref, true);
          if (mounted) setState(() => _busy = false);
        },
      ),
    ],
  );
}

// ---------------------------------------------------------------------------
// Today and the last seven days

/// A tile of 64: picture, words, and an arrow when it opens something.
class _Tile extends StatelessWidget {
  const _Tile({
    super.key,
    required this.child,
    required this.onTap,
    this.picture,
  });

  /// 40 wide.
  final Widget? picture;
  final Widget child;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    container: true,
    button: onTap != null,
    child: NrCard(
      padding: const EdgeInsets.symmetric(horizontal: s8, vertical: s4),
      onTap: onTap,
      child: ConstrainedBox(
        // With the edge of the card it is 64 high.
        constraints: const BoxConstraints(minHeight: 54),
        child: Row(
          children: [
            if (picture != null) ...[picture!, const SizedBox(width: s8)],
            Expanded(child: child),
            if (onTap != null)
              LucideIcon(
                'chevron-right',
                size: s16,
                color: NrColors.of(context).text2,
              ),
          ],
        ),
      ),
    ),
  );
}

/// Two tiles need this much room side by side.
bool _stackTiles(BuildContext context) =>
    nrLargeText(context) || MediaQuery.sizeOf(context).width < 360;

class _TodayTiles extends StatelessWidget {
  const _TodayTiles(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final today = data['today'] as Map? ?? const {};
    final caps = today['caps'] as Map? ?? const {};
    Widget tile(
      String key,
      String label,
      Object? value,
      String icon,
      NrTint tint,
      int tab,
    ) {
      final count = value is num ? value.toInt() : null;
      final cap = caps[key];
      final limit = cap is num && cap >= 0 ? cap : null;
      final noLimit = hasNoLimit(data, key);
      final small = nrType(
        context,
        NrType.small,
        color: NrColors.of(context).text2,
      );
      return _Tile(
        key: ValueKey('cap:$key'),
        picture: nrLargeText(context)
            ? null
            // Without a limit there is nothing to fill.
            : limit == null || limit == 0
            ? NrIconTile(icon, tint: tint)
            : NrRing(
                value: count == null ? null : count / limit,
                icon: icon,
                tint: tint,
              ),
        onTap: () => showTodayActivitySheet(context, tab),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: s4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  // Not reported is not zero.
                  count == null ? '–' : '$count',
                  semanticsLabel: count == null ? 'Not reported' : null,
                  style: nrType(context, NrType.text, strong: true),
                ),
                if (limit != null)
                  Text('of $limit', style: small)
                else if (noLimit)
                  Text('no limit', style: small),
              ],
            ),
            Text(label, style: small),
          ],
        ),
      );
    }

    return NrPair(
      tile(
        'applications',
        'Applied today',
        today['applications'],
        'briefcase',
        NrTint.jobs,
        0,
      ),
      tile(
        'emails',
        'Emails today',
        today['emails_sent'],
        'mail',
        NrTint.people,
        1,
      ),
      stack: _stackTiles(context),
    );
  }
}

/// Work per day over the last week, added up from the run history the app has
/// already loaded. Applications lead; emails are drawn when there were none.
@visibleForTesting
({bool emails, List<NrBar> bars, int total, bool ready}) homeWeek(
  List<Map<String, dynamic>>? runs,
  Map today, {
  DateTime? now,
}) {
  if (runs == null) {
    return (emails: false, bars: const [], total: 0, ready: false);
  }
  final ref = DateUtils.dateOnly(now ?? DateTime.now());
  var days = [
    for (var i = 6; i >= 0; i--) DateTime(ref.year, ref.month, ref.day - i),
  ];
  final applied = List<int>.filled(7, 0);
  final emailed = List<int>.filled(7, 0);
  DateTime? oldest;
  for (final run in runs) {
    final started = nrParseDate(run['started']);
    if (started == null) continue;
    if (oldest == null || started.isBefore(oldest)) oldest = started;
    final index = days.indexOf(DateUtils.dateOnly(started));
    final summary = run['outcome_summary'];
    if (index < 0 || summary is! Map || run['dry_run'] == true) continue;
    final a = summary['applications_submitted'];
    final e = summary['emails_sent'];
    if (a is num) applied[index] += a.toInt();
    if (e is num) emailed[index] += e.toInt();
  }
  // The server's own count for today is the one shown in the figure above.
  if (today['applications'] case final num n) applied[6] = n.toInt();
  if (today['emails_sent'] case final num n) emailed[6] = n.toInt();
  // A full page of history may stop inside the week. Days it does not cover
  // are unknown, not zero, so they are left out.
  var from = 0;
  if (runs.length >= 30 && oldest != null) {
    final edge = DateUtils.dateOnly(oldest);
    from = days.indexWhere((d) => d.isAfter(edge));
    if (from < 0) from = 6;
  }
  days = days.sublist(from);
  int sum(List<int> v) => v.sublist(from).fold(0, (a, b) => a + b);
  final emails = sum(applied) == 0 && sum(emailed) > 0;
  final values = (emails ? emailed : applied).sublist(from);
  const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  return (
    emails: emails,
    bars: [
      for (var i = 0; i < days.length; i++)
        NrBar(
          i == days.length - 1 ? 'Today' : names[days[i].weekday - 1],
          values[i],
          highlight: i == days.length - 1,
        ),
    ],
    total: values.fold(0, (a, b) => a + b),
    ready: true,
  );
}

/// Ends with its own gap, because it can be empty.
class _FindAndWeek extends StatelessWidget {
  const _FindAndWeek({
    required this.data,
    required this.runs,
    required this.offersFind,
  });
  final Map<String, dynamic> data;
  final List<Map<String, dynamic>>? runs;
  final bool offersFind;

  @override
  Widget build(BuildContext context) {
    final week = homeWeek(runs, data['today'] as Map? ?? const {});
    // History did not load or covers only today: the figures above say it all.
    final known = week.ready && week.bars.length >= 2;
    final days = 'Last ${week.bars.length} days';
    final what = week.total == 0
        ? 'Nothing sent yet'
        : week.emails
        ? _count(week.total, 'email')
        : '${week.total} applied';
    final key = week.total == 0
        ? const ValueKey('home-week-empty')
        : const ValueKey('home-week');
    void open() => showNrSheet<void>(
      context,
      builder: (_) => NrSheet(
        title: days,
        subtitle: what,
        child: NrBarChart(
          bars: week.bars,
          semanticLabel: week.emails ? 'Emails per day' : 'Applied per day',
          height: 160,
          showAll: true,
        ),
      ),
    );
    final onTap = week.total == 0 ? null : open;
    final bars = week.total == 0 ? null : _MiniBars(week.bars);
    final small = nrType(
      context,
      NrType.small,
      color: NrColors.of(context).text2,
    );

    final Widget child;
    if (!offersFind) {
      if (!known) return const SizedBox(height: s8);
      child = NrGroup(
        children: [
          NrListRow(
            key: key,
            leading: bars,
            title: days,
            subtitle: what,
            onTap: onTap,
          ),
        ],
      );
    } else {
      final find = _Tile(
        key: const ValueKey('home-hero-search'),
        picture: const NrIconTile('search', tint: NrTint.jobs),
        onTap: () => context.go('/search'),
        child: Text(
          'Find jobs',
          style: nrType(
            context,
            NrType.text,
            strong: true,
            color: NrColors.of(context).link,
          ),
        ),
      );
      child = !known
          ? find
          : NrPair(
              find,
              _Tile(
                key: key,
                picture: bars,
                onTap: onTap,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      what,
                      style: nrType(context, NrType.text, strong: true),
                    ),
                    Text(days, style: small),
                  ],
                ),
              ),
              stack: _stackTiles(context),
            );
    }
    return Padding(
      padding: const EdgeInsets.only(bottom: nrBlockGap),
      child: child,
    );
  }
}

/// The days as bars of 4 in the space of an icon tile. The words beside it say
/// the number; the full chart opens on tap.
class _MiniBars extends StatelessWidget {
  const _MiniBars(this.bars);
  final List<NrBar> bars;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final top = bars.fold(1, (m, b) => b.value > m ? b.value : m);
    return ExcludeSemantics(
      child: SizedBox.square(
        dimension: 40,
        child: Row(
          spacing: 2,
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            for (final bar in bars)
              Container(
                width: s4,
                height: s4 + 36 * bar.value / top,
                decoration: BoxDecoration(
                  color: bar.highlight ? c.button : c.barOther,
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Automatic mode

enum _SendMode { practice, live, blocked, unknown }

_SendMode _sendMode(Map<String, dynamic> data, [Object? override]) {
  final dry = override ?? data['dry_run_default'];
  if (dry == true) return _SendMode.practice;
  if (dry != false || data['real_actions_allowed'] == null) {
    return _SendMode.unknown;
  }
  return data['real_actions_allowed'] == true
      ? _SendMode.live
      : _SendMode.blocked;
}

/// The earliest enabled alarm or interval, by the same rules as
/// [AutomationStatus.next]. [at] is null when it is due right away.
({String name, DateTime? at, bool serverTime, Object? dryRun})? _nextRun(
  Map<String, dynamic> data,
) {
  final scheduler = data['scheduler'] as Map? ?? const {};
  final found =
      <({String name, DateTime? at, bool serverTime, Object? dryRun})>[];
  void add(Map item, String name) {
    final parsed = DateTime.tryParse(
      '${item['next_at'] ?? item['next'] ?? ''}',
    );
    found.add((
      name: name,
      at: parsed?.toLocal(),
      serverTime: parsed != null && !parsed.isUtc,
      dryRun: item['dry_run'],
    ));
  }

  for (final (key, name) in [
    ('autopilot', 'Full run'),
    ('posts', 'Hiring posts'),
  ]) {
    final item = scheduler[key] as Map?;
    final hours = item?['every_hours'];
    if (item == null || hours is! num || hours <= 0) continue;
    final every = hours == hours.toInt() ? hours.toInt() : hours;
    add(item, '$name, every ${every == 1 ? 'hour' : '$every hours'}');
  }
  for (final alarm
      in (scheduler['alarms'] as List? ?? const []).whereType<Map>()) {
    if (alarm['enabled'] != true) continue;
    final label = '${alarm['label'] ?? ''}'.trim();
    add(alarm, label.isEmpty ? 'Scheduled run' : label);
  }
  if (found.isEmpty) return null;
  final now = DateTime(1970);
  found.sort((a, b) => (a.at ?? now).compareTo(b.at ?? now));
  return found.first;
}

String _midSentence(String when) =>
    when.startsWith('Today') || when.startsWith('Tomorrow')
    ? when.replaceFirst('T', 't')
    : when;

/// What happens without the owner: the next start, whether sending is real,
/// and job sites that are paused.
class _AutomaticCard extends ConsumerStatefulWidget {
  const _AutomaticCard(this.data);
  final Map<String, dynamic> data;
  @override
  ConsumerState<_AutomaticCard> createState() => _AutomaticCardState();
}

class _AutomaticCardState extends ConsumerState<_AutomaticCard> {
  bool _busy = false;

  Future<void> _toggle(bool allow) async {
    if (_busy) return;
    setState(() => _busy = true);
    await _setAutomatic(context, ref, allow);
    if (mounted) setState(() => _busy = false);
  }

  /// The second line of the first row.
  String _next(AutomationStatus automation, _SendMode mode) {
    final data = widget.data;
    if (automation.offline) {
      return 'The timer has stopped. Check your server.';
    }
    if (data['scheduler'] == null) {
      return 'Your server did not report the times.';
    }
    final next = _nextRun(data);
    if (next == null) return 'On, but no time is set';
    final own = _sendMode(data, next.dryRun);
    return [
      next.at == null
          ? 'On. Next: now'
          : 'On. Next: ${_midSentence(nrWhen(next.at))}'
                '${next.serverTime ? ' (server time)' : ''}',
      // Said once below when it is the same as the usual mode.
      if (own != mode)
        switch (own) {
          _SendMode.practice => 'This one is practice',
          _SendMode.live => 'This one sends for real',
          _SendMode.blocked =>
            'This one sends nothing, because real sending is not allowed yet',
          _SendMode.unknown => 'We could not check if this one sends for real',
        },
    ].join('. ');
  }

  @override
  Widget build(BuildContext context) {
    final data = widget.data;
    final automation = AutomationStatus(data);
    final off = automation.paused;
    final mode = _sendMode(data);
    void openTimes() => context.go('/runs?view=schedule');
    final cooldowns =
        (data['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};
    return NrGroup(
      children: [
        if (off)
          NrListRow(
            icon: 'calendar-clock',
            tint: NrTint.times,
            title: 'Start times',
            subtitle: 'Paused until you turn it on',
            onTap: openTimes,
          )
        else
          NrListRow(
            icon: 'calendar-clock',
            tint: NrTint.times,
            title: 'Automatic mode',
            subtitle: _next(automation, mode),
            subtitleColor: automation.offline
                ? NrColors.of(context).failed
                : null,
            onTap: openTimes,
            trailing: NrSwitch(
              key: const ValueKey('home-autopilot-toggle'),
              semanticLabel: 'Automatic mode',
              value: true,
              onChanged: _busy ? null : _toggle,
            ),
          ),
        NrListRow(
          key: const ValueKey('home-send-mode'),
          icon: mode == _SendMode.live ? 'send' : 'shield-check',
          title: switch (mode) {
            _SendMode.practice => 'Practice',
            _SendMode.live => 'Sending for real',
            _SendMode.blocked => 'Real sending is not allowed yet',
            _SendMode.unknown => 'We could not check if sending is real',
          },
          subtitle: off
              ? 'On hold while it is off'
              : switch (mode) {
                  _SendMode.practice => 'Nothing is sent. Tap to change',
                  _SendMode.live => 'Applications and emails really go out',
                  _SendMode.blocked => 'Tap to change this',
                  _SendMode.unknown => null,
                },
          onTap: () => context.push('/settings/profile?section=sending'),
        ),
        for (final entry in cooldowns.entries)
          NrListRow(
            icon: 'circle-pause',
            title: '${friendlyPlatformName(entry.key)} is paused',
            subtitle: friendlyCooldownMessage(entry.key, entry.value),
          ),
      ],
    );
  }
}

/// Notices the hub attached to recent runs (e.g. the daily cap was reached).
class _RunNotices extends ConsumerWidget {
  const _RunNotices();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final runs = ref.watch(runsProvider).value ?? const [];
    final notices = [
      for (final run in runs.take(5))
        if (runNotice(run).isNotEmpty) run,
    ];
    if (notices.isEmpty) return const SizedBox.shrink();
    return NrSection(
      title: 'From your last tasks',
      child: NrGroup(
        children: [
          for (final run in notices)
            NrListRow(
              icon: 'info',
              title: runTitle('${run['kind'] ?? ''}'),
              subtitle: runNotice(run),
              onTap: () => context.push(
                '/runs/${Uri.encodeComponent('${run['run_id']}')}',
              ),
            ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// First time

/// What the server says about the two steps after connecting. Null is not
/// known: never a tick, and never a step he has to do again.
class _SetupState {
  _SetupState(Map<String, dynamic> data)
    : hasResume = data['resume'] is Map
          ? (data['resume'] as Map)['exists'] == true
          : null,
      fileName = data['resume'] is Map
          ? '${(data['resume'] as Map)['original_filename'] ?? (data['resume'] as Map)['attachment_name'] ?? ''}'
                .trim()
          : '',
      linked = data['login_sessions_saved'] is Map
          ? linkedPlatforms(data)
          : null,
      sendsForReal = _sendMode(data) == _SendMode.live;

  final bool? hasResume;
  final String fileName;
  final List<String>? linked;
  final bool sendsForReal;

  bool? get hasSite => linked?.isNotEmpty;
  bool get incomplete => hasResume == false || hasSite == false;
}

enum _StepLook { open, later, done, unknown }

class _FirstSteps extends StatelessWidget {
  const _FirstSteps(this.setup, {this.onRefresh});

  /// Null until the app is connected.
  final _SetupState? setup;
  final VoidCallback? onRefresh;

  @override
  Widget build(BuildContext context) {
    final s = setup;
    final done = [s != null, s?.hasResume == true, s?.hasSite == true];
    final left = done.where((d) => !d).length;
    final text = nrType(
      context,
      NrType.text,
      color: NrColors.of(context).text2,
    );
    _StepLook look(bool? value, bool first) => switch (value) {
      true => _StepLook.done,
      null => _StepLook.unknown,
      false => first ? _StepLook.open : _StepLook.later,
    };
    final looks = [
      s == null ? _StepLook.open : _StepLook.done,
      look(s == null ? false : s.hasResume, s != null),
      look(s == null ? false : s.hasSite, s != null && s.hasResume != false),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: s8),
        Semantics(
          header: true,
          child: Text(
            left == 3 ? '3 steps to start' : '${_count(left, 'step')} left',
            style: nrType(context, NrType.display),
          ),
        ),
        const SizedBox(height: s8),
        Text(
          'Finds jobs, applies and emails for you.'
          '${s == null || !s.sendsForReal ? ' Nothing is sent until you allow it.' : ''}',
          style: text,
        ),
        const SizedBox(height: s16),
        NrGroup(
          key: s == null
              ? const ValueKey('not-connected-card')
              : const ValueKey('home-setup'),
          dividerIndent: 72,
          band: looks.indexOf(_StepLook.open),
          children: [
            _StepRow(
              number: 1,
              look: looks[0],
              title: s == null ? 'Connect the app' : 'App connected',
              text: 'You need a web address and an access code from whoever set up your server.',
              later: '',
              button: 'Connect',
              buttonKey: const ValueKey('not-connected-connect'),
              onTap: () =>
                  GoRouter.maybeOf(context)
                      ?.push('/settings?focus=server&from=start'),
            ),
            _ResumeStep(s, looks[1], onRefresh),
            _SiteStep(s, looks[2], onRefresh),
          ],
        ),
        if (s == null) ...[
          const NrSection(title: 'Then NextRole works for you', child: _What()),
        ],
      ],
    );
  }
}

class _ResumeStep extends StatelessWidget {
  const _ResumeStep(
    this.setup,
    this.look,
    this.onRefresh, {
    this.filled = true,
    this.alone = false,
  }) : super(key: const ValueKey('home-setup:resume'));
  final _SetupState? setup;
  final _StepLook look;
  final VoidCallback? onRefresh;
  final bool filled;

  /// Not one of three: it broke later, and has a picture and no number.
  final bool alone;

  @override
  Widget build(BuildContext context) => _StepRow(
    number: 2,
    icon: alone ? 'file-text' : null,
    look: look,
    title: look == _StepLook.done
        ? setup!.fileName.isEmpty
              ? 'Resume added'
              : setup!.fileName
        : 'Add your resume',
    text: 'Choose a PDF, then check the details we read from it.',
    later: 'A PDF. Jobs are matched to it.',
    button: 'Choose PDF',
    filled: filled,
    // The page then ends with the way back to the next step.
    onTap: () =>
        context.go(alone ? '/settings/resume' : '/settings/resume?from=start'),
    onRefresh: onRefresh,
  );
}

class _SiteStep extends StatelessWidget {
  const _SiteStep(
    this.setup,
    this.look,
    this.onRefresh, {
    this.filled = true,
    this.alone = false,
  }) : super(key: const ValueKey('home-setup:sites'));
  final _SetupState? setup;
  final _StepLook look;
  final VoidCallback? onRefresh;
  final bool filled;

  /// Not one of three: it broke later, and has a picture and no number.
  final bool alone;

  String get _signIn =>
      alone ? '/tools/login_platform' : '/tools/login_platform?from=start';

  @override
  Widget build(BuildContext context) => _StepRow(
    number: 3,
    icon: alone ? 'log-in' : null,
    look: look,
    title: look == _StepLook.done
        ? 'Signed in to ${setup!.linked!.join(', ')}'
        : 'Sign in to one job site',
    text: 'You sign in on the real site. This app does not save your password. With Naukri and Indeed you finish applying on your phone.',
    later: 'LinkedIn, Naukri or Indeed.',
    button: 'Sign in to LinkedIn',
    filled: filled,
    onTap: () => context.push(_signIn, extra: const {'platform': 'linkedin'}),
    second: 'Choose another site',
    onSecond: () => context.push(_signIn),
    onRefresh: onRefresh,
  );
}

/// One step: the open one on a band with its button, the others one or two
/// quiet lines.
class _StepRow extends StatelessWidget {
  const _StepRow({
    required this.number,
    this.icon,
    required this.look,
    required this.title,
    required this.text,
    required this.later,
    required this.button,
    required this.onTap,
    this.filled = true,
    this.buttonKey,
    this.second,
    this.onSecond,
    this.onRefresh,
  });
  final int number;
  final String? icon;
  final _StepLook look;
  final String title;
  final String text;
  final String later;
  final String button;
  final bool filled;
  final Key? buttonKey;
  final VoidCallback onTap;
  final String? second;
  final VoidCallback? onSecond;
  final VoidCallback? onRefresh;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final small = nrType(context, NrType.small, color: c.text2);
    final open = look == _StepLook.open;
    final mark = icon != null
        ? NrIconTile(icon!, background: c.button, foreground: c.onButton)
        : Semantics(
            label: switch (look) {
              _StepLook.done => 'Done',
              _StepLook.unknown => 'Step $number, could not check',
              _ => 'Step $number, not done',
            },
            excludeSemantics: true,
            child: Container(
              width: 40,
              height: 40,
              alignment: Alignment.center,
              decoration: look == _StepLook.done
                  ? null
                  : BoxDecoration(
                      shape: BoxShape.circle,
                      color: open ? c.button : null,
                      border: open ? null : Border.all(color: c.controlEdge),
                    ),
              child: look == _StepLook.done
                  ? LucideIcon('circle-check', size: s24, color: c.confirmed)
                  : Text(
                      '$number',
                      textScaler: TextScaler.noScaling,
                      style: nrType(
                        context,
                        NrType.text,
                        strong: true,
                        color: open ? c.onButton : c.text2,
                      ),
                    ),
            ),
          );
    if (open) {
      return Material(
        color: c.selected,
        child: Padding(
          padding: EdgeInsets.fromLTRB(
            s16,
            s16,
            s16,
            second == null ? s16 : s8,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  mark,
                  const SizedBox(width: s16),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: s8),
                          child: Text(
                            title,
                            style: nrType(context, NrType.title),
                          ),
                        ),
                        Text(text, style: nrType(context, NrType.text)),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: s16),
              NrButton(
                key: buttonKey,
                label: button,
                kind: filled ? NrButtonKind.primary : NrButtonKind.tonal,
                onPressed: onTap,
              ),
              if (second != null) ...[
                const SizedBox(height: s8),
                NrButton(
                  label: second!,
                  kind: NrButtonKind.plain,
                  onPressed: onSecond,
                ),
              ],
            ],
          ),
        ),
      );
    }
    final done = look == _StepLook.done;
    return ConstrainedBox(
      constraints: const BoxConstraints(minHeight: s64),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
        child: Row(
          children: [
            mark,
            const SizedBox(width: s16),
            Expanded(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: nrType(
                      context,
                      NrType.text,
                      strong: true,
                      color: done ? c.text : c.text2,
                    ),
                  ),
                  if (look == _StepLook.unknown)
                    Text('Could not check. Try again.', style: small)
                  else if (!done && later.isNotEmpty)
                    Text(later, style: small),
                ],
              ),
            ),
            if (look == _StepLook.unknown && onRefresh != null)
              NrIconButton(
                icon: 'refresh-cw',
                tooltip: 'Check again',
                onPressed: onRefresh,
              ),
          ],
        ),
      ),
    );
  }
}

/// The step that broke after the app was in use, alone.
class _BrokenStep extends StatelessWidget {
  const _BrokenStep(this.setup, {required this.filled});
  final _SetupState setup;
  final bool filled;

  @override
  Widget build(BuildContext context) => NrGroup(
    key: const ValueKey('home-setup'),
    children: [
      if (setup.hasResume == false)
        _ResumeStep(setup, _StepLook.open, null, filled: filled, alone: true)
      else
        _SiteStep(setup, _StepLook.open, null, filled: filled, alone: true),
    ],
  );
}

/// What the app does, in three pictures.
class _What extends StatelessWidget {
  const _What();

  @override
  Widget build(BuildContext context) {
    final large = nrLargeText(context);
    final style = nrType(context, NrType.small);
    const parts = [
      ('briefcase', NrTint.jobs, 'Finds jobs and applies'),
      ('mail', NrTint.people, 'Writes to recruiters'),
      ('message-circle', NrTint.profile, 'Asks when only you know'),
    ];
    return NrCard(
      padding: EdgeInsets.symmetric(
        horizontal: large ? s16 : s8,
        vertical: s16,
      ),
      child: large
          ? Column(
              spacing: s16,
              children: [
                for (final (icon, tint, text) in parts)
                  Row(
                    spacing: s16,
                    children: [
                      NrIconTile(icon, tint: tint),
                      Expanded(child: Text(text, style: style)),
                    ],
                  ),
              ],
            )
          : Row(
              spacing: s8,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final (icon, tint, text) in parts)
                  Expanded(
                    child: Column(
                      spacing: s8,
                      children: [
                        NrIconTile(icon, tint: tint),
                        Text(text, textAlign: TextAlign.center, style: style),
                      ],
                    ),
                  ),
              ],
            ),
    );
  }
}

// ---------------------------------------------------------------------------
// Bell

/// Everything that needs the user right now, opened from the bell.
class _HomeAlertsSheet extends ConsumerWidget {
  const _HomeAlertsSheet({this.connected = true});
  final bool connected;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!connected) {
      return const NrSheet(
        title: 'Needs your attention',
        child: NrEmpty(
          kind: NrIllustrationKind.disconnected,
          title: 'Connect the app first',
          message:
              'Then requests, questions and jobs that need you show up here.',
        ),
      );
    }
    final status = ref.watch(statusProvider).value;
    final cooldowns =
        (status?['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};
    final attention = ref.watch(attentionProvider);
    final qCount = _openQuestions(ref);
    final review = ref.watch(reviewProvider);
    final pending = ref.watch(pendingQuestionsProvider);
    final waiting = ref.watch(waitingDecisionsProvider);
    final lists = [attention, review, pending, waiting];
    final unchecked = lists.any((l) => l.hasError);
    final checking = !unchecked && lists.any((l) => !l.hasValue);
    final reviewCount = reviewNeedsCount(review.value) ?? 0;
    final router = GoRouter.of(context);
    final navigator = Navigator.of(context);
    void open(void Function() go) {
      navigator.pop();
      go();
    }

    final needs = <Widget>[
      for (final r in attention.value ?? const <Map<String, dynamic>>[])
        NrListRow(
          key: ValueKey('alert-attention-${r['id']}'),
          icon: 'bell-ring',
          tint: NrTint.needsYou,
          title: '${r['site'] ?? ''}'.trim().isEmpty
              ? 'NextRole needs you'
              : '${r['site']} needs you',
          subtitle: '${r['job'] ?? ''}'.trim().isEmpty
              ? 'Tap to open and continue'
              : '${r['job']}',
          onTap: () => open(
            () => router.push(
              '/attention/${r['id']}/view',
              extra: <String, dynamic>{
                'site': '${r['site'] ?? ''}',
                'job': '${r['job'] ?? ''}',
                'open_url': '${r['open_url'] ?? ''}',
                'kind': '${r['kind'] ?? ''}',
              },
            ),
          ),
        ),
      if (qCount > 0)
        NrListRow(
          key: const ValueKey('alert-questions'),
          icon: 'message-circle',
          tint: NrTint.needsYou,
          title: 'Answer ${_count(qCount, 'question')}',
          subtitle: 'Answer once and it is reused on future forms',
          onTap: () => open(() => router.push('/questions')),
        ),
      if (reviewCount > 0)
        NrListRow(
          key: const ValueKey('alert-review'),
          icon: 'list-checks',
          tint: NrTint.needsYou,
          title: 'Review ${_count(reviewCount, 'application')}',
          subtitle: _reviewLine(review.value),
          onTap: () => open(() => router.go('/jobs?stage=review')),
        ),
      ...decisionRows(context, waiting.value, before: navigator.pop),
    ];
    final paused = <Widget>[
      if (status != null)
        for (final service in pausedServices(status))
          _pausedRow(context, service, leave: open),
      for (final entry in cooldowns.entries)
        NrListRow(
          key: ValueKey('alert-cooldown-${entry.key}'),
          icon: 'circle-pause',
          title: 'Paused for ${friendlyPlatformName(entry.key)}',
          subtitle: friendlyCooldownMessage(entry.key, entry.value),
        ),
    ];
    final empty = needs.isEmpty && paused.isEmpty;
    return NrSheet(
      title: 'Needs your attention',
      card: false,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: nrBlockGap,
        children: [
          if (unchecked)
            NrCard(
              key: const ValueKey('alerts-unchecked'),
              padding: const EdgeInsets.symmetric(
                horizontal: s16,
                vertical: s8,
              ),
              child: NrPartError(
                'Some of this could not be loaded, so something may be missing here.',
                onRetry: () {
                  ref.invalidate(attentionProvider);
                  ref.invalidate(reviewProvider);
                  ref.invalidate(pendingQuestionsProvider);
                  ref.invalidate(waitingDecisionsProvider);
                },
              ),
            ),
          if (checking && empty)
            NrCard(
              child: Text(
                'Checking what needs you',
                style: nrType(context, NrType.small),
              ),
            ),
          if (empty && !unchecked && !checking)
            const NrCard(
              child: NrEmpty(
                key: ValueKey('alerts-caught-up'),
                kind: NrIllustrationKind.done,
                title: 'Nothing needs you',
                message: 'No job or question is waiting.',
              ),
            ),
          if (needs.isNotEmpty) NrGroup(children: needs),
          if (paused.isNotEmpty) NrGroup(children: paused),
        ],
      ),
    );
  }
}
