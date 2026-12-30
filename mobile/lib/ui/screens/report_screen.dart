import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/queue_banner.dart';

Widget _card(Widget child) => Builder(
      builder: (context) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(16),
        decoration: AppTheme.cardDecoration(context, radius: 20),
        child: child,
      ),
    );

Widget _title(String t) => Builder(
      builder: (context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(
          t,
          style: TextStyle(
            fontWeight: FontWeight.w800,
            fontSize: 14.5,
            color: AppTheme.textOf(context),
          ),
        ),
      ),
    );

int _n(dynamic v) => v is num ? v.round() : 0;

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
        ('failed', 'failed'), ('closed', 'closed'), ('retryable', 'retryable'),
        ('cancelled', 'cancelled'), ('already_applied', 'already applied'),
      ])
        if (_n(other[key]) > 0) '${_n(other[key])} $label',
    ];
    final activity = [
      for (final (key, label) in [
        ('model_no_answer', 'tried without a usable answer'), ('model_unused', 'available but unused'),
        ('model_unavailable', 'unavailable'), ('model_unknown', 'activity unknown'),
      ])
        if (_n(data[key]) > 0) '${_n(data[key])} $label',
    ];
    final confirmed = _n(data['hands_free']).clamp(0, total < 0 ? 0 : total);
    final ratio = total > 0 ? confirmed / total : 0.0;
    final percent = (ratio * 1000).floor() / 10;
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _title('Hands-free applications'),
      Text(
        total > 0 ? '$percent%  ·  98% target' : '98% target',
        style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: AppTheme.primaryOf(context)),
      ),
      const SizedBox(height: 8),
      if (total > 0) ...[
        LinearProgressIndicator(value: ratio, color: AppTheme.primaryOf(context), backgroundColor: AppTheme.borderOf(context)),
        const SizedBox(height: 8),
        Text('$confirmed of $total jobs confirmed without a prompt for help',
            style: TextStyle(color: AppTheme.textOf(context))),
        const SizedBox(height: 6),
        Text(
          '${_n(data['blocked'])} blocked  ·  ${_n(data['review'])} need review  ·  ${_n(data['unconfirmed'])} unconfirmed\n'
          '${_n(data['assisted'])} assisted  ·  ${_n(data['unknown'])} unknown'
          '${breakdown.isEmpty ? '  ·  ${_n(data['other'])} other' : '\n${breakdown.join('  ·  ')}'}',
          style: TextStyle(color: AppTheme.textSecondaryOf(context), height: 1.55),
        ),
        const SizedBox(height: 6),
        Text('AI answers recorded for ${_n(data['model_answered'])} of $total jobs. '
            '${activity.isEmpty ? (_n(data['model_answered']) < total ? 'Other AI activity was not recorded.' : '') : activity.join(' · ')}',
            style: TextStyle(color: AppTheme.textSecondaryOf(context))),
      ] else
        Text('No completed live attempts in the last 7 days.', style: TextStyle(color: AppTheme.textSecondaryOf(context))),
      const SizedBox(height: 6),
      Text('Counts vacancies whose first live attempt was in the last 7 days. Previews and repeat attempts are excluded.',
          style: TextStyle(fontSize: 12, color: AppTheme.textMutedOf(context))),
    ]));
  }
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
    final bands = (data['by_fit'] as List? ?? const [])
        .whereType<Map>()
        .toList(growable: false);
    final maxCount = stages.fold<int>(
      1,
      (m, s) => _n(s['count']) > m ? _n(s['count']) : m,
    );
    return _card(
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _title('Application funnel'),
          for (final s in stages) ...[
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                children: [
                  SizedBox(
                    width: 112,
                    child: Text(
                      '${s['label'] ?? ''}',
                      style: TextStyle(
                        fontSize: 12.5,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                  Expanded(
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: LinearProgressIndicator(
                        minHeight: 8,
                        value: (_n(s['count']) / maxCount).clamp(0.0, 1.0),
                        color: AppTheme.primaryOf(context),
                        backgroundColor: AppTheme.borderOf(context),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  SizedBox(
                    width: 44,
                    child: Text(
                      '${_n(s['count'])}',
                      textAlign: TextAlign.right,
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 12.5,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (portals.isNotEmpty) ...[
            const Divider(height: 20),
            _title('By portal / ATS'),
            for (final p in portals.take(10))
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${p['label'] ?? p['portal'] ?? ''}',
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 13,
                            ),
                          ),
                          Text(
                            '${_n(p['applied'])} applied · ${_n(p['unconfirmed'])} unconfirmed · ${_n(p['blocked'])} blocked (of ${_n(p['attempted'])})',
                            style: TextStyle(
                              fontSize: 11.5,
                              color: AppTheme.textSecondaryOf(context),
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (p['copilot_recommended'] == true)
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 8,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          color: AppTheme.warnOf(context).withValues(alpha: 0.14),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(
                          'Use Copilot',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: AppTheme.warnOf(context),
                          ),
                        ),
                      )
                    else
                      Text(
                        '${p['apply_pct'] ?? 0}%',
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 12.5,
                          color: AppTheme.successOf(context),
                        ),
                      ),
                  ],
                ),
              ),
          ],
          if (bands.isNotEmpty) ...[
            const Divider(height: 20),
            _title('By fit score'),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                for (final b in bands)
                  _CountChip(
                    '${b['label'] ?? b['band']} · ${_n(b['applied'])} applied',
                    _n(b['jobs']),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// Progress report: totals, the last seven days, jobs by stage, best jobs still waiting, recent emails.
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
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () {
              ref.invalidate(trackerProvider);
              ref.invalidate(funnelProvider);
            },
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: rep,
          onRetry: () => ref.invalidate(trackerProvider),
          data: (r) {
          final totals = ((r['totals'] as Map?) ?? const {}).cast<String, dynamic>();
          final week = ((r['last_7_days'] as List?) ?? const []).cast<Map<String, dynamic>>();
          final jobs = ((r['jobs_by_status'] as Map?) ?? const {}).cast<String, dynamic>();
          final apps = ((r['applications_by_platform'] as Map?) ?? const {}).cast<String, dynamic>();
          final waiting = ((r['top_waiting_jobs'] as List?) ?? const []).cast<Map<String, dynamic>>();
          final emails = ((r['recent_emails'] as List?) ?? const []).cast<Map<String, dynamic>>();
          final maxDay = week.fold<int>(1, (m, d) => [m, _n(d['emails']), _n(d['applications'])].reduce((a, b) => a > b ? a : b));
          return RefreshIndicator(
            onRefresh: () async {
              ref.invalidate(funnelProvider);
              await ref.refresh(trackerProvider.future).then<void>((_) {});
            },
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (funnelAsync.hasValue)
                  FunnelCard(funnelAsync.value!),
                _card(_StatGrid(children: [
                  _Stat('Emails sent', _n(totals['emails_sent']), AppTheme.textSecondaryOf(context)),
                  _Stat('Applications', _n(totals['applications']), AppTheme.successOf(context)),
                  _Stat('Jobs found', _n(totals['jobs_found']), AppTheme.primaryOf(context)),
                  _Stat('HR contacts', _n(totals['hr_contacts']), AppTheme.warnOf(context)),
                ])),
                _card(_StatGrid(children: [
                  _Stat('Emails today', _n(r['emails_sent_today']), AppTheme.textSecondaryOf(context)),
                  _Stat('Applied today', _n(r['applications_today']), AppTheme.successOf(context)),
                  _Stat('Send failures', _n(totals['emails_failed']), AppTheme.errorOf(context)),
                ])),
                if (r['automation_7d'] is Map)
                  AutomationProgress((r['automation_7d'] as Map).cast<String, dynamic>()),
                _card(
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      _title('Last 7 days'),
                      Semantics(
                        container: true,
                        excludeSemantics: true,
                        label:
                            'Last 7 days chart. Emails total: ${week.fold<int>(0, (sum, d) => sum + _n(d['emails']))}. Applications total: ${week.fold<int>(0, (sum, d) => sum + _n(d['applications']))}.',
                        child: SizedBox(
                          height: 110,
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              for (final d in week)
                                Expanded(
                                  child: Column(
                                    mainAxisAlignment: MainAxisAlignment.end,
                                    children: [
                                      Row(
                                        mainAxisAlignment: MainAxisAlignment.center,
                                        crossAxisAlignment: CrossAxisAlignment.end,
                                        children: [
                                          _Bar(_n(d['emails']) / maxDay, AppTheme.primaryOf(context)),
                                          const SizedBox(width: 3),
                                          _Bar(_n(d['applications']) / maxDay, AppTheme.successOf(context)),
                                        ],
                                      ),
                                      const SizedBox(height: 4),
                                      Builder(
                                        builder: (_) {
                                          final dayStr = '${d['day'] ?? ''}';
                                          final shortDay = dayStr.length > 8
                                              ? dayStr.substring(8)
                                              : dayStr;
                                          return Text(
                                            shortDay,
                                            style: TextStyle(fontSize: 10.5, color: AppTheme.textMutedOf(context)),
                                          );
                                        },
                                      ),
                                    ],
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 6),
                      Row(
                        children: [
                          ExcludeSemantics(
                            child: Icon(Icons.square_rounded, size: 10, color: AppTheme.primaryOf(context)),
                          ),
                          const SizedBox(width: 4),
                          Text('emails', style: TextStyle(fontSize: 11.5, color: AppTheme.textSecondaryOf(context))),
                          const SizedBox(width: 12),
                          ExcludeSemantics(
                            child: Icon(Icons.square_rounded, size: 10, color: AppTheme.successOf(context)),
                          ),
                          SizedBox(width: 4),
                          Text('applications', style: TextStyle(fontSize: 11.5, color: AppTheme.textSecondaryOf(context))),
                        ],
                      ),
                    ],
                  ),
                ),
                if (jobs.isNotEmpty || apps.isNotEmpty)
                  _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    _title('Jobs by stage'),
                    Wrap(spacing: 8, runSpacing: 6, children: [
                      for (final e in jobs.entries) _CountChip(statusLabel(e.key), _n(e.value)),
                    ]),
                    if (apps.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      _title('Applied by platform'),
                      Wrap(spacing: 8, runSpacing: 6, children: [for (final e in apps.entries) _CountChip(e.key, _n(e.value))]),
                    ],
                  ])),
                if (waiting.isNotEmpty)
                  _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    _title('Best jobs still waiting'),
                    for (final j in waiting)
                      ListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        title: Text('${j['title']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text('${j['company']}'),
                        trailing: Text('${_n(j['score'])}', style: const TextStyle(fontWeight: FontWeight.w800)),
                      ),
                    TextButton(onPressed: () => context.go('/jobs'), child: const Text('Open Jobs')),
                  ])),
                _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  _title('Recent emails'),
                  if (emails.isEmpty) Text('No emails sent yet.', style: TextStyle(color: AppTheme.textSecondaryOf(context))),
                  for (final m in emails)
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text('${m['to_email']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                      subtitle: Text('${m['subject']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                      trailing: StatusChip('${m['result']}'.startsWith('sent') ? 'sent' : 'failed', isMini: true),
                    ),
                ])),
              ],
            ),
          );
        },
        ),
      ),
    );
  }
}

/// Reflow totals on small screens instead of squeezing four large values into a row.
class _StatGrid extends StatelessWidget {
  const _StatGrid({required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final minimum = MediaQuery.textScalerOf(context).scale(100);
      final columns = constraints.maxWidth >= minimum * children.length
          ? children.length
          : constraints.maxWidth >= minimum * 2 && children.length.isEven ? 2 : 1;
      return Wrap(
        runSpacing: 12,
        children: [
          for (final child in children)
            SizedBox(width: constraints.maxWidth / columns, child: child),
        ],
      );
    },
  );
}

class _Stat extends StatelessWidget {
  const _Stat(this.label, this.value, this.color);
  final String label;
  final int value;
  final Color color;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(horizontal: 3),
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: color.withValues(alpha: .07),
            borderRadius: BorderRadius.circular(13),
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 3),
            child: Column(children: [
              Text('$value', style: TextStyle(fontSize: 23, fontWeight: FontWeight.w800, color: color)),
              const SizedBox(height: 2),
              Text(label, textAlign: TextAlign.center, style: TextStyle(fontSize: 11.5, color: AppTheme.textSecondaryOf(context))),
            ]),
          ),
        ),
      );
}

class _Bar extends StatelessWidget {
  const _Bar(this.fraction, this.color);
  final double fraction;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
        width: 9,
        height: 4 + 72 * fraction.clamp(0.0, 1.0),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(3)),
      );
}

class _CountChip extends StatelessWidget {
  const _CountChip(this.label, this.count);
  final String label;
  final int count;

  @override
  Widget build(BuildContext context) => Chip(
        visualDensity: VisualDensity.compact,
        label: Text('$label  $count'),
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
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () => ref.invalidate(statusProvider),
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<Map<String, dynamic>>(
          value: st,
          onRetry: () => ref.invalidate(statusProvider),
          data: (s) {
          final creds = ((s['credentials'] as Map?) ?? const {}).cast<String, dynamic>();
          final sessions = ((s['login_sessions_saved'] as Map?) ?? const {}).cast<String, dynamic>();
          final resume = ((s['resume'] as Map?) ?? const {}).cast<String, dynamic>();
          final llm = ((s['llm'] as Map?) ?? const {}).cast<String, dynamic>();
          final ap = ((s['autopilot'] as Map?) ?? const {}).cast<String, dynamic>();
          final today = ((s['today'] as Map?) ?? const {}).cast<String, dynamic>();
          final caps = ((today['caps'] as Map?) ?? const {}).cast<String, dynamic>();
          final missing = ((s['missing_profile_fields'] as List?) ?? const []).cast<String>();
          final runs = ((s['runs'] as Map?) ?? const {}).cast<String, dynamic>();
          final cool = ((ap['cooldowns'] as Map?) ?? const {}).cast<String, dynamic>();
          final rows = <_Check>[
            _Check('Resume', resume['exists'] == true,
                resume['exists'] == true
                    ? '${resume['original_filename'] ?? 'resume.pdf'} · ${_n(resume['bytes']) >= 1024 ? '${(_n(resume['bytes']) / 1024).round()} KB' : '${_n(resume['bytes'])} B'}'
                    : 'Upload it in Settings',
                resume['exists'] == true ? null : () => context.go('/settings')),
            _Check('Profile', missing.isEmpty, missing.isEmpty ? 'Complete' : 'Missing: ${missing.join(', ')}', missing.isEmpty ? null : () => context.go('/settings')),
            _Check('Gmail (sending)', creds['gmail_app_password'] == true, '${creds['gmail_user'] ?? ''}',
                creds['gmail_app_password'] == true ? null : () => context.go('/settings')),
            _Check('LinkedIn session', sessions['linkedin'] == true, sessions['linkedin'] == true ? 'Linked' : 'Not linked',
                () => context.push('/tools/login_platform', extra: {'platform': 'linkedin'})),
            _Check('Naukri session', sessions['naukri'] == true, sessions['naukri'] == true ? 'Linked' : 'Not linked',
                () => context.push('/tools/login_platform', extra: {'platform': 'naukri'})),
            _Check('Indeed session', sessions['indeed'] == true, sessions['indeed'] == true ? 'Linked' : 'Not linked (optional)',
                () => context.push('/tools/login_platform', extra: {'platform': 'indeed'}),
                optional: true),
            _Check(
                'AI post analysis',
                llm['ready'] == true,
                llm['ready'] == true
                    ? [
                        '${llm['provider'] ?? ''}'.trim(),
                        '${llm['model'] ?? ''}'.trim(),
                      ].where((part) => part.isNotEmpty).join(' · ')
                    : '${llm['reason'] ?? 'off'}',
                llm['ready'] == true ? null : () => context.go('/settings'),
                optional: true),
            _Check('Live actions', s['real_actions_allowed'] == true,
                s['real_actions_allowed'] == true ? 'Allowed (emails and applications are real)' : '${s['real_actions_blocked_reason'] ?? 'blocked'}',
                s['real_actions_allowed'] == true ? null : () => context.go('/settings'), optional: true),
            _Check('Browser for job sites', s['chromium_installed'] == true, s['chromium_installed'] == true ? 'Installed' : 'Missing on the server', null),
            _Check('Automatic sending pause (STOP)', ap['stopped'] != true, ap['stopped'] == true ? 'ON: everything is stopped' : 'Off', null),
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
                null),
          ];
          return RefreshIndicator(
            onRefresh: () => ref.refresh(statusProvider.future),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                const QueueBanner(),
                _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  _title('Today'),
                  Row(children: [
                    _Stat(caps['applications'] == null ? 'Applications' : 'Applications (cap\u00a0${_n(caps['applications'])})', _n(today['applications']), AppTheme.successOf(context)),
                    _Stat('Emails (cap\u00a0${_n(caps['emails'])})', _n(today['emails_sent']), AppTheme.textSecondaryOf(context)),
                    _Stat(
                      _n(runs['max_parallel']) > 0
                          ? 'Running now (max\u00a0${_n(runs['max_parallel'])})'
                          : 'Running now',
                      ((runs['running'] as List?) ?? const []).length,
                      AppTheme.primaryOf(context),
                    ),
                  ]),
                ])),
                _card(Column(children: [for (final c in rows) c])),
              ],
            ),
          );
        },
        ),
      ),
    );
  }
}

class _Check extends StatelessWidget {
  const _Check(this.label, this.ok, this.detail, this.fix, {this.optional = false});
  final String label;
  final bool ok;
  final String detail;
  final VoidCallback? fix;
  final bool optional;

  @override
  Widget build(BuildContext context) {
    final color = ok
        ? AppTheme.successOf(context)
        : (optional ? AppTheme.warnOf(context) : AppTheme.errorOf(context));
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      leading: Icon(ok ? Icons.check_circle_rounded : (optional ? Icons.info_rounded : Icons.error_rounded), color: color),
      title: Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
      subtitle: Text(detail),
      trailing: !ok && fix != null ? TextButton(onPressed: fix, child: const Text('Fix')) : null,
    );
  }
}
