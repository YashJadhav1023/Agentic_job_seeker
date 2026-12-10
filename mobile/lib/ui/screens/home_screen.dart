import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/queue_banner.dart';
import 'runs_screen.dart'
    show
        runIsFailed,
        runIsRunning,
        runIsQueued,
        runTitle,
        runOriginLabel,
        runOutcomeText;
import 'tool_run_screen.dart' show requireClientFrom;

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});
  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with WidgetsBindingObserver {
  Timer? _timer;
  bool _foreground = true;
  bool _visible = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 6), (_) {
      if (!mounted || !_foreground || !_visible) return;
      final value = ref.read(runsProvider);
      if (!value.isLoading &&
          (value.value?.any((run) => runIsRunning(run) || runIsQueued(run)) ??
              false)) {
        ref.invalidate(runsProvider);
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _foreground = state == AppLifecycleState.resumed;

  @override
  void dispose() {
    _timer?.cancel();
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
    _visible = TickerMode.valuesOf(context).enabled;
    final configured = ref.watch(clientProvider) != null;
    final status = ref.watch(statusProvider);
    return Scaffold(
      appBar: AppBar(
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: AppTheme.primaryContainer,
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.north_east_rounded,
                color: AppTheme.primaryLight,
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
                    message: 'Connect your server, add your resume and build a job search around your experience.',
                    action: FilledButton.icon(
                      onPressed: () => context.go('/settings'),
                      icon: const Icon(Icons.link_rounded),
                      label: const Text('Connect your account'),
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
                      const SizedBox(height: 24),
                      const _WorkspaceActions(),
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
      padding: const EdgeInsets.all(26),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(26),
        gradient: const LinearGradient(
          colors: [AppTheme.heroGradientStart, AppTheme.card],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        border: Border.all(color: AppTheme.primary.withValues(alpha: 0.5)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            candidate.isEmpty
                ? 'YOUR JOB SEARCH, WITH DIRECTION'
                : 'WELCOME BACK, ${candidate.toUpperCase()}',
            style: const TextStyle(
              color: AppTheme.primaryLight,
              fontSize: 11,
              letterSpacing: 1.5,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 16),
          Text(
            'Make your next\nmove a good one.',
            style: Theme.of(context).textTheme.displaySmall,
          ),
          const SizedBox(height: 16),
          Text(
            keywords.isEmpty
                ? 'Turn your experience into a focused search. Start with the roles that matter to you.'
                : 'Looking for ${keywords.join(', ')}.',
            style: Theme.of(context).textTheme.bodyLarge,
          ),
          if (locations.isNotEmpty) ...[
            const SizedBox(height: 10),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(
                  Icons.place_outlined,
                  size: 18,
                  color: AppTheme.textSecondary,
                ),
                const SizedBox(width: 6),
                Expanded(child: Text(locations)),
              ],
            ),
          ],
          const SizedBox(height: 24),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              FilledButton.icon(
                onPressed: () => context.go('/search'),
                icon: const Icon(Icons.search_rounded),
                label: const Text('Discover jobs'),
              ),
              TextButton.icon(
                onPressed: () => context.go('/jobs'),
                icon: const Icon(Icons.arrow_forward_rounded, size: 18),
                label: const Text('My applications'),
              ),
            ],
          ),
        ],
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
            'Add your resume so matches and applications reflect your experience.',
            '/settings',
            Icons.upload_file_rounded,
          )
        : !profileReady
        ? (
            'Make your profile application-ready',
            'Review your contact details, experience and saved answers.',
            '/settings/profile',
            Icons.person_outline_rounded,
          )
        : (
            'Give your next application a thoughtful review',
            'Check the role, your resume and any questions that need an answer.',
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
              style: Theme.of(context).textTheme.bodySmall
                  ?.copyWith(letterSpacing: 1.2, color: AppTheme.primaryLight),
            ),
            const SizedBox(height: 12),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(icon, color: AppTheme.primaryLight, size: 24),
                const SizedBox(width: 14),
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
            const SizedBox(height: 12),
            TextButton.icon(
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
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Icon(
                              metric.$4,
                              color: AppTheme.primaryLight,
                              size: 22,
                            ),
                            const SizedBox(height: 14),
                            Text(
                              metric.$2 is num ? '${metric.$2}' : '—',
                              style: Theme.of(context).textTheme.headlineMedium,
                            ),
                            const SizedBox(height: 4),
                            Text(
                              metric.$1,
                              style: Theme.of(context).textTheme.bodyMedium,
                            ),
                            if (metric.$3 is num)
                              Text(
                                'Daily limit: ${metric.$3}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                          ],
                        ),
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
              ? const InfoNotice(
                  message: 'Your searches and application tasks will appear here when you start.',
                )
              : Card(
                  child: Column(
                    children: [
                      for (final run in runs.take(3))
                        ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 20,
                            vertical: 8,
                          ),
                          leading: Icon(
                            runIsQueued(run)
                                ? Icons.schedule_rounded
                                : runIsRunning(run)
                                ? Icons.timelapse_rounded
                                : runIsFailed(run)
                                ? Icons.error_outline_rounded
                                : Icons.task_alt_rounded,
                            color: runIsFailed(run)
                                ? AppTheme.error
                                : AppTheme.primaryLight,
                          ),
                          title: Text(
                            runTitle('${run['kind'] ?? ''}'),
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          subtitle: Text(
                            [
                              statusLabel('${run['state'] ?? 'unknown'}'),
                              if (run['dry_run'] == true) 'Preview',
                              if (runOriginLabel(run).isNotEmpty)
                                runOriginLabel(run),
                              if (runOutcomeText(run).isNotEmpty)
                                runOutcomeText(run),
                            ].join(' · '),
                          ),
                          trailing: const Icon(
                            Icons.chevron_right_rounded,
                            size: 20,
                          ),
                          onTap: () => context.push(
                            '/runs/${Uri.encodeComponent('${run['run_id']}')}',
                          ),
                        ),
                    ],
                  ),
                ),
        ),
      ],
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
              'A search that fits your routine',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            const Text(
              'Choose when searches run, review activity and control application automation.',
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Allow automated runs'),
              subtitle: Text(
                stopped ? 'The pause switch is on.' : 'Use Schedule to see when your configured tasks will run.',
              ),
              value: !stopped,
              onChanged: _busy ? null : _toggle,
            ),
            if (widget.data['real_actions_allowed'] == false)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text(
                  'Live actions are currently unavailable. You can still prepare previews.',
                ),
              ),
            for (final entry in cooldowns.entries)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: InfoNotice(
                  attention: true,
                  message: '${entry.key}: ${entry.value}',
                  icon: Icons.schedule_rounded,
                ),
              ),
            const SizedBox(height: 14),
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
                  child: const Text('Prepare a run'),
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
          title: 'Your connections',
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
                    color: AppTheme.primaryLight,
                  ),
                  title: Text(platform.$2),
                  subtitle: Text(
                    sessions[platform.$1] == true
                        ? 'Session saved · checked when used'
                        : 'Connect to use platform applications',
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded, size: 20),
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

class _WorkspaceActions extends StatelessWidget {
  const _WorkspaceActions();
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const SectionHeader(title: 'Your workspace'),
      const SizedBox(height: 8),
      Card(
        child: Column(
          children: [
            for (final item in const [
              (
                'Recruiter inbox',
                'Review replies and prepare your next message',
                '/inbox',
                Icons.mark_email_unread_outlined,
              ),
              (
                'Review pending actions',
                'Missing answers and uncertain submissions',
                '/review',
                Icons.fact_check_outlined,
              ),
              (
                'Recruiter contacts',
                'Your saved contacts and outreach tools',
                '/contacts',
                Icons.people_outline_rounded,
              ),
              (
                'WhatsApp alerts',
                'Manage alerts from your server',
                '/whatsapp',
                Icons.chat_bubble_outline_rounded,
              ),
              (
                'All tools',
                'Search, prepare applications and manage outreach',
                '/tools',
                Icons.grid_view_rounded,
              ),
              (
                'Server status',
                'Check connectivity and service details',
                '/status',
                Icons.monitor_heart_outlined,
              ),
            ])
              ListTile(
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 20,
                  vertical: 6,
                ),
                leading: Icon(item.$4, color: AppTheme.textSecondary),
                title: Text(item.$1),
                subtitle: Text(item.$2),
                trailing: const Icon(Icons.chevron_right_rounded, size: 20),
                onTap: () => context.push(item.$3),
              ),
          ],
        ),
      ),
    ],
  );
}
