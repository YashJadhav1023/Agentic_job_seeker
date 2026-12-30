import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/automation_status.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/direct_update.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/polling_helper.dart';
import '../widgets/queue_banner.dart';
import '../widgets/review_widgets.dart';
import '../widgets/today_activity_sheet.dart';
import 'feature_menu_screen.dart' show fullAutopilot, setAutomatedRuns;
import 'runs_screen.dart' show runIsRunning, runIsQueued, runTitle, runNotice;

/// Job sites the hub keeps a saved sign-in for, in display order.
const homePlatforms = <(String, String)>[
  ('linkedin', 'LinkedIn'),
  ('naukri', 'Naukri'),
  ('indeed', 'Indeed'),
];

String _joinNames(List<String> names) => switch (names.length) {
  0 => '',
  1 => names.first,
  _ => '${names.sublist(0, names.length - 1).join(', ')} and ${names.last}',
};

List<String> linkedPlatforms(Map<String, dynamic> status) {
  final sessions = status['login_sessions_saved'] as Map? ?? const {};
  return [
    for (final p in homePlatforms)
      if (sessions[p.$1] == true) p.$2,
  ];
}

/// Home tab. Answers, in order: what happened today, what needs the owner,
/// what happens next, then setup. Everything comes from live server state.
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
    ref.invalidate(memoryVaultProvider);
    ref.invalidate(reviewProvider);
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
        body: NrColorHeaderPage(
          header: _FirstRunHeader(),
          children: [DirectUpdatePanel(), _FirstRunBody()],
        ),
      );
    }
    final status = ref.watch(statusProvider);
    final runs = ref.watch(runsProvider).value;
    final statusRuns = status.value?['runs'] as Map?;
    final hasActiveStatusRuns =
        ((statusRuns?['running'] as List?)?.isNotEmpty ?? false) ||
        ((statusRuns?['queued'] as List?)?.isNotEmpty ?? false);
    final hasActiveRuns =
        runs?.any((run) => runIsRunning(run) || runIsQueued(run)) ?? false;
    // The runs list is the live source once it has loaded. The status snapshot is not refreshed while a run is
    // active, so it would keep the fast timer on after the run ends; it is only used before the list loads.
    final active = runs != null ? hasActiveRuns : hasActiveStatusRuns;
    final wasActive = _poller.isActive;
    _poller.setActive(active);
    if (wasActive && !active) {
      // The run just ended: bring the status counts up to date once.
      WidgetsBinding.instance.addPostFrameCallback((_) => _refreshStatus());
    }
    final reviewCount = reviewNeedsCount(ref.watch(reviewProvider).value) ?? 0;
    return Scaffold(
      body: status.when(
        skipLoadingOnRefresh: true,
        skipLoadingOnReload: true,
        loading: () => NrColorHeaderPage(
          onRefresh: _refresh,
          header: _HomeHeader(
            greeting: _greeting(null),
            pending: reviewCount,
            body: const _HeaderSkeleton(),
          ),
          children: const [
            DirectUpdatePanel(),
            NrSkeletonList(
              rows: 4,
              padding: EdgeInsets.symmetric(vertical: 20),
            ),
          ],
        ),
        error: (e, _) => NrColorHeaderPage(
          onRefresh: _refresh,
          header: _HomeHeader(greeting: _greeting(null), pending: reviewCount),
          children: [
            const DirectUpdatePanel(),
            const SizedBox(height: nrBlockGap),
            ErrorPanel(error: e, onRetry: _refresh),
          ],
        ),
        data: (data) {
          final setup = _SetupState(data, ref.watch(memoryVaultProvider));
          return NrColorHeaderPage(
            onRefresh: _refresh,
            header: _HomeHeader(
              greeting: _greeting(data),
              pending: reviewCount,
              body: _TodayBoard(data: data, runs: runs),
            ),
            children: [
              const DirectUpdatePanel(),
              const SizedBox(height: nrBlockGap),
              // Without a resume nothing else on this screen can happen yet.
              if (!setup.hasResume) _SetupSection(setup, top: 0),
              const AttentionBanner(),
              _NeedsYouBlock(quietWhenClear: !setup.hasResume),
              _WhatsNext(data),
              const _RunNotices(),
              if (setup.hasResume) _SetupSection(setup),
            ],
          );
        },
      ),
    );
  }

  String _greeting(Map<String, dynamic>? data) {
    if (data == null) return 'NextRole';
    final name = '${data['candidate'] ?? ''}'.trim();
    return name.isEmpty || name.toLowerCase() == 'your name'
        ? 'Hi there'
        : 'Hi ${name.split(RegExp(r'\s+')).first}';
  }
}

// ---------------------------------------------------------------------------
// Header: what happened today

class _HomeHeader extends StatelessWidget {
  const _HomeHeader({required this.greeting, required this.pending, this.body});
  final String greeting;
  final int pending;
  final Widget? body;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Row(
        children: [
          Expanded(
            child: Semantics(
              header: true,
              child: Text(
                greeting,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: nrText(
                  context,
                  size: 28,
                  weight: FontWeight.w800,
                  color: Colors.white,
                ),
              ),
            ),
          ),
          const SizedBox(width: 12),
          Semantics(
            value: pending > 0 ? '$pending waiting' : null,
            child: NrIconButton(
              key: const ValueKey('home-bell'),
              icon: 'bell',
              tooltip: 'Review pending actions',
              onColor: true,
              badge: pending > 0,
              onPressed: () => showNrSheet<void>(
                context,
                builder: (_) => const _HomeAlertsSheet(),
              ),
            ),
          ),
        ],
      ),
      if (body != null) ...[const SizedBox(height: 16), body!],
    ],
  );
}

class _HeaderSkeleton extends StatelessWidget {
  const _HeaderSkeleton();

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Loading',
    child: const Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(child: NrSkeleton(height: 72, radius: 16, onColor: true)),
            SizedBox(width: 16),
            Expanded(child: NrSkeleton(height: 72, radius: 16, onColor: true)),
          ],
        ),
        SizedBox(height: 20),
        NrSkeleton(height: 112, radius: 16, onColor: true),
        SizedBox(height: 20),
        NrSkeleton(height: 52, radius: 26, onColor: true),
      ],
    ),
  );
}

/// Today's two figures, the last seven days, and the two ways to start work.
class _TodayBoard extends StatelessWidget {
  const _TodayBoard({required this.data, required this.runs});
  final Map<String, dynamic> data;
  final List<Map<String, dynamic>>? runs;

  @override
  Widget build(BuildContext context) {
    final today = data['today'] as Map? ?? const {};
    final caps = today['caps'] as Map? ?? const {};
    final roomy =
        MediaQuery.sizeOf(context).width >= 360 &&
        MediaQuery.textScalerOf(context).scale(1) <= 1.25;
    final start = NrButton(
      key: const ValueKey('home-run-cycle'),
      label: 'Start a run',
      icon: 'play',
      kind: NrButtonKind.onColor,
      onPressed: () => fullAutopilot.open(context),
    );
    final find = NrButton(
      key: const ValueKey('home-hero-search'),
      label: 'Find jobs',
      icon: 'search',
      kind: NrButtonKind.onColorTonal,
      onPressed: () => context.go('/search'),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: _TodayFigure(
                key: const ValueKey('cap:applications'),
                label: 'Applied today',
                value: today['applications'],
                cap: caps['applications'],
                onTap: () => showTodayActivitySheet(context, 0),
              ),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: _TodayFigure(
                key: const ValueKey('cap:emails'),
                label: 'Emails sent',
                value: today['emails_sent'],
                cap: caps['emails'],
                onTap: () => showTodayActivitySheet(context, 1),
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        _WeekChart(runs: runs, today: today),
        const SizedBox(height: 16),
        if (roomy)
          Row(
            children: [
              Expanded(child: start),
              const SizedBox(width: 10),
              Expanded(child: find),
            ],
          )
        else ...[
          start,
          const SizedBox(height: 10),
          find,
        ],
      ],
    );
  }
}

/// One big figure that opens the list behind it.
class _TodayFigure extends StatelessWidget {
  const _TodayFigure({
    super.key,
    required this.label,
    required this.value,
    required this.cap,
    required this.onTap,
  });
  final String label;
  final Object? value;
  final Object? cap;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final v = value, c = cap;
    return Semantics(
      button: true,
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: SizedBox(
            width: double.infinity,
            child: NrStatFigure(
              value: v is num ? v.toInt() : null,
              label: label,
              detail: c is num && c > 0 ? 'of $c' : 'no daily limit',
              size: 48,
              color: Colors.white,
              labelColor: Colors.white,
              opens: true,
            ),
          ),
        ),
      ),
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

class _WeekChart extends StatelessWidget {
  const _WeekChart({required this.runs, required this.today});
  final List<Map<String, dynamic>>? runs;
  final Map today;

  @override
  Widget build(BuildContext context) {
    final week = homeWeek(runs, today);
    // History did not load or covers only today: the figures above say it all.
    if (!week.ready || week.bars.length < 2) return const SizedBox.shrink();
    final days = week.bars.length;
    final line = nrText(
      context,
      size: 14,
      weight: FontWeight.w600,
      color: Colors.white,
    );
    if (week.total == 0) {
      return Text(
        'Nothing sent in the last $days days. Start a run and each day shows up here.',
        key: const ValueKey('home-week-empty'),
        style: line.copyWith(fontWeight: FontWeight.w500),
      );
    }
    final what = week.emails
        ? '${week.total} email${week.total == 1 ? '' : 's'} sent'
        : '${week.total} application${week.total == 1 ? '' : 's'}';
    return Column(
      key: const ValueKey('home-week'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('$what in the last $days days', style: line),
        const SizedBox(height: 4),
        NrBarChart(
          bars: week.bars,
          semanticLabel: week.emails
              ? 'Emails per day'
              : 'Applications per day',
          height: 76,
          onColor: true,
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// What needs you

/// Form questions still without an answer.
int _openQuestions(WidgetRef ref) =>
    (ref.watch(pendingQuestionsProvider).value ?? const [])
        .where((q) => '${q['answer'] ?? ''}'.trim().isEmpty)
        .length;

/// The apricot block: jobs waiting in Needs review (the same number as the
/// Jobs tab and its dot) and unanswered questions. A quiet line when clear.
class _NeedsYouBlock extends ConsumerWidget {
  const _NeedsYouBlock({this.quietWhenClear = false});

  /// Show nothing at all when clear, while setup is the thing to do.
  final bool quietWhenClear;

  static String _breakdown(Map<String, dynamic>? review) {
    final items = review?['items'];
    final counts = <String, int>{};
    if (items is List) {
      for (final item in items.whereType<Map>()) {
        counts.update('${item['need']}', (n) => n + 1, ifAbsent: () => 1);
      }
    } else if (review?['counts'] case final Map raw) {
      for (final e in raw.entries) {
        if (e.value is num) counts['${e.key}'] = (e.value as num).toInt();
      }
    }
    int n(List<String> keys) =>
        keys.fold(0, (sum, key) => sum + (counts[key] ?? 0));
    final parts = [
      for (final (count, words) in [
        (n(['answer']), 'to answer'),
        (n(['sign_in']), 'to sign in'),
        (n(['human_check']), 'with a security check'),
        (n(['naukri_phone', 'indeed_phone']), 'to finish on your phone'),
        (n(['company_site']), 'on a company site'),
        (n(['check_sent']), 'to confirm'),
      ])
        if (count > 0) '$count $words',
    ];
    return parts.isEmpty
        ? 'Open them to finish these applications.'
        : '${parts.join(', ')}.';
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final review = ref.watch(reviewProvider);
    if (review.isLoading && !review.hasValue) {
      return const SizedBox.shrink();
    }
    final questions = _openQuestions(ref);
    void openReview() => context.go('/jobs?stage=review');
    void openQuestions() => context.push('/questions');
    final asks = '$questions question${questions == 1 ? '' : 's'}';
    Widget questionsBlock() => NrNeedsYou(
      key: const ValueKey('home-questions'),
      title: '$asks to answer',
      message: 'Answer once and it is reused on future forms.',
      actionLabel: 'Answer',
      actionKey: const ValueKey('home-answer'),
      onAction: openQuestions,
    );
    if (review.hasError) {
      final notice = InfoNotice(
        message: 'Pending review items could not be loaded.',
        action: TextButton(
          onPressed: () => ref.invalidate(reviewProvider),
          child: const Text('Try again'),
        ),
      );
      if (questions == 0) return notice;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [questionsBlock(), const SizedBox(height: 12), notice],
      );
    }
    final jobs = reviewNeedsCount(review.value) ?? 0;
    if (jobs == 0 && questions == 0) {
      final open = ref.watch(pendingQuestionsProvider);
      // Saying all is clear would be a guess while the questions are unknown.
      if (open.hasError && !open.hasValue) {
        return InfoNotice(
          message: 'No job needs review, but your open questions could not be loaded.',
          action: TextButton(
            onPressed: () => ref.invalidate(pendingQuestionsProvider),
            child: const Text('Try again'),
          ),
        );
      }
      if (quietWhenClear || !open.hasValue) return const SizedBox.shrink();
      return Row(
        key: const ValueKey('home-caught-up'),
        children: [
          LucideIcon(
            'circle-check',
            size: 26,
            color: AppTheme.primaryOf(context),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'All caught up',
                  style: nrText(context, size: 18, weight: FontWeight.w700),
                ),
                Text(
                  'No job needs review right now.',
                  style: nrText(
                    context,
                    size: 14,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ],
            ),
          ),
        ],
      );
    }
    if (jobs == 0) return questionsBlock();
    return GestureDetector(
      key: const ValueKey('home-pending'),
      behavior: HitTestBehavior.opaque,
      excludeFromSemantics: true,
      onTap: openReview,
      child: NrNeedsYou(
        title:
            '$jobs job${jobs == 1 ? '' : 's'} need${jobs == 1 ? 's' : ''} review',
        message: _breakdown(review.value),
        actionLabel: jobs == 1 ? 'Review it' : 'Review them',
        actionKey: const ValueKey('home-review'),
        onAction: openReview,
        child: questions == 0
            ? null
            : _ApricotLink(
                key: const ValueKey('home-answer'),
                label: 'Answer $asks',
                onTap: openQuestions,
              ),
      ),
    );
  }
}

/// Second way forward inside the apricot block.
class _ApricotLink extends StatelessWidget {
  const _ApricotLink({super.key, required this.label, required this.onTap});
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ink = AppTheme.warnOf(context);
    return Semantics(
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Row(
            children: [
              LucideIcon('message-circle', size: 19, color: ink),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  label,
                  style: nrText(
                    context,
                    size: 15,
                    weight: FontWeight.w700,
                    color: ink,
                  ),
                ),
              ),
              LucideIcon('chevron-right', size: 18, color: ink),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// What happens next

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

String _modeWords(_SendMode mode) => switch (mode) {
  _SendMode.practice => 'Practice mode: nothing is sent.',
  _SendMode.live => 'Real applications and emails are sent.',
  _SendMode.blocked =>
    'Real sending is turned off in your profile, so nothing is sent.',
  _SendMode.unknown => 'The server did not say whether this sends for real.',
};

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

class _WhatsNext extends ConsumerStatefulWidget {
  const _WhatsNext(this.data);
  final Map<String, dynamic> data;
  @override
  ConsumerState<_WhatsNext> createState() => _WhatsNextState();
}

class _WhatsNextState extends ConsumerState<_WhatsNext> {
  bool _busy = false;

  Future<void> _toggle(bool allow) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await setAutomatedRuns(ref, allow);
      if (!mounted) return;
      ref.invalidate(statusProvider);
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
    final data = widget.data;
    final automation = AutomationStatus(data);
    final stopped = automation.paused;
    final next = _nextRun(data);
    final hasSchedule = data['scheduler'] != null;
    final mode = _sendMode(data);
    void openSchedule() => context.go('/runs?view=schedule');
    final cooldowns =
        (data['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};

    final Widget nextRow;
    if (stopped) {
      nextRow = NrListRow(
        icon: 'calendar-clock',
        title: 'Your schedule is on hold',
        subtitle: 'It carries on when Autopilot is back on.',
        onTap: openSchedule,
      );
    } else if (automation.offline) {
      nextRow = NrListRow(
        icon: 'octagon-alert',
        danger: true,
        title: 'The scheduler has stopped',
        subtitle: 'Check the server before relying on a scheduled run.',
        onTap: openSchedule,
      );
    } else if (next == null) {
      nextRow = NrListRow(
        icon: 'calendar-clock',
        title: hasSchedule ? 'Nothing scheduled' : 'Schedule unavailable',
        subtitle: hasSchedule
            ? 'Pick a time and NextRole works by itself.'
            : 'The server did not report its schedule.',
        onTap: openSchedule,
      );
    } else {
      final nextMode = _sendMode(data, next.dryRun);
      nextRow = NrListRow(
        icon: 'calendar-clock',
        title: next.at == null
            ? 'Next run is due now'
            : 'Next run ${_midSentence(nrWhen(next.at))}',
        subtitle: [
          next.serverTime ? '${next.name} (server time).' : '${next.name}.',
          // Said once below when it is the same as the usual mode.
          if (nextMode != mode) _modeWords(nextMode),
        ].join(' '),
        onTap: openSchedule,
      );
    }

    return NrSection(
      title: "What's next",
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const QueueBanner(),
          NrGroup(
            dividerIndent: 51,
            children: [
              NrSwitchRow(
                switchKey: const ValueKey('home-autopilot-toggle'),
                icon: 'bot',
                title: 'Autopilot',
                subtitle: stopped
                    ? 'Off. Scheduled searches and sending are paused.'
                    : 'On. Runs start on schedule.',
                value: !stopped,
                onChanged: _busy ? null : _toggle,
              ),
              nextRow,
              NrListRow(
                key: const ValueKey('home-send-mode'),
                icon: mode == _SendMode.live ? 'send' : 'shield-check',
                title: switch (mode) {
                  _SendMode.practice => 'Practice mode is on',
                  _SendMode.live => 'Real sending is on',
                  _SendMode.blocked => 'Real sending is off',
                  _SendMode.unknown => 'Sending mode unknown',
                },
                subtitle: switch (mode) {
                  _SendMode.practice => 'Nothing is sent unless you choose to.',
                  _SendMode.live => 'Applications and emails go out for real.',
                  _SendMode.blocked =>
                    'Turned off in your profile. Practice runs still work.',
                  _SendMode.unknown => _modeWords(mode),
                },
              ),
              for (final entry in cooldowns.entries)
                () {
                  final clean = friendlyCooldownMessage(entry.key, entry.value);
                  return NrListRow(
                    icon: 'circle-pause',
                    title: '${friendlyPlatformName(entry.key)} is paused',
                    subtitle: clean,
                    subtitleMaxLines: 5,
                  );
                }(),
            ],
          ),
        ],
      ),
    );
  }

  static String _midSentence(String when) =>
      when.startsWith('Today') || when.startsWith('Tomorrow')
      ? when.replaceFirst('T', 't')
      : when;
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
      title: 'From your recent runs',
      child: NrGroup(
        dividerIndent: 51,
        children: [
          for (final run in notices)
            NrListRow(
              icon: 'info',
              title: runTitle('${run['kind'] ?? ''}'),
              subtitle: runNotice(run),
              subtitleMaxLines: 6,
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
// Setup

class _SetupState {
  _SetupState(Map<String, dynamic> data, AsyncValue<List<Object?>> vault)
    : resume = data['resume'] as Map? ?? const {},
      linked = linkedPlatforms(data),
      answers = vault.value?.length,
      answersFailed = vault.hasError;

  final Map resume;
  final List<String> linked;
  final int? answers;
  final bool answersFailed;

  bool get hasResume => resume['exists'] == true;
  String get fileName =>
      '${resume['original_filename'] ?? resume['attachment_name'] ?? ''}'
          .trim();
  List<String> get missing => [
    for (final p in homePlatforms)
      if (!linked.contains(p.$2)) p.$2,
  ];
  bool get allLinked => missing.isEmpty;
  bool get hasAnswers => (answers ?? 0) > 0;
  int get done => [hasResume, allLinked, hasAnswers].where((d) => d).length;
}

/// Open steps while something is missing, one closed row once all is done.
class _SetupSection extends StatelessWidget {
  const _SetupSection(this.setup, {this.top = 28});
  final _SetupState setup;
  final double top;

  @override
  Widget build(BuildContext context) {
    final s = setup;
    final complete = s.done == 3;
    final rows = [
      NrListRow(
        key: const ValueKey('home-setup:resume'),
        leading: _StepMark(1, done: s.hasResume),
        title: s.hasResume ? 'Resume uploaded' : 'Upload your resume',
        subtitle: s.hasResume
            ? s.fileName
            : 'NextRole matches jobs against it.',
        onTap: () => context.go('/settings/resume'),
      ),
      NrListRow(
        key: const ValueKey('home-setup:sites'),
        leading: _StepMark(2, done: s.allLinked),
        title: s.linked.isEmpty
            ? 'Sign in to your job sites'
            : s.allLinked
            ? '${_joinNames(s.linked)} linked'
            : 'Link ${_joinNames(s.missing)}',
        subtitle: [
          if (s.linked.isEmpty) '${_joinNames(s.missing)}.',
          if (s.linked.isNotEmpty && !s.allLinked)
            '${_joinNames(s.linked)} linked already.',
          'Naukri and Indeed applications are finished on your phone.',
        ].join(' '),
        subtitleMaxLines: 8,
        onTap: () => context.push('/tools/login_platform'),
      ),
      NrListRow(
        key: const ValueKey('home-setup:answers'),
        leading: _StepMark(3, done: s.hasAnswers),
        title: 'Saved answers',
        subtitle: s.answersFailed
            ? 'Could not load them.'
            : s.answers == null
            ? 'Reused when a form asks the same thing.'
            : s.answers == 0
            ? 'None yet. Answer a form question once and it is reused.'
            : '${s.answers} saved and reused on forms.',
        onTap: () => context.push('/settings/profile?section=answers'),
      ),
    ];
    if (complete) {
      return Padding(
        key: const ValueKey('home-setup'),
        padding: EdgeInsets.only(top: top),
        child: NrGroup(
          children: [
            NrDisclosure(
              icon: 'circle-check',
              title: 'Setup complete',
              subtitle: 'Resume, job sites and saved answers',
              children: rows,
            ),
          ],
        ),
      );
    }
    return NrSection(
      key: const ValueKey('home-setup'),
      title: 'Finish setting up',
      top: top,
      trailing: NrStatusPill('${s.done} of 3 done', tone: NrTone.info),
      child: NrGroup(dividerIndent: 60, children: rows),
    );
  }
}

class _StepMark extends StatelessWidget {
  const _StepMark(this.number, {required this.done});
  final int number;
  final bool done;

  @override
  Widget build(BuildContext context) => Semantics(
    label: done ? 'Done' : 'Step $number, not done',
    excludeSemantics: true,
    child: Container(
      width: 30,
      height: 30,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: done
            ? AppTheme.successSoftOf(context)
            : AppTheme.primarySoftOf(context),
      ),
      child: done
          ? LucideIcon(
              'check',
              size: 16,
              strokeWidth: 2.6,
              color: AppTheme.successOf(context),
            )
          : Text(
              '$number',
              textScaler: TextScaler.noScaling,
              style: nrText(
                context,
                size: 14,
                weight: FontWeight.w800,
                height: 1,
                color: AppTheme.primaryTextOf(context),
              ),
            ),
    ),
  );
}

// ---------------------------------------------------------------------------
// Bell

/// Everything that needs the user right now, opened from the bell.
class _HomeAlertsSheet extends ConsumerWidget {
  const _HomeAlertsSheet();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider).value;
    final cooldowns =
        (status?['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};
    final attention = ref.watch(attentionProvider).value ?? const [];
    final qCount = _openQuestions(ref);
    final review = ref.watch(reviewProvider);
    final pending = ref.watch(pendingQuestionsProvider);
    final unchecked =
        (review.hasError && !review.hasValue) ||
        (pending.hasError && !pending.hasValue);
    final reviewCounts = review.value?['counts'] as Map? ?? const {};
    final reviewCount = reviewCounts.values.whereType<num>().fold<int>(
      0,
      (a, b) => a + b.toInt(),
    );
    final router = GoRouter.of(context);
    final navigator = Navigator.of(context);
    void open(void Function() go) {
      navigator.pop();
      go();
    }

    final needs = <Widget>[
      for (final r in attention)
        NrListRow(
          key: ValueKey('alert-attention-${r['id']}'),
          leading: const _AlertIcon('bell-ring'),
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
          leading: const _AlertIcon('message-circle'),
          title: 'Answer $qCount question${qCount == 1 ? '' : 's'}',
          subtitle: 'Answer once and it is reused on future forms',
          onTap: () => open(() => router.push('/questions')),
        ),
      if (reviewCount > 0)
        NrListRow(
          key: const ValueKey('alert-review'),
          leading: const _AlertIcon('list-checks'),
          title:
              'Review $reviewCount application${reviewCount == 1 ? '' : 's'}',
          subtitle: 'Finish or check them in Jobs',
          onTap: () => open(() => router.go('/jobs?stage=review')),
        ),
    ];
    final paused = <Widget>[
      for (final entry in cooldowns.entries)
        NrListRow(
          key: ValueKey('alert-cooldown-${entry.key}'),
          icon: 'circle-pause',
          title: 'Paused for ${friendlyPlatformName(entry.key)}',
          subtitle: friendlyCooldownMessage(entry.key, entry.value),
          subtitleMaxLines: 5,
        ),
    ];
    return NrSheet(
      title: 'Needs your attention',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (unchecked) ...[
            InfoNotice(
              key: const ValueKey('alerts-unchecked'),
              message: 'Some of this could not be loaded, so something may be missing here.',
              attention: true,
              action: TextButton(
                onPressed: () {
                  ref.invalidate(reviewProvider);
                  ref.invalidate(pendingQuestionsProvider);
                },
                child: const Text('Try again'),
              ),
            ),
            if (needs.isNotEmpty || paused.isNotEmpty)
              const SizedBox(height: 12),
          ],
          if (needs.isEmpty && paused.isEmpty && !unchecked)
            const NrEmpty(
              key: ValueKey('alerts-caught-up'),
              kind: NrIllustrationKind.done,
              title: 'All caught up',
              message: 'Nothing needs you right now.',
            ),
          if (needs.isNotEmpty) NrGroup(dividerIndent: 70, children: needs),
          if (needs.isNotEmpty && paused.isNotEmpty) const SizedBox(height: 12),
          if (paused.isNotEmpty) NrGroup(dividerIndent: 51, children: paused),
        ],
      ),
    );
  }
}

class _AlertIcon extends StatelessWidget {
  const _AlertIcon(this.icon);
  final String icon;

  @override
  Widget build(BuildContext context) => NrIconTile(
    icon,
    size: 40,
    iconSize: 20,
    background: AppTheme.warnSoftOf(context),
    foreground: AppTheme.warnOf(context),
  );
}

// ---------------------------------------------------------------------------
// First run: no server yet

class _FirstRunHeader extends StatelessWidget {
  const _FirstRunHeader();

  @override
  Widget build(BuildContext context) => Column(
    key: const ValueKey('not-connected-card'),
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        'NextRole',
        style: nrText(
          context,
          size: 18,
          weight: FontWeight.w800,
          color: Colors.white,
        ),
      ),
      const SizedBox(height: 20),
      const ExcludeSemantics(
        child: Center(
          child: SizedBox(
            width: 320,
            child: AspectRatio(
              aspectRatio: 320 / 184,
              child: CustomPaint(painter: _JourneyPainter()),
            ),
          ),
        ),
      ),
      const SizedBox(height: 24),
      Semantics(
        header: true,
        child: Text(
          'Let your job search run itself',
          style: nrText(
            context,
            size: 34,
            weight: FontWeight.w800,
            height: 1.12,
            color: Colors.white,
          ),
        ),
      ),
      const SizedBox(height: 10),
      Text(
        'Connect your NextRole server to begin.',
        style: nrText(context, size: 16, color: Colors.white),
      ),
      const SizedBox(height: 24),
      NrButton(
        key: const ValueKey('not-connected-connect'),
        label: 'Connect your server',
        icon: 'link',
        kind: NrButtonKind.onColor,
        height: 56,
        onPressed: () => GoRouter.maybeOf(context)?.push('/settings'),
      ),
    ],
  );
}

class _FirstRunBody extends StatelessWidget {
  const _FirstRunBody();

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 20),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (icon, title, text) in const [
          ('search', 'Finds jobs', 'Matched against your own resume.'),
          (
            'send',
            'Applies and emails',
            'Applications and recruiter emails, only when you allow real sending.',
          ),
          (
            'message-circle',
            'Asks you',
            'When a form needs an answer only you have.',
          ),
        ])
          NrListRow(
            leading: NrIconTile(
              icon,
              size: 44,
              iconSize: 21,
              radius: 14,
              background: AppTheme.primarySoftOf(context),
              foreground: AppTheme.primaryTextOf(context),
            ),
            title: title,
            subtitle: text,
            subtitleMaxLines: 6,
            padding: const EdgeInsets.symmetric(vertical: 10),
          ),
      ],
    ),
  );
}

/// One line from a search, through a job card, to a sent letter. Drawn on a
/// 320 x 184 board for a cobalt ground.
class _JourneyPainter extends CustomPainter {
  const _JourneyPainter();

  static const _ink = Color(0xFF141A33);
  static const _mist = Color(0xFFC9D3FF);
  static const _deep = AppTheme.primaryPressed;

  Paint _fill(Color c) => Paint()..color = c;
  Paint _stroke(Color c, double w) => Paint()
    ..color = c
    ..style = PaintingStyle.stroke
    ..strokeWidth = w
    ..strokeCap = StrokeCap.round
    ..strokeJoin = StrokeJoin.round;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 320, size.height / 184);
    // The path behind everything.
    canvas.drawPath(
      Path()
        ..moveTo(52, 128)
        ..cubicTo(84, 178, 122, 176, 160, 112)
        ..cubicTo(192, 58, 226, 20, 270, 52),
      _stroke(_deep, 18),
    );

    // Search.
    canvas
      ..drawLine(
        const Offset(74, 146),
        const Offset(98, 170),
        _stroke(_ink, 15),
      )
      ..drawCircle(const Offset(50, 122), 40, _fill(Colors.white))
      ..drawCircle(const Offset(50, 122), 26, _fill(AppTheme.primary))
      ..drawArc(
        Rect.fromCircle(center: const Offset(50, 122), radius: 16),
        3.3,
        1.2,
        false,
        _stroke(Colors.white, 5),
      );

    // Job card, with a second one tucked behind it.
    void card(Offset at, double turn, Color paper, void Function() inside) {
      canvas
        ..save()
        ..translate(at.dx, at.dy)
        ..rotate(turn)
        ..drawRRect(
          RRect.fromRectAndRadius(
            const Rect.fromLTWH(-46, -58, 92, 116),
            const Radius.circular(16),
          ),
          _fill(paper),
        );
      inside();
      canvas.restore();
    }

    card(const Offset(170, 88), .16, _mist, () {});
    card(const Offset(158, 92), -.07, Colors.white, () {
      canvas
        ..drawRRect(
          RRect.fromRectAndRadius(
            const Rect.fromLTWH(-32, -44, 30, 30),
            const Radius.circular(9),
          ),
          _fill(AppTheme.primary),
        )
        ..drawLine(
          const Offset(10, -34),
          const Offset(30, -34),
          _stroke(_mist, 6),
        )
        ..drawLine(
          const Offset(10, -22),
          const Offset(22, -22),
          _stroke(_mist, 6),
        )
        ..drawLine(const Offset(-29, 4), const Offset(29, 4), _stroke(_mist, 6))
        ..drawLine(
          const Offset(-29, 18),
          const Offset(12, 18),
          _stroke(_mist, 6),
        )
        ..drawRRect(
          RRect.fromRectAndRadius(
            const Rect.fromLTWH(-32, 31, 64, 15),
            const Radius.circular(8),
          ),
          _fill(_ink),
        );
    });

    // Letter on its way.
    canvas
      ..save()
      ..translate(268, 58)
      ..rotate(.12);
    final letter = RRect.fromRectAndRadius(
      const Rect.fromLTWH(-42, -29, 84, 58),
      const Radius.circular(12),
    );
    canvas
      ..drawRRect(letter, _fill(Colors.white))
      ..drawPath(
        Path()
          ..moveTo(-30, -16)
          ..lineTo(0, 7)
          ..lineTo(30, -16),
        _stroke(AppTheme.primary, 6),
      )
      ..restore()
      ..drawLine(
        const Offset(250, 112),
        const Offset(286, 116),
        _stroke(_mist, 6),
      )
      ..drawLine(
        const Offset(236, 130),
        const Offset(262, 133),
        _stroke(_mist, 6),
      );
  }

  @override
  bool shouldRepaint(_JourneyPainter oldDelegate) => false;
}
