import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';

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
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final String route;
  final Map<String, dynamic> extra;
  final String keywords;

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
);
const findHrEmails = FeatureEntry(
  'Find HR Emails',
  'Discover recruiters by country, state, city or industry.',
  Icons.person_search_outlined,
  '/tools/find_hr_emails',
);
const sendHrEmails = FeatureEntry(
  'Send HR Emails',
  'Preview or send applications to eligible saved contacts.',
  Icons.forward_to_inbox_outlined,
  '/tools/send_hr_emails',
  extra: {'dry_run': true},
);
const resumeAndAts = FeatureEntry(
  'Resume & ATS',
  'Upload or replace your saved PDF, or check job keyword match.',
  Icons.description_outlined,
  '/settings/resume',
  keywords: 'CV score upload keyword',
);
const scheduleFeature = FeatureEntry(
  'Schedule',
  'Set alarms for automatic searches, applications and outreach.',
  Icons.calendar_month_outlined,
  '/schedule',
);
const featureGroups = <String, List<FeatureEntry>>{
  'Job search & applications': [
    fullAutopilot,
    FeatureEntry(
      'Search Jobs',
      'Search across job boards and rank matches.',
      Icons.search_rounded,
      '/search',
    ),
    FeatureEntry(
      'Saved Jobs & Applications',
      'Review matches, select jobs and track submissions.',
      Icons.work_outline_rounded,
      '/jobs',
    ),
    FeatureEntry(
      'Apply on LinkedIn',
      'Configure an Easy Apply run.',
      Icons.business_center_outlined,
      '/tools/apply_jobs',
      extra: {'platform': 'linkedin', 'dry_run': true},
    ),
    FeatureEntry(
      'Apply on Naukri',
      'Configure a Naukri application run.',
      Icons.work_outline_rounded,
      '/tools/apply_jobs',
      extra: {'platform': 'naukri', 'dry_run': true},
    ),
    FeatureEntry(
      'Apply on Indeed',
      'Configure an Indeed application run.',
      Icons.work_outline_rounded,
      '/tools/apply_jobs',
      extra: {'platform': 'indeed', 'dry_run': true},
    ),
    FeatureEntry(
      'Company Career Search',
      'Find roles on employer websites.',
      Icons.domain_outlined,
      '/tools/career_scan',
    ),
    FeatureEntry(
      'Company Career Applications',
      'Prepare or submit forms on company career pages.',
      Icons.assignment_outlined,
      '/tools/career_apply',
      extra: {'dry_run': true},
    ),
    FeatureEntry(
      'Hiring Posts',
      'Find matching LinkedIn hiring posts.',
      Icons.feed_outlined,
      '/tools/scan_hiring_posts',
      extra: {'auto_apply': false, 'dry_run': true},
    ),
    FeatureEntry(
      'Review Pending Actions',
      'Resolve missing answers and uncertain submissions.',
      Icons.fact_check_outlined,
      '/review',
    ),
  ],
  'HR contacts & email': [
    findHrEmails,
    FeatureEntry(
      'HR Contacts',
      'Browse your saved recruiter directory.',
      Icons.people_outline_rounded,
      '/contacts',
    ),
    sendHrEmails,
    FeatureEntry(
      'Recruiter Inbox',
      'Review replies and draft responses.',
      Icons.mark_email_unread_outlined,
      '/inbox',
    ),
    FeatureEntry(
      'Find Company Emails',
      'Search for contacts at a company.',
      Icons.alternate_email_rounded,
      '/tools/find_company_emails',
    ),
    FeatureEntry(
      'Verify Email',
      'Check address and mailbox status.',
      Icons.verified_outlined,
      '/tools/verify_email',
    ),
    FeatureEntry(
      'Compose Email',
      'Prepare a tailored application email.',
      Icons.edit_note_rounded,
      '/tools/compose_email',
    ),
    FeatureEntry(
      'Send Individual Email',
      'Configure a single custom email.',
      Icons.mail_outline_rounded,
      '/tools/send_email',
      extra: {'dry_run': true},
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
    ),
    FeatureEntry(
      'Candidate Profile',
      'Edit job preferences, experience, saved answers and live permission.',
      Icons.badge_outlined,
      '/settings/profile',
      keywords: 'safety enable live applications salary notice period',
    ),
    FeatureEntry(
      'Sync Naukri Resume',
      'Review the resume sync options.',
      Icons.sync_rounded,
      '/tools/sync_resume',
      extra: {'dry_run': true},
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
    ),
    FeatureEntry(
      'Reports',
      'Review application and email activity.',
      Icons.bar_chart_rounded,
      '/report',
    ),
    FeatureEntry(
      'Autopilot Controls',
      'Open Home to pause or resume automation.',
      Icons.pause_circle_outline_rounded,
      '/',
      keywords: 'stop kill switch',
    ),
    FeatureEntry(
      'Server Status',
      'Check backend connectivity and readiness.',
      Icons.monitor_heart_outlined,
      '/status',
    ),
  ],
  'Settings & integrations': [
    FeatureEntry(
      'Link Accounts',
      'Sign in to LinkedIn, Naukri, or Indeed via browser session.',
      Icons.login_rounded,
      '/tools/login_platform',
      keywords: 'novnc linkedin naukri indeed session cookies login',
    ),
    FeatureEntry(
      'Phone Alerts',
      'Manage push notifications for reviews, OTPs, and completed runs.',
      Icons.notifications_active_outlined,
      '/settings',
      keywords: 'fcm ntfy notifications alerts push',
    ),
    FeatureEntry(
      'Settings & Linked Accounts',
      'Configure server, Gmail, job-board sessions, AI and Telegram.',
      Icons.settings_outlined,
      '/settings',
      keywords: 'linkedin naukri indeed gmail notifications api token',
    ),
    FeatureEntry(
      'WhatsApp',
      'Manage WhatsApp linking and outreach settings.',
      Icons.chat_bubble_outline_rounded,
      '/whatsapp',
    ),
    FeatureEntry(
      'All Tools',
      'Browse the full server tool catalogue.',
      Icons.grid_view_rounded,
      '/tools',
    ),
  ],
};

class FeatureMenuScreen extends ConsumerStatefulWidget {
  const FeatureMenuScreen({super.key});

  @override
  ConsumerState<FeatureMenuScreen> createState() => _FeatureMenuScreenState();
}

class _FeatureMenuScreenState extends ConsumerState<FeatureMenuScreen> {
  final _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final mode = ref.watch(themeModeProvider);
    final isDark = mode == ThemeMode.dark;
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
      appBar: AppBar(title: const Text('Menu & Memory')),
      body: ContentFrame(
        maxWidth: 960,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
          children: [
            // Theme switcher card (NextRole Light / Dark pill)
            Container(
              padding: const EdgeInsets.all(14),
              decoration: AppTheme.cardDecoration(context, radius: 20),
              child: Row(
                children: [
                  Container(
                    width: 38,
                    height: 38,
                    decoration: BoxDecoration(
                      color: AppTheme.primarySoftOf(context),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(
                      isDark
                          ? Icons.dark_mode_rounded
                          : Icons.light_mode_rounded,
                      color: AppTheme.primaryOf(context),
                      size: 20,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Appearance',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        Text(
                          isDark ? 'NextRole Dark' : 'NextRole Light',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                  SegmentedButton<ThemeMode>(
                    key: const ValueKey('theme-mode-toggle'),
                    showSelectedIcon: false,
                    style: SegmentedButton.styleFrom(
                      visualDensity: VisualDensity.compact,
                    ),
                    segments: const [
                      ButtonSegment(
                        value: ThemeMode.light,
                        icon: Icon(Icons.light_mode_rounded, size: 16),
                      ),
                      ButtonSegment(
                        value: ThemeMode.dark,
                        icon: Icon(Icons.dark_mode_rounded, size: 16),
                      ),
                    ],
                    selected: {mode},
                    onSelectionChanged: (sel) => ref
                        .read(themeModeProvider.notifier)
                        .setMode(sel.first),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            // AI Memory Vault highlight card
            InkWell(
              borderRadius: BorderRadius.circular(20),
              onTap: () => context.push('/settings/profile'),
              child: Container(
                padding: const EdgeInsets.all(14),
                decoration: AppTheme.cardDecoration(context, radius: 20),
                child: Row(
                  children: [
                    Container(
                      width: 38,
                      height: 38,
                      decoration: BoxDecoration(
                        color: AppTheme.lavenderSoftOf(context),
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Icon(
                        Icons.psychology_outlined,
                        color: AppTheme.lavenderOf(context),
                        size: 21,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'AI Memory Vault',
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          Text(
                            'Answered once · reused automatically across forms',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ],
                      ),
                    ),
                    Icon(
                      Icons.chevron_right_rounded,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: _search,
              decoration: InputDecoration(
                labelText: 'Find a feature',
                hintText: 'Autopilot, HR, ATS, settings...',
                prefixIcon: const Icon(Icons.search_rounded),
                suffixIcon: _query.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Clear feature search',
                        icon: const Icon(Icons.clear_rounded),
                        onPressed: () {
                          _search.clear();
                          setState(() => _query = '');
                        },
                      ),
              ),
              onChanged: (value) =>
                  setState(() => _query = value.trim().toLowerCase()),
            ),
            const SizedBox(height: 12),
            if (sections.values.every((items) => items.isEmpty))
              const InfoNotice(
                message: 'No matching features. Try another keyword or clear the search.',
              ),
            for (final section in sections.entries)
              if (section.value.isNotEmpty) ...[
                SectionHeader(title: section.key),
                Card(
                  child: Column(
                    children: [
                      for (var i = 0; i < section.value.length; i++) ...[
                        if (i > 0) const Divider(height: 1),
                        ListTile(
                          key: ValueKey('feature:${section.value[i].title}'),
                          leading: Container(
                            width: 34,
                            height: 34,
                            decoration: BoxDecoration(
                              color: AppTheme.primarySoftOf(context),
                              borderRadius: BorderRadius.circular(10),
                            ),
                            child: Icon(
                              section.value[i].icon,
                              color: AppTheme.primaryOf(context),
                              size: 18,
                            ),
                          ),
                          title: Text(
                            section.value[i].title,
                            style: Theme.of(context).textTheme.titleMedium
                                ?.copyWith(fontSize: 14.5),
                          ),
                          subtitle: Text(
                            section.value[i].subtitle,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                          trailing: Icon(
                            Icons.chevron_right_rounded,
                            color: AppTheme.textMutedOf(context),
                          ),
                          onTap: () => section.value[i].open(context),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 14),
              ],
          ],
        ),
      ),
    );
  }
}

/// The core workflows are visible at the top of Home, rather than buried
/// beneath reports and activity. The full directory is always one tap away.
class HomeQuickActions extends StatelessWidget {
  const HomeQuickActions({super.key});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      LayoutBuilder(
        builder: (context, constraints) {
          final compact =
              constraints.maxWidth < 300 ||
              MediaQuery.textScalerOf(context).scale(14) > 20;
          final action = TextButton(
            onPressed: () => context.go('/menu'),
            child: const Text('All features'),
          );
          return compact
              ? Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const SectionHeader(title: 'Quick actions'),
                    action,
                  ],
                )
              : SectionHeader(title: 'Quick actions', trailing: action);
        },
      ),
      FilledButton(
        key: const ValueKey('quick:autopilot'),
        onPressed: () => fullAutopilot.open(context),
        child: const _QuickActionLabel(
          icon: Icons.smart_toy_outlined,
          title: 'Full Autopilot',
        ),
      ),
      const SizedBox(height: 8),
      LayoutBuilder(
        builder: (context, constraints) {
          final singleColumn =
              constraints.maxWidth < 300 ||
              MediaQuery.textScalerOf(context).scale(14) > 20;
          final width = singleColumn
              ? constraints.maxWidth
              : (constraints.maxWidth - 8) / 2;
          return Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final feature in const [
                findHrEmails,
                sendHrEmails,
                resumeAndAts,
                scheduleFeature,
              ])
                SizedBox(
                  width: width,
                  child: OutlinedButton(
                    key: ValueKey('quick:${feature.title}'),
                    onPressed: () => feature.open(context),
                    child: _QuickActionLabel(
                      icon: feature.icon,
                      title: feature.title,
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

/// Unlike the default icon-button layout, the label can wrap to multiple
/// lines at narrow widths or large accessibility text sizes.
class _QuickActionLabel extends StatelessWidget {
  const _QuickActionLabel({required this.icon, required this.title});

  final IconData icon;
  final String title;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Row(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Icon(icon, size: 20),
        const SizedBox(width: 8),
        Flexible(child: Text(title, textAlign: TextAlign.center)),
      ],
    ),
  );
}
