import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/polling_helper.dart';
import '../widgets/queue_banner.dart';
import 'feature_menu_screen.dart';
import 'runs_screen.dart'
    show
        runIsFailed,
        runIsRunning,
        runIsQueued,
        runTitle,
        runOriginLabel,
        runOutcomeText,
        runNotice;
import 'tool_run_screen.dart' show requireClientFrom;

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
    await ref.refresh(statusProvider.future).then<void>((_) {});
  }

  @override
  Widget build(BuildContext context) {
    _poller.setVisible(TickerMode.valuesOf(context).enabled);
    final configured = ref.watch(clientProvider) != null;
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
    return Scaffold(
      appBar: AppBar(
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                gradient: const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    Color(0xFF0284C7),
                    AppTheme.nextRoleBlue,
                    AppTheme.nextRoleIndigo,
                  ],
                ),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.north_east_rounded,
                color: Colors.white,
                size: 20,
              ),
            ),
            const SizedBox(width: 10),
            const Flexible(
              child: Text(
                'Job Seeker',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Review pending actions',
            icon: const Icon(Icons.task_alt_rounded),
            onPressed: () => context.push('/review'),
          ),
          IconButton(
            tooltip: 'Refresh overview',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: configured ? _refresh : null,
          ),
        ],
      ),
      body: ContentFrame(
        child: !configured
            ? ListView(
                children: [
                  const SizedBox(height: 32),
                  EmptyState(
                    icon: Icons.north_east_rounded,
                    title: 'Your next chapter starts here.',
                    message:
                        'Connect your server, upload your resume, and start a focused job search.',
                    action: FilledButton.icon(
                      onPressed: () => context.go('/settings'),
                      icon: const Icon(Icons.link_rounded),
                      label: const Text('Connect your server'),
                    ),
                  ),
                ],
              )
            : AsyncBody<Map<String, dynamic>>(
                value: status,
                onRetry: () => ref.invalidate(statusProvider),
                data: (data) => RefreshIndicator(
                  onRefresh: _refresh,
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
                    children: [
                      const HomeQuickActions(),
                      const SizedBox(height: 16),
                      const _ReviewQueueCard(),
                      const SizedBox(height: 24),
                      _WelcomeCard(data),
                      const SizedBox(height: 24),
                      _NextStep(data),
                      const SizedBox(height: 16),
                      const AttentionBanner(),
                      const QueueBanner(),
                      _DailyProgress(data),
                      const SizedBox(height: 24),
                      _RecentProgress(),
                      const SizedBox(height: 24),
                      _AutomationCard(data),
                      const SizedBox(height: 24),
                      _Accounts(data),
                    ],
                  ),
                ),
              ),
      ),
    );
  }
}

class _WelcomeCard extends StatelessWidget {
  const _WelcomeCard(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final candidate = '${data['candidate'] ?? ''}'.trim();
    final keywords = (data['keywords'] as List? ?? const [])
        .map((e) => '$e')
        .where((s) => s.trim().isNotEmpty)
        .take(3)
        .toList();
    final locations = (data['locations'] as List? ?? const []).join(' · ');
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: AppTheme.heroDecoration(radius: 22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  color: (data['autopilot'] as Map?)?['stopped'] == true
                      ? const Color(0xFFFCD34D)
                      : const Color(0xFF6EE7B7),
                  shape: BoxShape.circle,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  (data['autopilot'] as Map?)?['stopped'] == true
                      ? 'Autopilot Paused (STOP)'
                      : candidate.isEmpty
                      ? 'NextRole Autopilot Ready'
                      : 'Welcome back, $candidate',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    letterSpacing: -0.3,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            keywords.isEmpty
                ? 'Searching, scoring & preparing applications across LinkedIn, Naukri & Indeed.'
                : 'Looking for ${keywords.join(', ')}.',
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
              color: Colors.white.withValues(alpha: 0.92),
            ),
          ),
          if (locations.isNotEmpty) ...[
            const SizedBox(height: 6),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.place_outlined,
                  size: 16,
                  color: Colors.white.withValues(alpha: 0.85),
                ),
                const SizedBox(width: 4),
                Expanded(
                  child: Text(
                    locations,
                    style: TextStyle(
                      color: Colors.white.withValues(alpha: 0.88),
                      fontSize: 12.5,
                    ),
                  ),
                ),
              ],
            ),
          ],
          const SizedBox(height: 16),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: Colors.white,
                  foregroundColor: AppTheme.nextRoleBlue,
                ),
                onPressed: () => context.go('/search'),
                icon: const Icon(Icons.search_rounded, size: 18),
                label: const Text('Discover jobs'),
              ),
              TextButton.icon(
                style: TextButton.styleFrom(
                  backgroundColor: Colors.white.withValues(alpha: 0.16),
                  foregroundColor: Colors.white,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                ),
                onPressed: () => context.go('/jobs'),
                icon: const Icon(Icons.arrow_forward_rounded, size: 17),
                label: const Text('My applications'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _ReviewQueueCard extends StatelessWidget {
  const _ReviewQueueCard();

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: AppTheme.cardDecoration(
        context,
        radius: 20,
        border: Border.all(
          color: AppTheme.warnOf(context).withValues(alpha: 0.35),
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: AppTheme.warnSoftOf(context),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Icon(
                    Icons.notifications_active_outlined,
                    color: AppTheme.warnOf(context),
                    size: 22,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Review applications & questions',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Answer once — saved in AI Memory Vault and reused on future forms.',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            FilledButton.icon(
              onPressed: () => context.push('/review'),
              icon: const Icon(Icons.rate_review_outlined, size: 18),
              label: const Text('Review now'),
            ),
          ],
        ),
      ),
    );
  }
}

class _NextStep extends StatelessWidget {
  const _NextStep(this.data);
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final resume = (data['resume'] as Map?)?['exists'] == true;
    final missing = data['missing_profile_fields'] as List?;
    final profileReady = missing != null && missing.isEmpty;
    final (title, description, route, icon) = !resume
        ? (
            'Start with your resume',
            'Add your resume so job matches and applications use your experience.',
            '/settings/resume',
            Icons.upload_file_rounded,
          )
        : !profileReady
        ? (
            'Make your profile application-ready',
            'Review your contact details, experience, and saved answers.',
            '/settings/profile',
            Icons.person_outline_rounded,
          )
        : (
            'Give your next application a thoughtful review',
            'Check the role, your resume, and any questions that need an answer.',
            '/review',
            Icons.fact_check_outlined,
          );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'YOUR NEXT STEP',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                letterSpacing: 1.2,
                color: AppTheme.primaryTextOf(context),
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 12),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(icon, color: AppTheme.primaryOf(context), size: 24),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 6),
                      Text(description),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: () =>
                  route == '/review' ? context.push(route) : context.go(route),
              icon: const Icon(Icons.arrow_forward_rounded, size: 18),
              label: const Text('Continue'),
            ),
          ],
        ),
      ),
    );
  }
}

class _DailyProgress extends StatelessWidget {
  const _DailyProgress(this.data);
  final Map<String, dynamic> data;
  @override
  Widget build(BuildContext context) {
    final today = data['today'] as Map? ?? const {};
    final caps = today['caps'] as Map? ?? const {};
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SectionHeader(
          title: 'Today, at a glance',
          trailing: TextButton(
            onPressed: () => context.push('/report'),
            child: const Text('Report'),
          ),
        ),
        const SizedBox(height: 8),
        LayoutBuilder(
          builder: (context, constraints) {
            final wide = constraints.maxWidth >= 440;
            final width = wide
                ? (constraints.maxWidth - 12) / 2
                : constraints.maxWidth;
            return Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                for (final metric in [
                  (
                    'Applications today',
                    today['applications'],
                    caps['applications'],
                    Icons.work_outline_rounded,
                  ),
                  (
                    'Emails sent today',
                    today['emails_sent'],
                    caps['emails'],
                    Icons.mail_outline_rounded,
                  ),
                ])
                  SizedBox(
                    width: width,
                    child: Container(
                      decoration: AppTheme.cardDecoration(context, radius: 20),
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  metric.$1,
                                  style: Theme.of(context).textTheme.bodySmall
                                      ?.copyWith(fontWeight: FontWeight.w700),
                                ),
                              ),
                              Icon(
                                metric.$4,
                                color: AppTheme.primaryOf(context),
                                size: 18,
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Text(
                            metric.$2 is num ? '${metric.$2}' : '—',
                            style: metric.$2 is num
                                ? Theme.of(context).textTheme.headlineMedium
                                : Theme.of(context).textTheme.titleMedium
                                      ?.copyWith(
                                        color: AppTheme.textMutedOf(context),
                                      ),
                          ),
                          if (metric.$3 is num && (metric.$3 as num) > 0) ...[
                            Text(
                              'Daily limit: ${metric.$3}',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                            const SizedBox(height: 10),
                            ClipRRect(
                              borderRadius: BorderRadius.circular(999),
                              child: LinearProgressIndicator(
                                value: metric.$2 is num
                                    ? ((metric.$2 as num) / (metric.$3 as num))
                                          .clamp(0.0, 1.0)
                                          .toDouble()
                                    : 0.0,
                                minHeight: 6,
                                backgroundColor: AppTheme.softOf(context),
                                valueColor: AlwaysStoppedAnimation<Color>(
                                  metric.$4 == Icons.mail_outline_rounded
                                      ? AppTheme.successOf(context)
                                      : AppTheme.primaryOf(context),
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
      ],
    );
  }
}

class _RecentProgress extends ConsumerWidget {
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final value = ref.watch(runsProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SectionHeader(
          title: 'Recent progress',
          trailing: TextButton(
            onPressed: () => context.go('/runs'),
            child: const Text('View all'),
          ),
        ),
        const SizedBox(height: 8),
        value.when(
          loading: () => const LinearProgressIndicator(),
          error: (error, _) => InfoNotice(
            message: 'Progress could not be loaded.',
            action: TextButton(
              onPressed: () => ref.invalidate(runsProvider),
              child: const Text('Try again'),
            ),
          ),
          data: (runs) => runs.isEmpty
              ? InfoNotice(
                  message:
                      'Your searches and application tasks will appear here once you start.',
                  action: TextButton.icon(
                    onPressed: () => context.go('/search'),
                    icon: const Icon(Icons.search_rounded, size: 18),
                    label: const Text('Discover jobs'),
                  ),
                )
              : Card(
                  child: Column(
                    children: [
                      for (final run in runs.take(3))
                        _recentRunTile(context, run),
                    ],
                  ),
                ),
        ),
      ],
    );
  }

  Widget _recentRunTile(BuildContext context, Map<String, dynamic> run) {
    final summaryLine = [
      statusLabel('${run['state'] ?? 'unknown'}'),
      if (run['dry_run'] == true) 'Preview',
      if (runOriginLabel(run).isNotEmpty) runOriginLabel(run),
      if (runOutcomeText(run).isNotEmpty) runOutcomeText(run),
    ].join(' · ');
    final notice = runNotice(run);
    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      leading: Icon(
        runIsQueued(run)
            ? Icons.schedule_rounded
            : runIsRunning(run)
            ? Icons.timelapse_rounded
            : runIsFailed(run)
            ? Icons.error_outline_rounded
            : Icons.task_alt_rounded,
        color: runIsFailed(run)
            ? AppTheme.errorOf(context)
            : AppTheme.primaryOf(context),
      ),
      title: Text(
        runTitle('${run['kind'] ?? ''}'),
        style: Theme.of(context).textTheme.titleMedium,
      ),
      subtitle: notice.isEmpty
          ? Text(summaryLine)
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(summaryLine),
                const SizedBox(height: 8),
                InfoNotice(attention: true, message: notice),
              ],
            ),
      trailing: const ExcludeSemantics(
        child: Icon(Icons.chevron_right_rounded, size: 20),
      ),
      onTap: () =>
          context.push('/runs/${Uri.encodeComponent('${run['run_id']}')}'),
    );
  }
}

class _AutomationCard extends ConsumerStatefulWidget {
  const _AutomationCard(this.data);
  final Map<String, dynamic> data;
  @override
  ConsumerState<_AutomationCard> createState() => _AutomationCardState();
}

class _AutomationCardState extends ConsumerState<_AutomationCard> {
  bool _busy = false;
  Future<void> _toggle(bool allow) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final response = await requireClientFrom(ref)
          .call('autopilot_stop', {'on': !allow});
      if (response.isError) {
        throw ApiException(
          response.error ?? 'The pause setting could not be updated.',
        );
      }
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

  String _friendlyPlatform(Object rawKey) {
    final clean = '$rawKey'.trim().toLowerCase().replaceAll('_', ' ');
    return switch (clean) {
      'linkedin' => 'LinkedIn',
      'linkedin search' => 'LinkedIn search',
      'naukri' => 'Naukri',
      'naukri search' => 'Naukri search',
      'indeed' => 'Indeed',
      _ => clean.isEmpty
          ? 'Site'
          : '${clean[0].toUpperCase()}${clean.substring(1)}',
    };
  }

  @override
  Widget build(BuildContext context) {
    final automation = widget.data['autopilot'] as Map? ?? const {};
    final stopped = automation['stopped'] == true;
    final cooldowns = automation['cooldowns'] as Map? ?? const {};
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Autopilot controls',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            const Text(
              'Pause or resume automatic searches and scheduled applications. Preview mode checks matches without sending anything.',
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              secondary: _busy
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : null,
              title: const Text('Allow automated runs'),
              subtitle: Text(
                _busy
                    ? 'Updating pause setting…'
                    : stopped
                    ? 'STOP is on — scheduled searches and sending are paused.'
                    : 'Scheduled tasks follow your Schedule settings.',
              ),
              value: !stopped,
              onChanged: _busy ? null : _toggle,
            ),
            if (widget.data['real_actions_allowed'] == false)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text(
                  'Real sending is turned off in your profile. You can still run previews without sending anything.',
                ),
              ),
            for (final entry in cooldowns.entries)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: InfoNotice(
                  attention: true,
                  message:
                      'Paused for ${_friendlyPlatform(entry.key)}: ${entry.value}',
                  icon: Icons.schedule_rounded,
                ),
              ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  onPressed: () => context.push('/schedule'),
                  icon: const Icon(Icons.calendar_today_outlined, size: 18),
                  label: const Text('Manage schedule'),
                ),
                TextButton(
                  onPressed: () => context.push(
                    '/tools/autopilot_run',
                    extra: {'dry_run': true},
                  ),
                  child: const Text('Open Full Autopilot'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Accounts extends StatelessWidget {
  const _Accounts(this.data);
  final Map<String, dynamic> data;
  @override
  Widget build(BuildContext context) {
    final sessions = data['login_sessions_saved'] as Map? ?? const {};
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SectionHeader(
          title: 'Job site sign-ins',
          trailing: TextButton(
            onPressed: () => context.go('/settings'),
            child: const Text('Manage'),
          ),
        ),
        const SizedBox(height: 8),
        Card(
          child: Column(
            children: [
              for (final platform in const [
                ('linkedin', 'LinkedIn'),
                ('naukri', 'Naukri'),
                ('indeed', 'Indeed'),
              ])
                ListTile(
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 20,
                    vertical: 4,
                  ),
                  leading: Icon(
                    sessions[platform.$1] == true
                        ? Icons.link_rounded
                        : Icons.link_off_rounded,
                    color: sessions[platform.$1] == true
                        ? AppTheme.successOf(context)
                        : AppTheme.textMutedOf(context),
                  ),
                  title: Text(platform.$2),
                  subtitle: Text(
                    sessions[platform.$1] == true
                        ? 'Signed in — saved on your server'
                        : 'Not signed in — tap to sign in once',
                  ),
                  trailing: const ExcludeSemantics(
                    child: Icon(Icons.chevron_right_rounded, size: 20),
                  ),
                  onTap: () => context.push(
                    '/tools/login_platform',
                    extra: {'platform': platform.$1},
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}
