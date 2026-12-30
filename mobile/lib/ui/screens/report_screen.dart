import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/match_ring.dart' show MatchPercent;
import '../widgets/nextrole.dart';
import '../widgets/queue_banner.dart';
import 'runs_screen.dart' show NrActivityBars;

int _n(dynamic v) => v is num ? v.round() : 0;

TextStyle _small(BuildContext context) =>
    nrType(context, NrType.small, color: AppTheme.textSecondaryOf(context));

/// Counts reflect live attempts only. A legacy or empty report must never imply success.
class AutomationProgress extends StatelessWidget {
  const AutomationProgress(this.data, {super.key});

  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final total = _n(data['jobs']);
    final other = data['other_by_state'] as Map? ?? const {};
    final breakdown = [
      for (final (key, label) in [
        ('failed', 'Failed'),
        ('closed', 'Job closed'),
        ('retryable', 'To retry'),
        ('cancelled', 'Cancelled'),
        ('already_applied', 'Applied earlier'),
      ])
        if (_n(other[key]) > 0) (label, _n(other[key])),
    ];
    final activity = [
      for (final (key, label) in [
        ('model_no_answer', 'tried without a usable answer'),
        ('model_unused', 'available but unused'),
        ('model_unavailable', 'unavailable'),
        ('model_unknown', 'activity unknown'),
      ])
        if (_n(data[key]) > 0) '${_n(data[key])} $label',
    ];
    final confirmed = _n(data['hands_free']).clamp(0, total < 0 ? 0 : total);
    final ratio = total > 0 ? confirmed / total : 0.0;
    final percent = (ratio * 1000).floor() / 10;
    return NrSection(
      title: 'Done without your help',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (total > 0) ...[
            NrCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Wrap(
                    spacing: s8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text('$percent%', style: nrType(context, NrType.title)),
                      Text('98% target', style: _small(context)),
                    ],
                  ),
                  const SizedBox(height: s8),
                  NrProgressBar(value: ratio),
                  const SizedBox(height: s8),
                  Text(
                    '$confirmed of $total jobs confirmed without a prompt for help',
                    style: nrType(context, NrType.text),
                  ),
                ],
              ),
            ),
            const SizedBox(height: nrBlockGap),
            NrGroup(
              children: [
                NrDisclosure(
                  title: 'What happened to the rest',
                  childrenPadding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
                  children: [
                    for (final (label, value) in [
                      ('Blocked', _n(data['blocked'])),
                      ('Need you', _n(data['review'])),
                      ('Not confirmed', _n(data['unconfirmed'])),
                      ('You helped', _n(data['assisted'])),
                      ('Unknown', _n(data['unknown'])),
                      if (breakdown.isEmpty) ('Other', _n(data['other'])),
                      ...breakdown,
                    ])
                      _Line(label, value),
                    const SizedBox(height: s8),
                    Text(
                      'AI answers recorded for ${_n(data['model_answered'])} of $total jobs. '
                      '${activity.isEmpty ? (_n(data['model_answered']) < total ? 'Other AI activity was not recorded.' : '') : activity.join(', ')}',
                      style: _small(context),
                    ),
                  ],
                ),
              ],
            ),
          ] else ...[
            NrCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'No completed live attempts in the last 7 days.',
                    style: nrType(context, NrType.text),
                  ),
                  Text('98% target', style: _small(context)),
                ],
              ),
            ),
          ],
          const SizedBox(height: s8),
          Text(
            'Jobs first tried for real in the last 7 days. Practice runs and repeat attempts are not counted.',
            style: _small(context),
          ),
        ],
      ),
    );
  }
}

/// A label with its number on the right.
class _Line extends StatelessWidget {
  const _Line(this.label, this.value);
  final String label;
  final int value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: s4),
    child: MergeSemantics(
      child: Row(
        children: [
          Expanded(child: Text(label, style: _small(context))),
          const SizedBox(width: s16),
          Text('$value', style: nrType(context, NrType.small, strong: true)),
        ],
      ),
    ),
  );
}

/// Zero-PII application funnel: stages, portal/ATS breakdown, and fit-band stats.
class FunnelCard extends StatelessWidget {
  const FunnelCard(this.data, {super.key});
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final stages = (data['stages'] as List? ?? const [])
        .whereType<Map>()
        .toList(growable: false);
    final portals = (data['by_portal'] as List? ?? const [])
        .whereType<Map>()
        .toList(growable: false);
    final bands = (data['by_fit'] as List? ?? const []).whereType<Map>().toList(
      growable: false,
    );
    final maxCount = stages.fold<int>(
      1,
      (m, s) => _n(s['count']) > m ? _n(s['count']) : m,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (stages.isNotEmpty)
          NrSection(
            title: 'From found to reply',
            child: NrCard(
              child: Column(
                spacing: s8,
                children: [
                  for (final s in stages)
                    Column(
                      children: [
                        _Line('${s['label'] ?? ''}', _n(s['count'])),
                        NrProgressBar(
                          value: (_n(s['count']) / maxCount).clamp(0.0, 1.0),
                        ),
                      ],
                    ),
                ],
              ),
            ),
          ),
        if (portals.isNotEmpty)
          NrSection(
            title: 'By job site',
            child: NrGroup(
              dividerIndent: s16,
              children: [
                for (final p in portals.take(10))
                  NrListRow(
                    title: '${p['label'] ?? p['portal'] ?? ''}',
                    subtitle:
                        '${_n(p['applied'])} of ${_n(p['attempted'])} applied, ${_n(p['unconfirmed'])} not confirmed, ${_n(p['blocked'])} blocked',
                    trailing: p['copilot_recommended'] == true
                        ? const NrStatusPill(
                            'Use Copilot',
                            tone: NrTone.needsYou,
                          )
                        : Text(
                            '${p['apply_pct'] ?? 0}%',
                            style: nrType(context, NrType.text, strong: true),
                          ),
                  ),
              ],
            ),
          ),
        if (bands.isNotEmpty)
          NrSection(
            title: 'By match',
            child: NrGroup(
              dividerIndent: s16,
              children: [
                for (final b in bands)
                  NrListRow(
                    title: '${b['label'] ?? b['band']}',
                    subtitle: '${_n(b['applied'])} applied',
                    value: _jobs(_n(b['jobs'])),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}

String _jobs(int n) => '$n ${n == 1 ? 'job' : 'jobs'}';

/// Progress report: today, the last seven days, totals, jobs by stage, best jobs still waiting, recent emails.
class ReportScreen extends ConsumerWidget {
  const ReportScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rep = ref.watch(trackerProvider);
    final funnel = ref.watch(funnelProvider);
    return Scaffold(
      body: NrPage(
        maxWidth: 960,
        header: NrHeader(
          title: 'Reports',
          actions: [
            NrIconButton(
              icon: 'refresh-cw',
              tooltip: 'Refresh tracker report',
              onPressed: () {
                ref.invalidate(trackerProvider);
                ref.invalidate(funnelProvider);
              },
            ),
          ],
        ),
        onRefresh: () async {
          ref.invalidate(funnelProvider);
          try {
            await ref.refresh(trackerProvider.future).then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: rep.when(
          skipLoadingOnRefresh: true,
          loading: () => const [
            NrSkeleton(height: 192, radius: AppTheme.radiusObject),
            SizedBox(height: nrBlockGap),
            NrSkeletonList(rows: 5, padding: EdgeInsets.zero),
          ],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(trackerProvider),
            ),
          ],
          data: (r) => _content(
            context,
            r,
            funnel.value,
            funnel.hasError
                ? () => ref.invalidate(funnelProvider)
                : null,
          ),
        ),
      ),
    );
  }

  List<Widget> _content(
    BuildContext context,
    Map<String, dynamic> r,
    Map<String, dynamic>? funnel,
    VoidCallback? retryFunnel,
  ) {
    Map<String, dynamic> map(String key) =>
        ((r[key] as Map?) ?? const {}).cast<String, dynamic>();
    List<Map<String, dynamic>> rows(String key) =>
        ((r[key] as List?) ?? const []).cast<Map<String, dynamic>>();
    final totals = map('totals');
    final week = rows('last_7_days');
    final jobs = map('jobs_by_status');
    final apps = map('applications_by_platform');
    final waiting = rows('top_waiting_jobs');
    final emails = rows('recent_emails');
    const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    return [
      if (week.isNotEmpty)
        NrSection(
          title: 'Last 7 days',
          child: NrCard(
            child: NrActivityBars(
              days: [
                for (final d in week)
                  (
                    label: switch (nrParseDate(d['day'])) {
                      final DateTime at => names[at.weekday - 1],
                      _ => '${d['day'] ?? ''}',
                    },
                    applied: _n(d['applications']),
                    emails: _n(d['emails']),
                    today: nrDay(d['day']) == 'Today',
                  ),
              ],
            ),
          ),
        ),
      const SizedBox(height: nrBlockGap),
      _TodayCard(
        figures: [
          (_n(r['applications_today']), 'applied today', null),
          (_n(r['emails_sent_today']), 'emails today', null),
        ],
      ),
      NrSection(
        title: 'All time',
        child: NrGroup(
          children: [
            for (final (icon, label, key) in [
              ('search', 'Jobs found', 'jobs_found'),
              ('briefcase', 'Applications', 'applications'),
              ('mail', 'Emails sent', 'emails_sent'),
              ('users', 'HR contacts', 'hr_contacts'),
              ('circle-alert', 'Emails that failed', 'emails_failed'),
            ])
              _FigureRow(
                icon,
                label,
                _n(totals[key]),
                failed: key == 'emails_failed',
              ),
          ],
        ),
      ),
      if (waiting.isNotEmpty)
        NrSection(
          title: 'Best jobs still waiting',
          actionLabel: 'Open Jobs',
          onAction: () => context.go('/jobs'),
          child: NrGroup(
            children: [
              for (final j in waiting)
                NrListRow(
                  leading: NrMonogram('${j['company'] ?? ''}'),
                  title: '${j['title']}',
                  subtitle: '${j['company']}',
                  trailing: MatchPercent(score: _n(j['score'])),
                ),
            ],
          ),
        ),
      if (funnel != null)
        FunnelCard(funnel)
      else if (retryFunnel != null) ...[
        const SizedBox(height: nrBlockGap),
        NrPartError(
          'The steps from found to reply could not be loaded.',
          onRetry: retryFunnel,
        ),
      ],
      if (r['automation_7d'] is Map)
        AutomationProgress((r['automation_7d'] as Map).cast<String, dynamic>()),
      if (jobs.isNotEmpty)
        NrSection(
          title: 'Jobs by stage',
          child: NrGroup(
            dividerIndent: s16,
            children: [
              for (final e in jobs.entries)
                _FigureRow(null, statusLabel(e.key), _n(e.value)),
            ],
          ),
        ),
      if (apps.isNotEmpty)
        NrSection(
          title: 'Applied by job site',
          child: NrGroup(
            dividerIndent: s16,
            children: [
              for (final e in apps.entries)
                _FigureRow(null, friendlyPlatformName(e.key), _n(e.value)),
            ],
          ),
        ),
      NrSection(
        title: 'Recent emails',
        child: emails.isEmpty
            ? NrCard(
                child: Text(
                  'No emails sent yet.',
                  style: nrType(context, NrType.text),
                ),
              )
            : NrGroup(
                dividerIndent: s16,
                children: [
                  for (final m in emails)
                    NrListRow(
                      title: '${m['to_email']}',
                      subtitle: '${m['subject']}',
                      trailing: '${m['result']}'.startsWith('sent')
                          ? const NrStatusPill('Sent', tone: NrTone.success)
                          : const NrStatusPill('Failed', tone: NrTone.danger),
                    ),
                ],
              ),
      ),
    ];
  }
}

/// Today's figures side by side; large text gets fewer of them per line.
class _TodayCard extends StatelessWidget {
  const _TodayCard({required this.figures});
  final List<(int, String, String? detail)> figures;

  @override
  Widget build(BuildContext context) => NrCard(
    child: LayoutBuilder(
      builder: (context, box) {
        final room = box.maxWidth / MediaQuery.textScalerOf(context).scale(96);
        final columns = room.floor().clamp(1, figures.length);
        return Wrap(
          runSpacing: s16,
          children: [
            for (final (value, label, detail) in figures)
              SizedBox(
                width: box.maxWidth / columns,
                child: NrStatFigure(value: value, label: label, detail: detail),
              ),
          ],
        );
      },
    ),
  );
}

class _FigureRow extends StatelessWidget {
  const _FigureRow(this.icon, this.label, this.value, {this.failed = false});
  final String? icon;
  final String label;
  final int value;

  /// A number above zero is then red: something did not go out.
  final bool failed;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: NrListRow(
      icon: icon,
      minHeight: 56,
      title: label,
      trailing: Text(
        '$value',
        style: nrType(
          context,
          NrType.text,
          strong: true,
          color: failed && value > 0 ? AppTheme.errorOf(context) : null,
        ),
      ),
    ),
  );
}

/// Readiness checks with a fix button for each problem.
class StatusScreen extends ConsumerWidget {
  const StatusScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final st = ref.watch(statusProvider);
    return Scaffold(
      body: NrPage(
        maxWidth: 960,
        header: NrHeader(
          title: 'Server status',
          actions: [
            NrIconButton(
              icon: 'refresh-cw',
              tooltip: 'Refresh system status',
              onPressed: () => ref.invalidate(statusProvider),
            ),
          ],
        ),
        onRefresh: () async {
          try {
            await ref.refresh(statusProvider.future).then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: st.when(
          skipLoadingOnRefresh: true,
          loading: () => const [
            NrSkeletonList(rows: 6, padding: EdgeInsets.zero),
          ],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(statusProvider),
            ),
          ],
          data: (s) => _content(context, s),
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, Map<String, dynamic> s) {
    Map<String, dynamic> map(Object? value) =>
        ((value as Map?) ?? const {}).cast<String, dynamic>();
    final creds = map(s['credentials']);
    final sessions = map(s['login_sessions_saved']);
    final resume = map(s['resume']);
    final llm = map(s['llm']);
    final ap = map(s['autopilot']);
    final today = map(s['today']);
    final caps = map(today['caps']);
    final missing = ((s['missing_profile_fields'] as List?) ?? const [])
        .cast<String>();
    final runs = map(s['runs']);
    final cool = map(ap['cooldowns']);
    void settings() => context.go('/settings');
    VoidCallback link(String platform) =>
        () => context.push(
          '/tools/login_platform',
          extra: {'platform': platform},
        );
    final bytes = _n(resume['bytes']);
    final checks = <_Check>[
      _Check(
        'Resume',
        resume['exists'] == true,
        resume['exists'] == true
            ? '${resume['original_filename'] ?? 'resume.pdf'}, ${bytes >= 1024 ? '${(bytes / 1024).round()} KB' : '$bytes B'}'
            : 'Upload it in Settings',
        fix: settings,
      ),
      _Check(
        'Profile',
        missing.isEmpty,
        missing.isEmpty ? 'Complete' : 'Missing: ${missing.join(', ')}',
        fix: settings,
      ),
      _Check(
        'Gmail for sending',
        creds['gmail_app_password'] == true,
        creds['gmail_app_password'] == true
            ? 'Linked, ${creds['gmail_user'] ?? ''}'
            : 'Not linked',
        fix: settings,
        // The server saved a password; it did not try it just now.
        proven: false,
      ),
      for (final (id, name, optional) in [
        ('linkedin', 'LinkedIn', false),
        ('naukri', 'Naukri', false),
        ('indeed', 'Indeed', true),
      ])
        _Check(
          '$name sign-in',
          sessions[id] == true,
          sessions[id] == true
              ? 'Saved, not checked yet'
              : optional
              ? 'Not signed in (optional)'
              : 'Not signed in',
          fix: link(id),
          optional: optional,
          proven: false,
        ),
      _Check(
        'AI for reading posts',
        llm['ready'] == true,
        llm['ready'] == true
            ? [
                '${llm['provider'] ?? ''}'.trim(),
                '${llm['model'] ?? ''}'.trim(),
              ].where((part) => part.isNotEmpty).join(', ')
            : '${llm['reason'] ?? 'off'}',
        fix: settings,
        optional: true,
      ),
      _Check(
        'Sending for real',
        s['real_actions_allowed'] == true,
        s['real_actions_allowed'] == true
            ? 'Allowed. Emails and applications are real.'
            : '${s['real_actions_blocked_reason'] ?? 'blocked'}',
        fix: settings,
        optional: true,
      ),
      _Check(
        'Browser for job sites',
        s['chromium_installed'] == true,
        s['chromium_installed'] == true ? 'Installed' : 'Missing on the server',
      ),
      _Check(
        'Automatic mode',
        ap['stopped'] != true,
        ap['stopped'] == true
            ? 'Off. Everything is stopped. Turn it back on from Home.'
            : 'On',
      ),
      _Check(
        'Job site wait timers',
        cool.isEmpty,
        cool.isEmpty
            ? 'None'
            : cool.entries
                  .map((e) {
                    final msg = friendlyCooldownMessage(e.key, e.value);
                    return isStandaloneCooldownMessage(msg)
                        ? msg
                        : '${friendlyPlatformName(e.key)}: $msg';
                  })
                  .join('; '),
      ),
    ];
    final problems = checks.where((c) => !c.ok && !c.optional).toList();
    final options = checks.where((c) => !c.ok && c.optional).toList();
    final unproven = checks.where((c) => c.ok && !c.proven).toList();
    final fine = checks.where((c) => c.ok && c.proven).toList();
    final slots = _n(runs['max_parallel']);
    String? of(Object? cap) => cap is num ? 'of ${_n(cap)}' : null;
    return [
      Text(
        problems.length > 1
            ? '${problems.length} things need fixing'
            : problems.length == 1
            ? '1 thing needs fixing'
            : unproven.isEmpty
            ? 'Everything needed is working'
            : 'Nothing needs fixing',
        style: nrType(context, NrType.display),
      ),
      if (problems.isEmpty && unproven.isNotEmpty)
        Text(
          'Saved sign-ins were not checked just now.',
          style: _small(context),
        ),
      if (problems.isNotEmpty)
        NrSection(
          title: 'Needs fixing',
          child: NrGroup(children: problems),
        ),
      const SizedBox(height: nrBlockGap),
      _TodayCard(
        figures: [
          (
            _n(today['applications']),
            'applied today',
            of(caps['applications']),
          ),
          (_n(today['emails_sent']), 'emails today', of(caps['emails'])),
          (
            ((runs['running'] as List?) ?? const []).length,
            'running now',
            slots > 0 ? 'of $slots' : null,
          ),
        ],
      ),
      const QueueBanner(),
      for (final (title, group) in [
        ('Could be better', options),
        ('Saved, not checked yet', unproven),
      ])
        if (group.isNotEmpty)
          NrSection(
            title: title,
            child: NrGroup(children: group),
          ),
      if (fine.isNotEmpty) ...[
        const SizedBox(height: nrBlockGap),
        NrGroup(
          children: [
            NrDisclosure(
              key: const ValueKey('status-working'),
              icon: 'circle-check',
              title: '${fine.length} of ${checks.length} working',
              children: fine,
            ),
          ],
        ),
      ],
    ];
  }
}

class _Check extends StatelessWidget {
  const _Check(
    this.label,
    this.ok,
    this.detail, {
    this.fix,
    this.optional = false,
    this.proven = true,
  });
  final String label;
  final bool ok;
  final String detail;
  final VoidCallback? fix;
  final bool optional;

  /// False when the server only knows that something was saved.
  final bool proven;

  @override
  Widget build(BuildContext context) => NrListRow(
    icon: ok
        ? (proven ? 'circle-check' : 'info')
        : optional
        ? 'info'
        : 'circle-alert',
    tint: ok || optional ? NrTint.neutral : NrTint.failed,
    title: label,
    subtitle: detail,
    trailing: !ok && fix != null
        ? NrButton(
            label: 'Fix',
            kind: NrButtonKind.tonal,
            expand: false,
            onPressed: fix,
          )
        : null,
  );
}
