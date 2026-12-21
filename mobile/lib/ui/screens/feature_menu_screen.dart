import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'tool_run_screen.dart' show requireClientFrom;

/// Stable, user-facing destinations. Opening any entry only navigates to its
/// screen; it never starts an external action.
class FeatureEntry {
  const FeatureEntry(
    this.title,
    this.subtitle,
    this.icon,
    this.route, {
    this.extra = const {},
    this.keywords = '',
    this.lucide = 'layout-grid',
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final String route;
  final Map<String, dynamic> extra;
  final String keywords;

  /// Lucide icon name used by the NextRole Menu tiles.
  final String lucide;

  bool matches(String query) =>
      '$title $subtitle $keywords'.toLowerCase().contains(query);

  void open(BuildContext context) {
    if (const {
      '/',
      '/search',
      '/jobs',
      '/runs',
      '/menu',
      '/settings',
    }.contains(route)) {
      context.go(route);
    } else {
      context.push(route, extra: extra.isEmpty ? null : extra);
    }
  }
}

const fullAutopilot = FeatureEntry(
  'Full Autopilot',
  'Search, match, apply and prepare recruiter emails.',
  Icons.smart_toy_outlined,
  '/tools/autopilot_run',
  extra: {'dry_run': true},
  lucide: 'bot',
  keywords: 'run cycle',
);
const findHrEmails = FeatureEntry(
  'Find HR Emails',
  'Discover recruiters by country, state, city or industry.',
  Icons.person_search_outlined,
  '/tools/find_hr_emails',
  lucide: 'user-search',
);
const sendHrEmails = FeatureEntry(
  'Send HR Emails',
  'Preview or send applications to eligible saved contacts.',
  Icons.forward_to_inbox_outlined,
  '/tools/send_hr_emails',
  extra: {'dry_run': true},
  lucide: 'mail-plus',
);
const resumeAndAts = FeatureEntry(
  'Resume & ATS',
  'Upload or replace your saved PDF, or check job keyword match.',
  Icons.description_outlined,
  '/settings/resume',
  keywords: 'CV score upload keyword',
  lucide: 'file-text',
);
const scheduleFeature = FeatureEntry(
  'Schedule',
  'Set alarms for automatic searches, applications and outreach.',
  Icons.calendar_month_outlined,
  '/schedule',
  lucide: 'calendar-clock',
);
const featureGroups = <String, List<FeatureEntry>>{
  'Job search & applications': [
    fullAutopilot,
    FeatureEntry(
      'Search Jobs',
      'Search across job boards and rank matches.',
      Icons.search_rounded,
      '/search',
      lucide: 'search',
    ),
    FeatureEntry(
      'Saved Jobs & Applications',
      'Review matches, select jobs and track submissions.',
      Icons.work_outline_rounded,
      '/jobs',
      lucide: 'briefcase',
    ),
    FeatureEntry(
      'Apply on LinkedIn',
      'Configure an Easy Apply run.',
      Icons.business_center_outlined,
      '/tools/apply_jobs',
      extra: {'platform': 'linkedin', 'dry_run': true},
      lucide: 'send',
      keywords: 'apply to jobs',
    ),
    FeatureEntry(
      'Apply on Naukri',
      'Configure a Naukri application run.',
      Icons.work_outline_rounded,
      '/tools/apply_jobs',
      extra: {'platform': 'naukri', 'dry_run': true},
      lucide: 'send',
      keywords: 'apply to jobs',
    ),
    FeatureEntry(
      'Apply on Indeed',
      'Configure an Indeed application run.',
      Icons.work_outline_rounded,
      '/tools/apply_jobs',
      extra: {'platform': 'indeed', 'dry_run': true},
      lucide: 'send',
      keywords: 'apply to jobs',
    ),
    FeatureEntry(
      'Company Career Search',
      'Find roles on employer websites.',
      Icons.domain_outlined,
      '/tools/career_scan',
      lucide: 'building-2',
    ),
    FeatureEntry(
      'Company Career Applications',
      'Prepare or submit forms on company career pages.',
      Icons.assignment_outlined,
      '/tools/career_apply',
      extra: {'dry_run': true},
      lucide: 'clipboard-list',
    ),
    FeatureEntry(
      'Hiring Posts',
      'Find matching LinkedIn hiring posts.',
      Icons.feed_outlined,
      '/tools/scan_hiring_posts',
      extra: {'auto_apply': false, 'dry_run': true},
      lucide: 'newspaper',
    ),
    FeatureEntry(
      'Review Pending Actions',
      'Resolve missing answers and uncertain submissions.',
      Icons.fact_check_outlined,
      '/review',
      lucide: 'list-checks',
    ),
  ],
  'HR contacts & email': [
    findHrEmails,
    FeatureEntry(
      'HR Contacts',
      'Browse your saved recruiter directory.',
      Icons.people_outline_rounded,
      '/contacts',
      lucide: 'users',
    ),
    sendHrEmails,
    FeatureEntry(
      'Recruiter Inbox',
      'Review replies and draft responses.',
      Icons.mark_email_unread_outlined,
      '/inbox',
      lucide: 'inbox',
    ),
    FeatureEntry(
      'Find Company Emails',
      'Search for contacts at a company.',
      Icons.alternate_email_rounded,
      '/tools/find_company_emails',
      lucide: 'at-sign',
    ),
    FeatureEntry(
      'Verify Email',
      'Check address and mailbox status.',
      Icons.verified_outlined,
      '/tools/verify_email',
      lucide: 'shield-check',
    ),
    FeatureEntry(
      'Compose Email',
      'Prepare a tailored application email.',
      Icons.edit_note_rounded,
      '/tools/compose_email',
      lucide: 'square-pen',
    ),
    FeatureEntry(
      'Send Individual Email',
      'Configure a single custom email.',
      Icons.mail_outline_rounded,
      '/tools/send_email',
      extra: {'dry_run': true},
      lucide: 'send',
    ),
    FeatureEntry(
      'WhatsApp Bulk Outreach',
      'Manage WhatsApp linking and outreach settings.',
      Icons.chat_bubble_outline_rounded,
      '/whatsapp',
      lucide: 'message-circle',
      keywords: 'whatsapp',
    ),
  ],
  'Resume & profile': [
    resumeAndAts,
    FeatureEntry(
      'AI Memory Vault',
      'Manage saved and pending screening answers reused across forms.',
      Icons.psychology_outlined,
      '/settings/profile',
      keywords: 'qa questions answers memory vault screening',
      lucide: 'brain',
    ),
    FeatureEntry(
      'Candidate Profile',
      'Edit job preferences, experience, saved answers and live permission.',
      Icons.badge_outlined,
      '/settings/profile',
      keywords: 'safety enable live applications salary notice period',
      lucide: 'id-card',
    ),
    FeatureEntry(
      'Sync Naukri Resume',
      'Review the resume sync options.',
      Icons.sync_rounded,
      '/tools/sync_resume',
      extra: {'dry_run': true},
      lucide: 'refresh-cw',
    ),
  ],
  'Automation & results': [
    scheduleFeature,
    FeatureEntry(
      'Run History',
      'See running, queued and completed tasks.',
      Icons.history_rounded,
      '/runs',
      keywords: 'logs progress',
      lucide: 'history',
    ),
    FeatureEntry(
      'Reports',
      'Review application and email activity.',
      Icons.bar_chart_rounded,
      '/report',
      lucide: 'chart-column',
    ),
    FeatureEntry(
      'Autopilot Controls',
      'Open Home to pause or resume automation.',
      Icons.pause_circle_outline_rounded,
      '/',
      keywords: 'stop kill switch',
      lucide: 'circle-pause',
    ),
    FeatureEntry(
      'Server Status',
      'Check backend connectivity and readiness.',
      Icons.monitor_heart_outlined,
      '/status',
      lucide: 'activity',
    ),
  ],
  'Settings & integrations': [
    FeatureEntry(
      'Settings & Linked Accounts',
      'Configure server, Gmail, job-board sessions, AI and Telegram.',
      Icons.settings_outlined,
      '/settings',
      keywords:
          'linkedin naukri indeed gmail notifications api token server address',
      lucide: 'settings',
    ),
    FeatureEntry(
      'Link Accounts',
      'Sign in to LinkedIn, Naukri, or Indeed via browser session.',
      Icons.login_rounded,
      '/tools/login_platform',
      keywords: 'novnc linkedin naukri indeed session cookies login',
      lucide: 'log-in',
    ),
    FeatureEntry(
      'Phone Alerts',
      'Manage push notifications for reviews, OTPs, and completed runs.',
      Icons.notifications_active_outlined,
      '/settings',
      keywords: 'fcm ntfy notifications alerts push test alert',
      lucide: 'bell-ring',
    ),
    FeatureEntry(
      'All Tools',
      'Browse the full server tool catalogue.',
      Icons.grid_view_rounded,
      '/tools',
      lucide: 'layout-grid',
    ),
  ],
};

int get featureCount =>
    featureGroups.values.fold(0, (sum, items) => sum + items.length);

/// Turn automated runs on or off (the hub's STOP switch). The caller refreshes
/// statusProvider after its own mounted check.
Future<void> setAutomatedRuns(WidgetRef ref, bool allow) async {
  final response = await requireClientFrom(ref)
      .call('autopilot_stop', {'on': !allow});
  if (response.isError) {
    throw ApiException(
      response.error ?? 'The pause setting could not be updated.',
    );
  }
}

/// Menu & Memory tab: AI Memory Vault, resume, safety guardrails, every
/// feature grouped into collapsible two-column sections, and appearance.
class FeatureMenuScreen extends ConsumerStatefulWidget {
  const FeatureMenuScreen({super.key});

  @override
  ConsumerState<FeatureMenuScreen> createState() => _FeatureMenuScreenState();
}

class _FeatureMenuScreenState extends ConsumerState<FeatureMenuScreen> {
  final _search = TextEditingController();
  String _query = '';
  String? _openGroup = featureGroups.keys.first;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final configured = ref.watch(clientProvider) != null;
    final sections = <String, List<FeatureEntry>>{
      for (final group in featureGroups.entries)
        group.key: group.value
            .where(
              (item) =>
                  group.key.toLowerCase().contains(_query) ||
                  item.matches(_query),
            )
            .toList(),
    };
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: ContentFrame(
          maxWidth: 720,
          child: ListView(
            padding: nrScreenPadding,
            children: [
              const NrScreenHeader(
                title: 'Menu & Memory',
                subtitle: 'Resume, AI learned answers & safety guardrails',
              ),
              const SizedBox(height: nrBlockGap),
              if (configured) ...[
                const _VaultCard(),
                const SizedBox(height: nrBlockGap),
                const _ResumeCard(),
                const SizedBox(height: nrBlockGap),
                const _GuardrailsCard(),
                const SizedBox(height: nrBlockGap),
              ] else ...[
                InfoNotice(
                  message: 'Connect your server to see your AI Memory Vault, resume and safety guardrails.',
                  action: TextButton(
                    onPressed: () => context.go('/settings'),
                    child: const Text('Connect your server'),
                  ),
                ),
                const SizedBox(height: nrBlockGap),
              ],
              NrSectionTitle(
                'All Features & Tools',
                trailing: NrBadge(
                  '$featureCount tools',
                  fontSize: 10.5,
                  background: AppTheme.primarySoftOf(context),
                  foreground: AppTheme.primaryTextOf(context),
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _search,
                style: nrText(context, size: 13),
                decoration: nrInputDecoration(
                  context,
                  hintText: 'Search any tool (Naukri, verify, WhatsApp...)',
                  fillColor: AppTheme.surfaceOf(context),
                  suffixIcon: _query.isEmpty
                      ? null
                      : IconButton(
                          tooltip: 'Clear feature search',
                          icon: const Icon(Icons.clear_rounded, size: 18),
                          onPressed: () {
                            _search.clear();
                            setState(() => _query = '');
                          },
                        ),
                ),
                onChanged: (value) =>
                    setState(() => _query = value.trim().toLowerCase()),
              ),
              if (sections.values.every((items) => items.isEmpty)) ...[
                const SizedBox(height: 10),
                const InfoNotice(
                  message: 'No matching features. Try another keyword or clear the search.',
                ),
              ],
              for (final section in sections.entries)
                if (section.value.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  _FeatureGroup(
                    title: section.key,
                    items: section.value,
                    open: _query.isNotEmpty || _openGroup == section.key,
                    onToggle: () => setState(
                      () => _openGroup = _openGroup == section.key
                          ? null
                          : section.key,
                    ),
                  ),
                ],
              const SizedBox(height: nrBlockGap),
              const _AppearanceCard(),
            ],
          ),
        ),
      ),
    );
  }
}

class _FeatureGroup extends StatelessWidget {
  const _FeatureGroup({
    required this.title,
    required this.items,
    required this.open,
    required this.onToggle,
  });

  final String title;
  final List<FeatureEntry> items;
  final bool open;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) => NrCard(
    key: ValueKey('feature-group:$title'),
    padding: EdgeInsets.zero,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          button: true,
          expanded: open,
          child: InkWell(
            onTap: onToggle,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              child: Row(
                children: [
                  Expanded(
                    child: Row(
                      children: [
                        Flexible(
                          child: Text(
                            title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: nrText(
                              context,
                              size: 12.5,
                              weight: FontWeight.w800,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        NrBadge(
                          '${items.length}',
                          fontSize: 10,
                          padding: const EdgeInsets.symmetric(
                            horizontal: 6,
                            vertical: 2,
                          ),
                          background: AppTheme.softOf(context),
                          foreground: AppTheme.textMutedOf(context),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  LucideIcon(
                    open ? 'chevron-up' : 'chevron-down',
                    size: 16,
                    color: AppTheme.textMutedOf(context),
                  ),
                ],
              ),
            ),
          ),
        ),
        if (open)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final columns =
                    constraints.maxWidth < 260 ||
                        MediaQuery.textScalerOf(context).scale(11) > 17
                    ? 1
                    : 2;
                final width =
                    (constraints.maxWidth - 6 * (columns - 1)) / columns;
                return Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final item in items)
                      SizedBox(width: width, child: _FeatureTile(item)),
                  ],
                );
              },
            ),
          ),
      ],
    ),
  );
}

class _FeatureTile extends StatelessWidget {
  const _FeatureTile(this.item);
  final FeatureEntry item;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: item.subtitle,
    child: Material(
      key: ValueKey('feature:${item.title}'),
      color: AppTheme.softOf(context),
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => item.open(context),
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: Row(
              children: [
                NrIconTile(
                  item.lucide,
                  size: 28,
                  iconSize: 14,
                  radius: 8,
                  background: AppTheme.surfaceOf(context),
                  foreground: AppTheme.primaryDeepOf(context),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    item.title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(
                      context,
                      size: 11,
                      weight: FontWeight.w700,
                      height: 1.25,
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

class _VaultCard extends ConsumerWidget {
  const _VaultCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final vault = ref.watch(memoryVaultProvider);
    final answers = vault.value ?? const [];
    final muted = AppTheme.textMutedOf(context);
    return NrCard(
      key: const ValueKey('menu-vault'),
      onTap: () => context.push('/settings/profile'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              NrIconTile(
                'brain',
                background: AppTheme.lavenderSoftOf(context),
                foreground: AppTheme.lavenderOf(context),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'AI Memory Vault',
                      style: nrText(
                        context,
                        size: 13.5,
                        weight: FontWeight.w800,
                      ),
                    ),
                    Text(
                      'Answered once · reused automatically',
                      style: nrText(context, size: 10.5, color: muted),
                    ),
                  ],
                ),
              ),
              if (vault.hasValue)
                NrBadge(
                  '${answers.length} saved',
                  fontSize: 10.5,
                  background: AppTheme.lavenderSoftOf(context),
                  foreground: AppTheme.lavenderOf(context),
                ),
            ],
          ),
          const SizedBox(height: 10),
          if (vault.isLoading && !vault.hasValue)
            const LinearProgressIndicator(minHeight: 2)
          else if (vault.hasError)
            NrSoftRow(
              onTap: () => ref.invalidate(memoryVaultProvider),
              trailing: Text(
                'Retry',
                style: nrText(
                  context,
                  size: 11,
                  weight: FontWeight.w700,
                  color: AppTheme.primaryTextOf(context),
                ),
              ),
              child: Text(
                'Saved answers could not be loaded.',
                style: nrText(context, size: 12, color: muted),
              ),
            )
          else if (answers.isEmpty)
            NrSoftRow(
              child: Text(
                'No saved answers yet. Answers you give once in Review are kept here and reused.',
                style: nrText(context, size: 12, color: muted),
              ),
            )
          else
            for (final (i, a) in answers.take(2).indexed) ...[
              if (i > 0) const SizedBox(height: 6),
              NrSoftRow(
                key: ValueKey('vault-answer:${a['id']}'),
                trailing: (a['seen'] as num? ?? 0) > 0
                    ? Text(
                        'Seen ${a['seen']}×',
                        style: nrText(
                          context,
                          size: 10,
                          weight: FontWeight.w700,
                          color: AppTheme.successOf(context),
                        ),
                      )
                    : null,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${a['question'] ?? ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: 11,
                        weight: FontWeight.w600,
                        color: muted,
                      ),
                    ),
                    Text(
                      '${a['answer'] ?? ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: 12.5,
                        weight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
            ],
        ],
      ),
    );
  }
}

class _ResumeCard extends ConsumerWidget {
  const _ResumeCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider);
    final resume = (status.value?['resume'] as Map? ?? const {})
        .cast<String, dynamic>();
    final exists = resume['exists'] == true;
    final name =
        '${resume['original_filename'] ?? resume['attachment_name'] ?? ''}'
            .trim();
    final skills = (resume['skills'] as List?)?.length;
    final muted = AppTheme.textMutedOf(context);
    final subtitle = status.isLoading && !status.hasValue
        ? 'Loading…'
        : status.hasError
        ? 'Resume details could not be loaded'
        : !exists
        ? 'No resume on the server yet'
        : null;
    return NrCard(
      key: const ValueKey('menu-resume'),
      onTap: () => context.go('/settings/resume'),
      child: Row(
        children: [
          NrIconTile(
            'file-text',
            size: 40,
            iconSize: 20,
            background: AppTheme.primarySoftOf(context),
            foreground: AppTheme.primaryDeepOf(context),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  exists && name.isNotEmpty ? name : 'Resume & ATS',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(context, size: 13.5, weight: FontWeight.w700),
                ),
                if (subtitle != null)
                  Text(subtitle, style: nrText(context, size: 11, color: muted))
                else
                  Text.rich(
                    TextSpan(
                      text: 'Active resume',
                      children: [
                        if (skills != null) ...[
                          const TextSpan(text: ' · Skills found: '),
                          TextSpan(
                            text: '$skills',
                            style: TextStyle(
                              fontWeight: FontWeight.w700,
                              color: AppTheme.successOf(context),
                            ),
                          ),
                        ],
                      ],
                    ),
                    style: nrText(context, size: 11, color: muted),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          exists
              ? NrSoftButton(
                  key: const ValueKey('menu-sync-naukri'),
                  label: 'Sync Naukri',
                  fontSize: 11,
                  onPressed: () => context.push(
                    '/tools/sync_resume',
                    extra: const {'dry_run': true},
                  ),
                )
              : NrSoftButton(
                  label: 'Upload',
                  fontSize: 11,
                  onPressed: () => context.go('/settings/resume'),
                ),
        ],
      ),
    );
  }
}

class _GuardrailsCard extends ConsumerStatefulWidget {
  const _GuardrailsCard();
  @override
  ConsumerState<_GuardrailsCard> createState() => _GuardrailsCardState();
}

class _GuardrailsCardState extends ConsumerState<_GuardrailsCard> {
  bool _busy = false;

  Future<void> _toggle(bool allow) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await setAutomatedRuns(ref, allow);
      if (mounted) ref.invalidate(statusProvider);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _row(
    String title,
    String subtitle,
    Widget trailing, {
    VoidCallback? onTap,
  }) => InkWell(
    borderRadius: BorderRadius.circular(12),
    onTap: onTap,
    child: Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: nrText(context, size: 12.5, weight: FontWeight.w700),
              ),
              Text(
                subtitle,
                style: nrText(
                  context,
                  size: 10.5,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(width: 8),
        // Bounded so a long value (e.g. an irregular send window) clips
        // instead of overflowing the row.
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 170),
          child: trailing,
        ),
      ],
    ),
  );

  Widget _chip(String text) => NrBadge(
    text,
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    radius: 8,
    background: AppTheme.softOf(context),
    foreground: AppTheme.textSecondaryOf(context),
  );

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(statusProvider).value;
    final profile = ref.watch(profileProvider).value;
    final stopped = (status?['autopilot'] as Map?)?['stopped'] == true;
    final window = _shortWindow('${status?['send_window'] ?? ''}');
    final blocklist = (profile?['autopilot'] as Map?)?['company_blocklist'];
    final blocked = blocklist is List
        ? '${blocklist.length} blocked'
        : 'Default';
    return NrCard(
      key: const ValueKey('menu-guardrails'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrSectionTitle('Safety Guardrails', size: 13.5),
          const SizedBox(height: 12),
          _row(
            'Automated runs',
            stopped
                ? 'STOP is on · searches and sends are paused'
                : 'Turn off to pause every scheduled search & send',
            _busy || status == null
                ? const SizedBox(
                    width: 44,
                    height: 25,
                    child: Center(
                      child: SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                    ),
                  )
                : NrSwitch(
                    key: const ValueKey('menu-automation-toggle'),
                    value: !stopped,
                    semanticLabel: 'Allow automated runs',
                    onChanged: _toggle,
                  ),
          ),
          const SizedBox(height: 12),
          _row(
            'Send window',
            'Live sends only go out in this window',
            _chip(window.isEmpty ? '—' : window),
            onTap: () => context.push('/settings/profile'),
          ),
          const SizedBox(height: 12),
          _row(
            'Company blocklist',
            'Never apply to these employers',
            _chip(profile == null ? '—' : blocked),
            onTap: () => context.push('/settings/profile'),
          ),
        ],
      ),
    );
  }
}

/// '09:00-18:00, every day (autopilot...)' -> '09:00-18:00'.
String _shortWindow(String raw) {
  // "09:00-18:00, mon,tue,wed (...)": hours, then the day list after ", ".
  final text = raw.split(' (').first;
  final cut = text.indexOf(',');
  final hours = (cut < 0 ? text : text.substring(0, cut)).trim();
  final days = cut < 0 ? '' : text.substring(cut + 1).trim();
  final h = hours == 'any time' ? 'Any time' : hours;
  return days.isEmpty || days == 'every day' ? h : '$h · ${_dayRanges(days)}';
}

/// "mon,tue,wed,thu,fri" -> "mon-fri"; days the hub does not name stay as is.
String _dayRanges(String days) {
  const order = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
  final names = days.split(',').map((d) => d.trim()).toList();
  final idx = names.map(order.indexOf).toList();
  if (idx.any((i) => i < 0)) return days;
  final runs = <String>[];
  var start = 0;
  for (var i = 1; i <= idx.length; i++) {
    if (i < idx.length && idx[i] == idx[i - 1] + 1) continue;
    final len = i - start;
    runs.add(
      len >= 3
          ? '${names[start]}-${names[i - 1]}'
          : names.sublist(start, i).join(','),
    );
    start = i;
  }
  return runs.join(',');
}

class _AppearanceCard extends ConsumerWidget {
  const _AppearanceCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mode = ref.watch(themeModeProvider);
    return NrCard(
      key: const ValueKey('menu-appearance'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrSectionTitle(
            'Appearance',
            size: 13.5,
            trailing: Text(
              'Saved on this phone',
              style: nrText(
                context,
                size: 10.5,
                color: AppTheme.textMutedOf(context),
              ),
            ),
          ),
          const SizedBox(height: 10),
          NrSegmented<ThemeMode>(
            key: const ValueKey('theme-mode-toggle'),
            selected: mode == ThemeMode.dark ? ThemeMode.dark : ThemeMode.light,
            onChanged: (m) => ref.read(themeModeProvider.notifier).setMode(m),
            segments: const [
              NrSegment(
                ThemeMode.light,
                'Light',
                icon: 'sun',
                key: ValueKey('theme:light'),
              ),
              NrSegment(
                ThemeMode.dark,
                'Dark',
                icon: 'moon',
                key: ValueKey('theme:dark'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
