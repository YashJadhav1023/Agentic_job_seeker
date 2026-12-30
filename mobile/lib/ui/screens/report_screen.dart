import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/queue_banner.dart';
import 'runs_screen.dart' show NrActivityBars;

int _n(dynamic v) => v is num ? v.round() : 0;

TextStyle _small(BuildContext context) =>
    nrText(context, size: 13, color: AppTheme.textMutedOf(context));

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
            Row(
              crossAxisAlignment: CrossAxisAlignment.baseline,
              textBaseline: TextBaseline.alphabetic,
              children: [
                Text(
                  '$percent%',
                  style: nrText(
                    context,
                    size: 40,
                    weight: FontWeight.w800,
                    height: 1.1,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(child: Text('98% target', style: _small(context))),
              ],
            ),
            const SizedBox(height: 10),
            NrProgressBar(value: ratio, colors: [AppTheme.primaryOf(context)]),
            const SizedBox(height: 10),
            Text(
              '$confirmed of $total jobs confirmed without a prompt for help',
              style: nrText(context, size: 15),
            ),
            const SizedBox(height: 12),
            NrGroup(
              children: [
                NrDisclosure(
                  title: 'What happened to the rest',
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  children: [
                    for (final (label, value) in [
                      ('Blocked', _n(data['blocked'])),
                      ('Needs review', _n(data['review'])),
                      ('Not confirmed', _n(data['unconfirmed'])),
                      ('You helped', _n(data['assisted'])),
                      ('Unknown', _n(data['unknown'])),
                      if (breakdown.isEmpty) ('Other', _n(data['other'])),
                      ...breakdown,
                    ])
                      _Line(label, value),
                    const SizedBox(height: 10),
                    Text(
                      'AI answers recorded for ${_n(data['model_answered'])} of $total jobs. '
                      '${activity.isEmpty ? (_n(data['model_answered']) < total ? 'Other AI activity was not recorded.' : '') : activity.join(' · ')}',
                      style: _small(context),
                    ),
                  ],
                ),
              ],
            ),
          ] else ...[
            Text(
              'No completed live attempts in the last 7 days.',
              style: nrText(
                context,
                size: 15,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            Text('98% target', style: _small(context)),
          ],
          const SizedBox(height: 8),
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
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: MergeSemantics(
      child: Row(
        children: [
          Expanded(
            child: Text(
              label,
              style: nrText(
                context,
                size: 14,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
          const SizedBox(width: 12),
          Text(
            '$value',
            style: nrText(context, size: 14, weight: FontWeight.w700),
          ),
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
            child: Column(
              children: [
                for (final s in stages)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Column(
                      children: [
                        _Line('${s['label'] ?? ''}', _n(s['count'])),
                        NrProgressBar(
                          value: (_n(s['count']) / maxCount).clamp(0.0, 1.0),
                          colors: [AppTheme.primaryOf(context)],
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        if (portals.isNotEmpty)
          NrSection(
            title: 'By job site',
            child: NrGroup(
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
                            style: nrText(
                              context,
                              size: 16,
                              weight: FontWeight.w800,
                            ),
                          ),
                  ),
              ],
            ),
          ),
        if (bands.isNotEmpty)
          NrSection(
            title: 'By match',
            child: NrGroup(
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
    final funnelAsync = ref.watch(funnelProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Progress report'),
        actions: [
          IconButton(
            tooltip: 'Refresh tracker report',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () {
              ref.invalidate(trackerProvider);
              ref.invalidate(funnelProvider);
            },
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: rep,
          onRetry: () => ref.invalidate(trackerProvider),
          data: (r) => RefreshIndicator(
            onRefresh: () async {
              ref.invalidate(funnelProvider);
              await ref.refresh(trackerProvider.future).then<void>((_) {});
            },
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrPagePadding(context),
              children: _content(context, r, funnelAsync.value),
            ),
          ),
        ),
      ),
    );
  }

  List<Widget> _content(
    BuildContext context,
    Map<String, dynamic> r,
    Map<String, dynamic>? funnel,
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
      _TodayField(
        figures: [
          (_n(r['applications_today']), 'applied today', null),
          (_n(r['emails_sent_today']), 'emails today', null),
        ],
      ),
      if (week.isNotEmpty)
        NrSection(
          title: 'Last 7 days',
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
              _FigureRow(icon, label, _n(totals[key])),
          ],
        ),
      ),
      if (waiting.isNotEmpty)
        NrSection(
          title: 'Best jobs still waiting',
          actionLabel: 'Open Jobs',
          onAction: () => context.go('/jobs'),
          child: Column(
            children: [
              for (final j in waiting)
                NrListRow(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  leading: NrMonogram('${j['company'] ?? ''}'),
                  title: '${j['title']}',
                  subtitle: '${j['company']}',
                  trailing: Text(
                    '${_n(j['score'])}%',
                    semanticsLabel: '${_n(j['score'])}% match',
                    style: nrText(
                      context,
                      size: 16,
                      weight: FontWeight.w800,
                      color: AppTheme.primaryTextOf(context),
                    ),
                  ),
                ),
            ],
          ),
        ),
      if (funnel != null) FunnelCard(funnel),
      if (r['automation_7d'] is Map)
        AutomationProgress((r['automation_7d'] as Map).cast<String, dynamic>()),
      if (jobs.isNotEmpty)
        NrSection(
          title: 'Jobs by stage',
          child: NrGroup(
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
            children: [
              for (final e in apps.entries)
                _FigureRow(null, friendlyPlatformName(e.key), _n(e.value)),
            ],
          ),
        ),
      NrSection(
        title: 'Recent emails',
        child: emails.isEmpty
            ? Text('No emails sent yet.', style: _small(context))
            : Column(
                children: [
                  for (final m in emails)
                    NrListRow(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      title: '${m['to_email']}',
                      subtitle: '${m['subject']}',
                      subtitleMaxLines: 1,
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

/// Today's figures on the cobalt field that opens a report.
class _TodayField extends StatelessWidget {
  const _TodayField({required this.figures});
  final List<(int, String, String? detail)> figures;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.fromLTRB(20, 20, 12, 20),
    decoration: BoxDecoration(
      color: AppTheme.primary,
      borderRadius: BorderRadius.circular(AppTheme.radiusField),
    ),
    child: LayoutBuilder(
      builder: (context, box) {
        // Large text gets fewer figures per line instead of squeezed ones.
        final room = box.maxWidth / MediaQuery.textScalerOf(context).scale(96);
        final columns = room.floor().clamp(1, figures.length);
        return Wrap(
          runSpacing: 16,
          children: [
            for (final (value, label, detail) in figures)
              SizedBox(
                width: box.maxWidth / columns,
                child: Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: NrStatFigure(
                    value: value,
                    label: label,
                    detail: detail,
                    size: figures.length > 2 ? 36 : 48,
                    color: Colors.white,
                    labelColor: Colors.white,
                  ),
                ),
              ),
          ],
        );
      },
    ),
  );
}

class _FigureRow extends StatelessWidget {
  const _FigureRow(this.icon, this.label, this.value);
  final String? icon;
  final String label;
  final int value;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: NrListRow(
      icon: icon,
      title: label,
      trailing: Text(
        '$value',
        style: nrText(context, size: 17, weight: FontWeight.w800),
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
      appBar: AppBar(
        title: const Text('System status'),
        actions: [
          IconButton(
            tooltip: 'Refresh system status',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(statusProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: st,
          onRetry: () => ref.invalidate(statusProvider),
          data: (s) => RefreshIndicator(
            onRefresh: () => ref.refresh(statusProvider.future),
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrPagePadding(context),
              children: _content(context, s),
            ),
          ),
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
            ? '${resume['original_filename'] ?? 'resume.pdf'} · ${bytes >= 1024 ? '${(bytes / 1024).round()} KB' : '$bytes B'}'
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
        '${creds['gmail_user'] ?? ''}',
        fix: settings,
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
              ? 'Linked'
              : optional
              ? 'Not linked (optional)'
              : 'Not linked',
          fix: link(id),
          optional: optional,
        ),
      _Check(
        'AI for reading posts',
        llm['ready'] == true,
        llm['ready'] == true
            ? [
                '${llm['provider'] ?? ''}'.trim(),
                '${llm['model'] ?? ''}'.trim(),
              ].where((part) => part.isNotEmpty).join(' · ')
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
        'Stop switch',
        ap['stopped'] != true,
        ap['stopped'] == true ? 'On: everything is stopped' : 'Off',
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
    final fine = checks.where((c) => c.ok).toList();
    final slots = _n(runs['max_parallel']);
    String? of(Object? cap) => cap is num ? 'of ${_n(cap)}' : null;
    return [
      Text(
        problems.isEmpty
            ? 'Everything needed is working'
            : problems.length == 1
            ? '1 thing needs fixing'
            : '${problems.length} things need fixing',
        style: nrText(context, size: 28, weight: FontWeight.w800, height: 1.2),
      ),
      const SizedBox(height: 16),
      _TodayField(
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
      const SizedBox(height: 12),
      const QueueBanner(),
      for (final (title, group) in [
        ('Needs fixing', problems),
        ('Could be better', options),
        ('Working', fine),
      ])
        if (group.isNotEmpty)
          NrSection(
            title: title,
            child: NrGroup(children: group),
          ),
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
  });
  final String label;
  final bool ok;
  final String detail;
  final VoidCallback? fix;
  final bool optional;

  @override
  Widget build(BuildContext context) => NrListRow(
    leading: LucideIcon(
      ok ? 'circle-check' : (optional ? 'info' : 'circle-alert'),
      size: 22,
      color: ok
          ? AppTheme.successOf(context)
          : optional
          ? AppTheme.textMutedOf(context)
          : AppTheme.errorOf(context),
    ),
    title: label,
    subtitle: detail,
    subtitleMaxLines: 6,
    trailing: !ok && fix != null
        ? NrButton(
            label: 'Fix',
            kind: NrButtonKind.tonal,
            height: 48,
            expand: false,
            onPressed: fix,
          )
        : null,
  );
}
