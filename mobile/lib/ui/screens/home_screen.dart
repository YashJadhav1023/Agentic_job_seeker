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
  _ => '${names.sublist(0, names.length - 1).join(', ')} & ${names.last}',
};

List<String> linkedPlatforms(Map<String, dynamic> status) {
  final sessions = status['login_sessions_saved'] as Map? ?? const {};
  return [
    for (final p in homePlatforms)
      if (sessions[p.$1] == true) p.$2,
  ];
}

/// Home tab: NextRole header, autopilot hero, daily caps, one-time setup and
/// the pending-answer card, all from live server state.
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
      return Scaffold(
        body: SafeArea(
          bottom: false,
          child: ContentFrame(
            maxWidth: 720,
            child: ListView(
              padding: nrScreenPadding,
              children: [
                _HomeHeader(greeting: _greeting(null), pending: 0),
                const DirectUpdatePanel(),
                const SizedBox(height: 24),
                const NotConnectedCard(
                  title: 'Your next chapter starts here.',
                  message:
                      'Connect your server, upload your resume, and start a focused job search.',
                ),
              ],
            ),
          ),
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
    final qCount = ref.watch(pendingQuestionsProvider).value?.length ?? 0;
    final reviewCounts =
        (ref.watch(reviewProvider).value?['counts'] as Map? ?? const {});
    final reviewCount = reviewCounts.values
        .whereType<num>()
        .fold<int>(0, (a, b) => a + b.toInt());
    final pending = qCount > 0 ? qCount : reviewCount;
    final data = status.value;
    final header = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _HomeHeader(greeting: _greeting(data), pending: pending),
        const DirectUpdatePanel(),
      ],
    );
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 720,
          child: RefreshIndicator(
                  onRefresh: _refresh,
                  child: status.when(
                    skipLoadingOnRefresh: true,
                    skipLoadingOnReload: true,
                    loading: () => ListView(
                      padding: nrScreenPadding,
                      children: [
                        header,
                        const SizedBox(height: 64),
                        Center(
                          child: CircularProgressIndicator(
                            strokeWidth: 2.5,
                            color: AppTheme.primaryOf(context),
                          ),
                        ),
                      ],
                    ),
                    error: (e, _) => ListView(
                      physics: const AlwaysScrollableScrollPhysics(),
                      padding: nrScreenPadding,
                      children: [
                        header,
                        ErrorPanel(
                          error: e,
                          onRetry: _refresh,
                        ),
                      ],
                    ),
                    data: (data) => ListView(
                      physics: const AlwaysScrollableScrollPhysics(),
                      padding: nrScreenPadding,
                      children: [
                        header,
                        const SizedBox(height: nrBlockGap),
                        _AutopilotHero(data, pending: pending, questions: qCount),
                        const SizedBox(height: nrBlockGap),
                        const AttentionBanner(),
                        const QueueBanner(),
                        _Cooldowns(data),
                        _DailyCaps(data),
                        const _BacklogQueueCard(),
                        const SizedBox(height: nrBlockGap),
                        _SetupCard(data),
                        const SizedBox(height: nrBlockGap),
                        const _PendingCard(),
                        const _RunNotices(),
                      ],
                    ),
                  ),
                ),
        ),
      ),
    );
  }

  String _greeting(Map<String, dynamic>? data) {
    final name = '${data?['candidate'] ?? ''}'.trim();
    final first = name.isEmpty || name.toLowerCase() == 'your name'
        ? ''
        : name.split(RegExp(r'\s+')).first;
    if (data == null) return first.isEmpty ? 'Welcome' : 'Hi $first';
    final linked = linkedPlatforms(data);
    final ready =
        (data['resume'] as Map?)?['exists'] == true &&
        homePlatforms.every((p) => linked.contains(p.$2));
    final hello = first.isEmpty ? 'Hi' : 'Hi $first';
    return ready
        ? "$hello, you're all set 👋"
        : '$hello, finish setup to start';
  }
}

class _HomeHeader extends StatelessWidget {
  const _HomeHeader({required this.greeting, required this.pending});
  final String greeting;
  final int pending;

  @override
  Widget build(BuildContext context) => NrScreenHeader(
    overline: greeting,
    title: 'NextRole',
    trailing: Tooltip(
      message: 'Review pending actions',
      child: Semantics(
        button: true,
        label: pending > 0
            ? 'Review pending actions, $pending waiting'
            : 'Review pending actions',
        excludeSemantics: true,
        child: InkWell(
          key: const ValueKey('home-bell'),
          customBorder: const CircleBorder(),
          onTap: () => showModalBottomSheet<void>(
            context: context,
            useRootNavigator: true,
            useSafeArea: true,
            showDragHandle: true,
            isScrollControlled: true,
            builder: (_) => const _HomeAlertsSheet(),
          ),
          child: Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: AppTheme.surfaceOf(context),
              shape: BoxShape.circle,
              border: Border.all(color: AppTheme.borderOf(context)),
            ),
            child: Stack(
              alignment: Alignment.center,
              children: [
                LucideIcon('bell', size: 18, color: AppTheme.textOf(context)),
                if (pending > 0)
                  Positioned(
                    top: 6,
                    right: 6,
                    child: Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(
                        color: const Color(0xFFF59E0B),
                        shape: BoxShape.circle,
                        border: Border.all(
                          color: AppTheme.surfaceOf(context),
                          width: 2,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

class _AutopilotHero extends ConsumerStatefulWidget {
  const _AutopilotHero(
    this.data, {
    required this.pending,
    required this.questions,
  });
  final Map<String, dynamic> data;
  final int pending;
  final int questions;
  @override
  ConsumerState<_AutopilotHero> createState() => _AutopilotHeroState();
}

class _AutopilotHeroState extends ConsumerState<_AutopilotHero> {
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
    final linked = linkedPlatforms(data);
    final where = linked.isEmpty
        ? 'No job sites linked yet'
        : 'Saved sign-ins · ${_joinNames(linked)}';
    final subtitle = stopped
        ? 'STOP is on · scheduled searches and sending are paused'
        : '$where · Default · ${automation.mode()}'
          '${linked.contains('Indeed') ? '\nFinish Indeed applications on your phone.' : ''}'
          '${data['scheduler'] != null ? '\n${automation.next}' : ''}';
    return NrHeroCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  color: stopped
                      ? const Color(0xFFFCD34D)
                      : const Color(0xFF6EE7B7),
                  shape: BoxShape.circle,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Autopilot · ${automation.state}',
                  style: nrText(
                    context,
                    size: 15,
                    weight: FontWeight.w800,
                    color: Colors.white,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              _busy
                  ? const SizedBox(
                      width: 38,
                      height: 22,
                      child: Center(
                        child: SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        ),
                      ),
                    )
                  : NrSwitch(
                      key: const ValueKey('home-autopilot-toggle'),
                      value: !stopped,
                      scale: 0.86,
                      semanticLabel: 'Allow automated runs',
                      onTrack: Colors.white.withValues(alpha: 0.42),
                      offTrack: const Color(0x520F172A),
                      onChanged: _toggle,
                    ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            // Keep the live mode together even when the preceding time wraps.
            subtitle.replaceAll('Live sends on', 'Live\u00a0sends\u00a0on'),
            semanticsLabel: subtitle,
            style: nrText(
              context,
              size: 11,
              color: Colors.white.withValues(alpha: 0.85),
              height: 1.375,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: _HeroButton(
                  key: const ValueKey('home-run-cycle'),
                  label: 'Run Cycle',
                  icon: 'play',
                  filled: true,
                  onTap: () => fullAutopilot.open(context),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _HeroButton(
                  key: ValueKey(
                    widget.pending > 0 ? 'home-hero-review' : 'home-hero-search',
                  ),
                  label: widget.questions > 0
                      ? 'Answer ${widget.questions} question${widget.questions == 1 ? '' : 's'}'
                      : widget.pending > 0
                      ? 'Review ${widget.pending} application${widget.pending == 1 ? '' : 's'}'
                      : 'Search Jobs',
                  icon: widget.pending > 0 ? 'bell-ring' : 'search',
                  onTap: () => widget.questions > 0
                      ? context.push('/questions')
                      : widget.pending > 0
                      ? context.go('/jobs?stage=review')
                      : context.go('/search'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _HeroButton extends StatelessWidget {
  const _HeroButton({
    super.key,
    required this.label,
    required this.onTap,
    this.icon,
    this.filled = false,
  });
  final String label;
  final String? icon;
  final bool filled;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    const blue700 = Color(0xFF1D4ED8);
    final fg = filled ? blue700 : Colors.white;
    return Material(
      color: filled ? Colors.white : Colors.white.withValues(alpha: 0.15),
      borderRadius: BorderRadius.circular(12),
      elevation: 0,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Container(
          constraints: const BoxConstraints(minHeight: 48),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          alignment: Alignment.center,
          decoration: filled
              ? BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(12),
                  boxShadow: const [
                    BoxShadow(
                      color: Color(0x0F0F172A),
                      blurRadius: 6,
                      offset: Offset(0, 2),
                    ),
                  ],
                )
              : null,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                LucideIcon(icon!, size: 12, color: fg, fill: true),
                const SizedBox(width: 6),
              ],
              Flexible(
                child: Text(
                  label,
                  textAlign: TextAlign.center,
                  style: nrText(
                    context,
                    size: filled ? 12 : 11.5,
                    weight: filled ? FontWeight.w800 : FontWeight.w700,
                    color: fg,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

String _friendlyPlatform(Object rawKey) {
  final clean = '$rawKey'.trim().toLowerCase().replaceAll('_', ' ');
  return switch (clean) {
    'linkedin' => 'LinkedIn',
    'linkedin search' => 'LinkedIn search',
    'naukri' => 'Naukri',
    'naukri search' => 'Naukri search',
    'indeed' => 'Indeed',
    _ =>
      clean.isEmpty ? 'Site' : '${clean[0].toUpperCase()}${clean.substring(1)}',
  };
}

/// Platform cooldowns reported by the hub (only shown when present).
class _Cooldowns extends StatelessWidget {
  const _Cooldowns(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final cooldowns =
        (data['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};
    final blocked = data['real_actions_allowed'] == false;
    if (cooldowns.isEmpty && !blocked) return const SizedBox.shrink();
    return Column(
      children: [
        for (final entry in cooldowns.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: InfoNotice(
              attention: true,
              icon: Icons.schedule_rounded,
              message:
                  'Paused for ${_friendlyPlatform(entry.key)}: ${entry.value}',
            ),
          ),
        if (blocked)
          const Padding(
            padding: EdgeInsets.only(bottom: 12),
            child: InfoNotice(
              message: 'Real sending is turned off in your profile. You can still run previews without sending anything.',
            ),
          ),
      ],
    );
  }
}

class _DailyCaps extends StatelessWidget {
  const _DailyCaps(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final today = data['today'] as Map? ?? const {};
    final caps = today['caps'] as Map? ?? const {};
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: _CapCard(
              key: const ValueKey('cap:applications'),
              onTap: () => showTodayActivitySheet(context, 0),
              label: 'Applied today',
              value: today['applications'],
              cap: caps['applications'],
              accent: AppTheme.primaryDeepOf(context),
              colors: const [AppTheme.nextRoleSky, AppTheme.nextRoleBlue],
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: _CapCard(
              key: const ValueKey('cap:emails'),
              onTap: () => showTodayActivitySheet(context, 1),
              label: 'HR emails',
              value: today['emails_sent'],
              cap: caps['emails'],
              accent: AppTheme.successOf(context),
              colors: const [Color(0xFF10B981), Color(0xFF34D399)],
            ),
          ),
        ],
      ),
    );
  }
}

class _CapCard extends StatelessWidget {
  const _CapCard({
    super.key,
    required this.label,
    required this.value,
    required this.cap,
    required this.accent,
    required this.colors,
    required this.onTap,
  });
  final VoidCallback onTap;
  final String label;
  final Object? value;
  final Object? cap;
  final Color accent;
  final List<Color> colors;

  @override
  Widget build(BuildContext context) {
    final v = value is num ? value as num : null;
    final c = cap is num && (cap as num) > 0 ? cap as num : null;
    final ratio = v != null && c != null ? (v / c).clamp(0.0, 1.0) : 0.0;
    final pct = v != null && c != null ? '${(v / c * 100).round()}%' : '';
    return NrCard(
      padding: const EdgeInsets.all(14),
      onTap: onTap,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(
                    context,
                    size: 11,
                    weight: FontWeight.w700,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ),
              Text(
                pct,
                style: nrText(
                  context,
                  size: 10.5,
                  weight: FontWeight.w700,
                  color: accent,
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text.rich(
            TextSpan(
              children: [
                TextSpan(
                  text: v == null ? '—' : '$v',
                  style: nrText(
                    context,
                    size: 22,
                    weight: FontWeight.w800,
                    height: 1.1,
                  ),
                ),
                TextSpan(
                  text: c == null ? '  no daily cap' : '  / $c',
                  style: nrText(
                    context,
                    size: 11,
                    weight: FontWeight.w600,
                    color: AppTheme.textMutedOf(context),
                    height: 1.1,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 10),
          NrProgressBar(value: ratio.toDouble(), colors: colors),
        ],
      ),
    );
  }
}

/// Backlog-first queue card showing real unapplied `scored` and safe
/// `retryable` totals from the server so users work existing jobs before
/// starting more searches.
class _BacklogQueueCard extends ConsumerWidget {
  const _BacklogQueueCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final readyRaw = ref
        .watch(jobsProvider(const JobFilter(status: 'scored')))
        .value?['total'];
    final retryRaw = ref
        .watch(jobsProvider(const JobFilter(status: 'retryable')))
        .value?['total'];
    final ready = readyRaw is num ? readyRaw.toInt() : 0;
    final retryable = retryRaw is num ? retryRaw.toInt() : 0;
    if (ready <= 0 && retryable <= 0) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: nrBlockGap),
      child: NrCard(
        key: const ValueKey('home-backlog-card'),
        padding: const EdgeInsets.all(14),
        onTap: () => context.go(ready > 0 ? '/jobs?stage=ready' : '/jobs?stage=failed'),
        child: Row(
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: AppTheme.primarySoftOf(context),
                borderRadius: BorderRadius.circular(12),
              ),
              alignment: Alignment.center,
              child: LucideIcon(
                'list-checks',
                size: 18,
                color: AppTheme.primaryOf(context),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    ready > 0
                        ? 'Work backlog · $ready ready'
                        : '$retryable safe to retry',
                    style: nrText(
                      context,
                      size: 13.5,
                      weight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    retryable > 0 && ready > 0
                        ? 'Review ready jobs and $retryable retryable before searching more.'
                        : 'Open Jobs to review and apply in batches.',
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
            NrBadge(
              'Open',
              background: AppTheme.primarySoftOf(context),
              foreground: AppTheme.primaryTextOf(context),
              fontSize: 11,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
            ),
          ],
        ),
      ),
    );
  }
}

class _SetupCard extends ConsumerWidget {
  const _SetupCard(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final resume = data['resume'] as Map? ?? const {};
    final hasResume = resume['exists'] == true;
    final fileName =
        '${resume['original_filename'] ?? resume['attachment_name'] ?? ''}'
            .trim();
    final linked = linkedPlatforms(data);
    final missing = [
      for (final p in homePlatforms)
        if (!linked.contains(p.$2)) p.$2,
    ];
    final allLinked = linked.isNotEmpty && missing.isEmpty;
    final vault = ref.watch(memoryVaultProvider);
    final learned = vault.value?.length;
    final ready = [
      hasResume,
      allLinked,
      (learned ?? 0) > 0,
    ].where((done) => done).length;
    final success = AppTheme.successOf(context);
    Widget check(bool done) => done
        ? LucideIcon('circle-check', size: 16, color: const Color(0xFF10B981))
        : LucideIcon(
            'circle-alert',
            size: 16,
            color: AppTheme.warnAccentOf(context),
          );
    final rowStyle = nrText(context, size: 12.5, weight: FontWeight.w600);
    return NrCard(
      key: const ValueKey('home-setup'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrSectionTitle(
            'One-time setup',
            trailing: NrBadge(
              '$ready / 3 Ready',
              background: ready == 3
                  ? AppTheme.successSoftOf(context)
                  : AppTheme.warnSoftOf(context),
              foreground: ready == 3 ? success : AppTheme.warnOf(context),
            ),
          ),
          const SizedBox(height: 10),
          NrSoftRow(
            onTap: () => context.go('/settings/resume'),
            trailing: check(hasResume),
            child: Text(
              hasResume
                  ? '1. Resume uploaded${fileName.isEmpty ? '' : ' ($fileName)'}'
                  : '1. Upload your resume',
              style: rowStyle,
            ),
          ),
          const SizedBox(height: 6),
          NrSoftRow(
            onTap: () => context.push('/tools/login_platform'),
            trailing: check(allLinked),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  linked.isEmpty
                      ? '2. Link ${_joinNames(missing)}'
                      : missing.isEmpty
                      ? '2. ${_joinNames(linked)} linked'
                      : '2. ${_joinNames(linked)} linked · add ${_joinNames(missing)}',
                  style: rowStyle,
                ),
                const SizedBox(height: 4),
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    NrBadge(
                      'Naukri · Phone apply',
                      background: AppTheme.primarySoftOf(context),
                      foreground: AppTheme.primaryTextOf(context),
                      fontSize: 10,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 7,
                        vertical: 2,
                      ),
                    ),
                    Text(
                      'Finish Naukri applies on your phone',
                      style: nrText(
                        context,
                        size: 10.5,
                        color: AppTheme.textMutedOf(context),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 6),
          NrSoftRow(
            color: AppTheme.lavenderSoftOf(context),
            onTap: () => context.push('/settings/profile?section=answers'),
            trailing: Text(
              'View',
              style:
                  nrText(
                    context,
                    size: 11.5,
                    weight: FontWeight.w700,
                    color: AppTheme.lavenderOf(context),
                  ).copyWith(
                    decoration: TextDecoration.underline,
                    decorationColor: AppTheme.lavenderOf(context),
                  ),
            ),
            child: Text(
              vault.hasError
                  ? '3. Saved form answers (could not load)'
                  : learned == null
                  ? '3. Saved form answers'
                  : '3. Saved form answers ($learned saved)',
              style: rowStyle.copyWith(color: AppTheme.lavenderOf(context)),
            ),
          ),
        ],
      ),
    );
  }
}

/// Questions waiting for a one-time answer, else review-inbox items, else
/// an all-clear card.
class _PendingCard extends ConsumerWidget {
  const _PendingCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final questions = ref.watch(pendingQuestionsProvider);
    final review = ref.watch(reviewProvider);
    if (questions.isLoading && !questions.hasValue) {
      return const SizedBox.shrink();
    }
    final loadFailed = InfoNotice(
      message: 'Pending answers could not be loaded.',
      action: TextButton(
        onPressed: () {
          ref.invalidate(pendingQuestionsProvider);
          ref.invalidate(reviewProvider);
        },
        child: const Text('Try again'),
      ),
    );
    if (questions.hasError && review.hasError) return loadFailed;
    final q = questions.value?.length ?? 0;
    final counts = (review.value?['counts'] as Map? ?? const {})
        .cast<String, dynamic>();
    final reviewTotal = counts.values.whereType<num>().fold<num>(
      0,
      (a, b) => a + b,
    );
    if (q == 0 && reviewTotal == 0) {
      // Only say "caught up" when both lists actually loaded.
      if (questions.hasError || review.hasError) return loadFailed;
      if (!review.hasValue) return const SizedBox.shrink();
      return NrCard(
        key: const ValueKey('home-caught-up'),
        color: AppTheme.successSoftOf(context),
        borderColor: Colors.transparent,
        child: Row(
          children: [
            LucideIcon(
              'party-popper',
              size: 24,
              color: AppTheme.successOf(context),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'All caught up',
                    style: nrText(
                      context,
                      size: 13.5,
                      weight: FontWeight.w800,
                      color: AppTheme.successOf(context),
                    ),
                  ),
                  Text(
                    'No question or application needs you right now.',
                    style: nrText(
                      context,
                      size: 11.5,
                      color: AppTheme.successOf(context),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    final needs = [
      for (final need in reviewNeedOrder)
        if ((counts[need] as num? ?? 0) > 0)
          '${reviewNeedLabel(need)} ${counts[need]}',
    ].join(' · ');
    final title = q > 0
        ? '$q question${q == 1 ? '' : 's'} need${q == 1 ? 's' : ''} 1-time answer'
        : '$reviewTotal application${reviewTotal == 1 ? '' : 's'} need${reviewTotal == 1 ? 's' : ''} your review';
    final subtitle = q > 0
        ? 'Saved answers are used only for matching questions and employers.'
        : needs;
    return NrCard(
      key: const ValueKey('home-pending'),
      leftAccent: AppTheme.warnAccentOf(context),
      onTap: () => q > 0
          ? context.push('/questions')
          : context.go('/jobs?stage=review'),
      child: Row(
        children: [
          NrIconTile(
            'bell-ring',
            size: 40,
            iconSize: 20,
            background: AppTheme.warnSoftOf(context),
            foreground: AppTheme.warnAccentOf(context),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: nrText(context, size: 13.5, weight: FontWeight.w800),
                ),
                if (subtitle.isNotEmpty)
                  Text(
                    subtitle,
                    style: nrText(
                      context,
                      size: 11.5,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          NrSoftButton(
            key: const ValueKey('home-review'),
            label: 'Review',
            onPressed: () => q > 0
                ? context.push('/questions')
                : context.go('/jobs?stage=review'),
          ),
        ],
      ),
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final run in notices)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: InkWell(
              borderRadius: BorderRadius.circular(18),
              onTap: () => context.push(
                '/runs/${Uri.encodeComponent('${run['run_id']}')}',
              ),
              child: InfoNotice(
                attention: true,
                message: runNotice(run),
                action: Text(
                  runTitle('${run['kind'] ?? ''}'),
                  style: nrText(
                    context,
                    size: 11.5,
                    weight: FontWeight.w600,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// Everything that needs the user right now, opened from the bell.
class _HomeAlertsSheet extends ConsumerWidget {
  const _HomeAlertsSheet();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider).value;
    final cooldowns =
        (status?['autopilot'] as Map?)?['cooldowns'] as Map? ?? const {};
    final attention = ref.watch(attentionProvider).value ?? const [];
    final qCount = ref.watch(pendingQuestionsProvider).value?.length ?? 0;
    final reviewCounts =
        ref.watch(reviewProvider).value?['counts'] as Map? ?? const {};
    final reviewCount = reviewCounts.values
        .whereType<num>()
        .fold<int>(0, (a, b) => a + b.toInt());
    final router = GoRouter.of(context);
    final navigator = Navigator.of(context);
    void open(void Function() go) {
      navigator.pop();
      go();
    }

    final rows = <Widget>[
      for (final entry in cooldowns.entries)
        _AlertRow(
          key: ValueKey('alert-cooldown-${entry.key}'),
          icon: 'clock',
          title: 'Paused for ${_friendlyPlatform(entry.key)}',
          subtitle: '${entry.value}',
        ),
      for (final r in attention)
        _AlertRow(
          key: ValueKey('alert-attention-${r['id']}'),
          icon: 'bell-ring',
          title: '${r['site'] ?? ''}'.trim().isEmpty
              ? 'The bot needs you'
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
        _AlertRow(
          key: const ValueKey('alert-questions'),
          icon: 'circle-alert',
          title: 'Answer $qCount 1-time question${qCount == 1 ? '' : 's'}',
          subtitle: 'Answer once and it is reused on future forms',
          onTap: () => open(() => router.push('/questions')),
        ),
      if (reviewCount > 0)
        _AlertRow(
          key: const ValueKey('alert-review'),
          icon: 'list-checks',
          title:
              'Review $reviewCount application${reviewCount == 1 ? '' : 's'}',
          subtitle: 'Open the review inbox',
          onTap: () => open(() => router.go('/jobs?stage=review')),
        ),
    ];
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Needs your attention',
            style: nrText(context, size: 17, weight: FontWeight.w800),
          ),
          const SizedBox(height: 12),
          if (rows.isEmpty)
            NrCard(
              key: const ValueKey('alerts-caught-up'),
              color: AppTheme.successSoftOf(context),
              borderColor: Colors.transparent,
              child: Text(
                'All caught up. Nothing needs you right now.',
                style: nrText(
                  context,
                  size: 13,
                  weight: FontWeight.w700,
                  color: AppTheme.successOf(context),
                ),
              ),
            )
          else
            for (final row in rows)
              Padding(padding: const EdgeInsets.only(bottom: 8), child: row),
        ],
      ),
    );
  }
}

class _AlertRow extends StatelessWidget {
  const _AlertRow({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    this.onTap,
  });
  final String icon;
  final String title;
  final String subtitle;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => NrCard(
    padding: const EdgeInsets.all(12),
    radius: 14,
    leftAccent: AppTheme.warnAccentOf(context),
    onTap: onTap,
    child: Row(
      children: [
        NrIconTile(
          icon,
          size: 36,
          iconSize: 18,
          background: AppTheme.warnSoftOf(context),
          foreground: AppTheme.warnAccentOf(context),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: nrText(context, size: 13, weight: FontWeight.w800),
              ),
              if (subtitle.isNotEmpty)
                Text(
                  subtitle,
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(
                    context,
                    size: 11.5,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
            ],
          ),
        ),
      ],
    ),
  );
}
