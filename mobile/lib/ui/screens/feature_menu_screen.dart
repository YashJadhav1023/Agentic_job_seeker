import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/conversion.dart';
import '../widgets/nextrole.dart';
import 'profile_screen.dart' show profileFieldName;
import 'runs_screen.dart' show runIsQueued, runIsRunning;
import 'site_logins_screen.dart' show SiteLoginsSummary, WaitingLine;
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
    this.plainTitle,
    this.tint = NrTint.neutral,
    this.canSend = false,
  });

  /// Stable name, also part of the row's key.
  final String title;

  /// What the row says when [title] is not plain enough.
  final String? plainTitle;
  final String subtitle;
  final IconData icon;
  final String route;
  final Map<String, dynamic> extra;
  final String keywords;

  /// Lucide icon name.
  final String lucide;
  final NrTint tint;

  /// Can apply or send for real. The row says so.
  final bool canSend;

  String get label => plainTitle ?? title;

  bool matches(String query) =>
      '$title $label $subtitle $keywords'.toLowerCase().contains(query);

  void open(BuildContext context) {
    if (const {'/', '/search', '/jobs', '/runs', '/menu'}.contains(route)) {
      context.go(route);
    } else {
      context.push(route, extra: extra.isEmpty ? null : extra);
    }
  }
}

const fullAutopilot = FeatureEntry(
  'Full Autopilot',
  'Search, match, apply and prepare recruiter emails in one go.',
  Icons.smart_toy_outlined,
  '/tools/autopilot_run',
  extra: {'dry_run': true},
  lucide: 'briefcase',
  tint: NrTint.jobs,
  canSend: true,
  keywords: 'run cycle automatic mode',
  plainTitle: 'Start applying',
);
const resumeAndAts = FeatureEntry(
  'Resume ATS score',
  'Replace your PDF, check its score and see roles that fit.',
  Icons.description_outlined,
  '/settings/resume',
  keywords: 'CV score upload keyword roles ATS',
  lucide: 'file-text',
  tint: NrTint.profile,
  plainTitle: 'Resume and ATS score',
);

/// Raw server tool catalogue, tucked under Advanced (Developer Tools).
const allToolsFeature = FeatureEntry(
  'All Tools',
  'Every server tool as a plain form, for developers.',
  Icons.grid_view_rounded,
  '/tools',
  lucide: 'layout-grid',
  canSend: true,
  keywords: 'developer raw json catalogue advanced tools',
  plainTitle: 'All tools',
);

/// The More tab lists each user-facing feature exactly once. Discovery
/// (Boards, Hiring Posts, HR Emails) lives in Search, applying lives in Jobs,
/// and raw developer forms live in Advanced below.
const featureGroups = <String, List<FeatureEntry>>{
  'Job search & applications': [
    fullAutopilot,
    FeatureEntry(
      'Naukri alerts',
      'Bring in direct links from Gmail, or paste them here.',
      Icons.mark_email_read_outlined,
      '/naukri-alerts',
      lucide: 'bell',
      tint: NrTint.jobs,
      keywords: 'paste job listings direct link automatic gmail import',
    ),
  ],
  'HR contacts & email': [
    FeatureEntry(
      'Recruiter Inbox',
      'Read replies and send drafted answers.',
      Icons.mark_email_unread_outlined,
      '/inbox',
      lucide: 'inbox',
      tint: NrTint.people,
      plainTitle: 'Recruiter inbox',
    ),
    FeatureEntry(
      'Find Company Emails',
      'Look up contacts at one company.',
      Icons.alternate_email_rounded,
      '/tools/find_company_emails',
      lucide: 'at-sign',
      tint: NrTint.people,
      plainTitle: 'Find emails at a company',
    ),
    FeatureEntry(
      'Verify Email',
      'See if an address is real before you write.',
      Icons.verified_outlined,
      '/tools/verify_email',
      lucide: 'shield-check',
      tint: NrTint.people,
      plainTitle: 'Check an email address',
    ),
    FeatureEntry(
      'Compose Email',
      'Draft an application email for a saved job.',
      Icons.edit_note_rounded,
      '/tools/compose_email',
      lucide: 'square-pen',
      tint: NrTint.people,
      plainTitle: 'Write an application email',
    ),
    FeatureEntry(
      'Send Individual Email',
      'One custom email, to one person.',
      Icons.mail_outline_rounded,
      '/tools/send_email',
      extra: {'dry_run': true},
      lucide: 'send',
      tint: NrTint.people,
      canSend: true,
      plainTitle: 'Send one email',
    ),
  ],
  'Resume & profile': [
    resumeAndAts,
    FeatureEntry(
      'Document Vault',
      'Files the agent can attach',
      Icons.folder_shared_outlined,
      '/documents',
      keywords: 'documents vault cover letter certifications degree photo portfolio payslips offer relieving attachments',
      lucide: 'shield',
      tint: NrTint.profile,
      plainTitle: 'Documents',
    ),
    FeatureEntry(
      'Candidate Profile',
      'Your facts, master profile and saved form answers.',
      Icons.badge_outlined,
      '/settings/profile',
      keywords: 'safety enable live applications salary notice period saved form answers questions memory vault screening',
      lucide: 'id-card',
      tint: NrTint.profile,
      plainTitle: 'Your profile',
    ),
    FeatureEntry(
      'Sync Naukri Resume',
      'Send your saved resume',
      Icons.sync_rounded,
      '/tools/sync_resume',
      extra: {'dry_run': true},
      lucide: 'refresh-cw',
      tint: NrTint.profile,
      plainTitle: 'Update resume on Naukri',
    ),
  ],
  'Automation & results': [
    FeatureEntry(
      'Reports',
      'Applications and emails over time.',
      Icons.bar_chart_rounded,
      '/report',
      lucide: 'chart-column',
    ),
    FeatureEntry(
      'Server Status',
      'Check that everything is connected and ready.',
      Icons.monitor_heart_outlined,
      '/status',
      lucide: 'activity',
      plainTitle: 'Server status',
    ),
  ],
  'Settings & integrations': [
    FeatureEntry(
      'Settings & Linked Accounts',
      'Server, job boards, Gmail, alerts',
      Icons.settings_outlined,
      '/settings',
      keywords: 'linkedin naukri indeed gmail whatsapp telegram link accounts phone alerts notifications api token access code web address server ai key safety rules see-through bars',
      lucide: 'settings',
      plainTitle: 'Settings and linked accounts',
    ),
  ],
};

/// Where a feature that owns (or lives inside) a bottom tab can be found.
typedef TabHome = ({
  String feature,
  String label,
  String route,
  String keywords,
});

const tabHomes = <TabHome>[
  (
    feature: 'Job search',
    label: 'Search > Boards',
    route: '/search',
    keywords: 'search jobs find matching boards',
  ),
  (
    feature: 'Company career search',
    label: 'Search > Boards > Career',
    route: '/search?mode=career',
    keywords: 'company career search pages websites scan find jobs career page',
  ),
  (
    feature: 'Hiring posts',
    label: 'Search > Hiring Posts',
    route: '/search?mode=posts',
    keywords: 'hiring posts linkedin scan',
  ),
  (
    feature: 'HR emails, contacts and WhatsApp outreach',
    label: 'Search > HR Emails',
    route: '/search?mode=hr',
    keywords: 'hr emails find send contacts recruiter directory whatsapp outreach bulk',
  ),
  (
    feature: 'Saved jobs and applications',
    label: 'Jobs',
    route: '/jobs',
    keywords: 'saved jobs applications pipeline applied failed retry drafts emailed autofilled',
  ),
  (
    feature: 'Apply to jobs',
    label: 'Jobs',
    route: '/jobs',
    keywords: 'apply to jobs linkedin naukri indeed easy apply company career applications',
  ),
  (
    feature: 'Pending reviews',
    label: 'Jobs > Needs Review',
    route: '/jobs?stage=review',
    keywords: 'review pending actions answers questions needs review',
  ),
  (
    feature: 'Run history',
    label: 'Runs > Live Timeline',
    route: '/runs',
    keywords: 'run history logs progress running stop task',
  ),
  (
    feature: 'Alarms',
    label: 'Runs > Schedule',
    route: '/runs?view=schedule',
    keywords: 'schedule alarm alarms timer repeat new alarm',
  ),
  (
    feature: 'Automatic mode switch',
    label: 'Home',
    route: '/',
    keywords: 'autopilot automatic mode controls pause stop kill switch',
  ),
];

List<TabHome> tabHomesMatching(String query) {
  final q = query.trim().toLowerCase();
  if (q.length < 3) return const [];
  return [
    for (final h in tabHomes)
      if ('${h.feature} ${h.label} ${h.keywords}'.toLowerCase().contains(q)) h,
  ];
}

/// "Activity, Start times" from a [TabHome.label] such as "Runs > Schedule",
/// which predates the tab's present name and is also part of the row's key.
String tabHomePlace(TabHome home) => switch (home.label) {
  'Runs > Live Timeline' => 'Activity',
  final label =>
    label
        .replaceFirst('Runs', 'Activity')
        .replaceFirst('Schedule', 'Start times')
        .replaceFirst('Hiring Posts', 'Hiring posts')
        .replaceFirst('HR Emails', 'HR emails')
        .replaceFirst('Needs Review', 'Need you')
        .replaceAll(' > ', ', '),
};

String _groupTitle(String group) => switch (group) {
  'Job search & applications' => 'Find and apply',
  'HR contacts & email' => 'Recruiters and email',
  'Resume & profile' => 'Resume and answers',
  'Automation & results' => 'Results',
  'Settings & integrations' => 'Accounts and settings',
  _ => group,
};

/// Asks before automatic mode goes off while a task is running or waiting, or
/// when the app does not know. True when it may go off. Home and More both ask
/// with this one.
Future<bool> confirmAutomaticModeOff(
  BuildContext context,
  WidgetRef ref,
) async {
  final known = ref.read(statusProvider).value?['runs'];
  final runs = ref.exists(runsProvider) ? ref.read(runsProvider).value : null;
  bool any(Object? list) => list is List && list.isNotEmpty;
  final idle = known is Map
      ? !any(known['running']) &&
            !any(known['queued']) &&
            !(runs?.any((r) => runIsRunning(r) || runIsQueued(r)) ?? false)
      : runs != null && !runs.any((r) => runIsRunning(r) || runIsQueued(r));
  if (idle) return true;
  final off = await showDialog<bool>(
    context: context,
    builder: (dialog) => AlertDialog(
      scrollable: true,
      title: const Text('Turn off automatic mode?'),
      content: const Text(
        'This also stops applications on job sites that are running now and '
        'cancels real tasks that are waiting. Nothing is applied or emailed '
        'until you turn it on.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialog, false),
          child: const Text('Keep it on'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(dialog, true),
          child: const Text('Turn off'),
        ),
      ],
    ),
  );
  return off == true;
}

/// Turn automatic mode on or off (the hub's STOP switch). Ask first with
/// [confirmAutomaticModeOff]. The caller refreshes statusProvider after its own
/// mounted check.
Future<void> setAutomatedRuns(WidgetRef ref, bool allow) async {
  final response = await requireClientFrom(ref)
      .call('autopilot_stop', {'on': !allow});
  if (response.isError) {
    throw ApiException(
      response.error ?? 'The pause setting could not be updated.',
    );
  }
}

/// More tab: the owner's profile first, then settings, safety and every other
/// feature as plain rows, with a search over all of them.
class FeatureMenuScreen extends ConsumerStatefulWidget {
  const FeatureMenuScreen({super.key});

  @override
  ConsumerState<FeatureMenuScreen> createState() => _FeatureMenuScreenState();
}

class _FeatureMenuScreenState extends ConsumerState<FeatureMenuScreen> {
  final _search = TextEditingController();
  final _scroll = ScrollController();
  bool _searching = false;
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _toggleSearch() => setState(() {
    _searching = !_searching;
    _search.clear();
    _query = '';
    // The field is the first thing on the page.
    if (_searching && _scroll.hasClients) _scroll.jumpTo(0);
  });

  @override
  Widget build(BuildContext context) {
    final configured = ref.watch(clientProvider) != null;
    return Scaffold(
      body: NrPage(
        controller: _scroll,
        header: NrHeader(
          title: 'More',
          back: false,
          actions: [
            NrIconButton(
              key: const ValueKey('menu-search'),
              icon: _searching ? 'x' : 'search',
              tooltip: _searching ? 'Close search' : 'Search features',
              onPressed: _toggleSearch,
            ),
          ],
        ),
        children: [
          if (_searching) ...[
            NrSearchField(
              controller: _search,
              autofocus: true,
              hint: 'Search features',
              clearTooltip: 'Clear feature search',
              onChanged: (value) =>
                  setState(() => _query = value.trim().toLowerCase()),
            ),
            const SizedBox(height: nrBlockGap),
          ],
          ...(_query.isEmpty ? _browse(configured) : _results(configured)),
        ],
      ),
    );
  }

  List<Widget> _browse(bool configured) => [
    if (configured) ...[
      const NrGroup(children: [_ProfileRow()]),
      NrSection(
        title: 'Resume and answers',
        child: NrGroup(
          dividerIndent: nrVeryLargeText(context) ? s16 : _indent,
          children: const [
            _AnswersRow(),
            _ResumeRow(),
            _FeatureRow('Document Vault'),
            _FeatureRow(
              'Sync Naukri Resume',
              innerKey: ValueKey('menu-sync-naukri'),
            ),
          ],
        ),
      ),
    ] else
      const NotConnectedCard(
        message: 'Your profile, saved answers and safety settings live on your server.',
      ),
    _group('Settings & integrations', [
      if (configured)
        const KeyedSubtree(
          key: ValueKey('menu-site-accounts'),
          child: SiteLoginsSummary(grouped: true),
        ),
      const _AppearanceRow(),
    ]),
    if (configured) const NrSection(title: 'Safety', child: _SafetyGroup()),
    if (!configured) _group('Resume & profile'),
    _group('Job search & applications'),
    _group('HR contacts & email'),
    _group('Automation & results'),
    if (configured) ...[
      const SizedBox(height: nrBlockGap),
      const ConversionPanel(),
    ],
    const SizedBox(height: nrBlockGap),
    NrGroup(
      children: [
        NrDisclosure(
          key: const ValueKey('menu-advanced-dev'),
          title: 'Advanced',
          subtitle:
              'Technical tools and what the agent has learned about forms',
          icon: 'sliders-horizontal',
          children: [
            const Divider(indent: s16, endIndent: s16),
            const _FeatureRow('All Tools'),
            if (configured) ...[
              Divider(
                indent: nrVeryLargeText(context) ? s16 : _indent,
                endIndent: s16,
              ),
              const _LearnedForms(),
            ],
          ],
        ),
      ],
    ),
  ];

  /// Start of the words in a row with a tile.
  static const _indent = 72.0;

  Widget _group(String group, [List<Widget> extra = const []]) => NrSection(
    title: _groupTitle(group),
    child: NrGroup(
      key: ValueKey('feature-group:$group'),
      dividerIndent: nrVeryLargeText(context) ? s16 : _indent,
      children: [
        for (final item in featureGroups[group]!) _FeatureRow(item.title),
        ...extra,
      ],
    ),
  );

  List<Widget> _results(bool configured) {
    // Features that live in a bottom tab have no row of their own; searching
    // for one shows where it is instead.
    final homes = tabHomesMatching(_query);
    final items = [
      for (final group in featureGroups.entries)
        for (final item in group.value)
          if (item.matches(_query) ||
              group.key.toLowerCase().contains(_query) ||
              _groupTitle(group.key).toLowerCase().contains(_query))
            item,
      if (allToolsFeature.matches(_query) ||
          'advanced developer tools'.contains(_query))
        allToolsFeature,
    ];
    final logins =
        configured &&
        'site logins accounts passwords linkedin naukri indeed company sites'
            .contains(_query);
    final results =
        configured &&
        'application results conversion rates job sources naukri phone apply'
            .contains(_query);
    final look =
        'appearance theme themes colour color dark light mode morning blue plum and cream'
            .contains(_query);
    if (homes.isEmpty && items.isEmpty && !results && !logins && !look) {
      return [
        NrEmpty(
          kind: NrIllustrationKind.search,
          title: 'Nothing called that',
          message: 'Try another word, such as email, resume or alerts.',
          actionLabel: 'Clear search',
          onAction: () {
            _search.clear();
            setState(() => _query = '');
          },
        ),
      ];
    }
    return [
      if (homes.isNotEmpty || items.isNotEmpty || logins || look)
        NrGroup(
          dividerIndent: nrVeryLargeText(context) ? s16 : _indent,
          children: [
            for (final home in homes)
              NrListRow(
                key: ValueKey('menu-tab-home:${home.label}'),
                icon: 'arrow-up-right',
                title: home.feature,
                subtitle: 'In ${tabHomePlace(home)}',
                onTap: () => context.go(home.route),
              ),
            for (final item in items) _FeatureRow(item.title),
            if (logins) const SiteLoginsSummary(grouped: true),
            if (look) const _AppearanceRow(),
          ],
        ),
      if (results) ...[
        const SizedBox(height: nrBlockGap),
        const ConversionPanel(),
      ],
    ];
  }
}

final _featuresByTitle = {
  for (final item in [
    ...featureGroups.values.expand((items) => items),
    allToolsFeature,
  ])
    item.title: item,
};

class _FeatureRow extends StatelessWidget {
  const _FeatureRow(this.title, {this.innerKey});
  final String title;
  final Key? innerKey;

  @override
  Widget build(BuildContext context) {
    final item = _featuresByTitle[title]!;
    return KeyedSubtree(
      key: ValueKey('feature:$title'),
      child: NrListRow(
        key: innerKey,
        icon: item.lucide,
        tint: item.tint,
        title: item.label,
        subtitle: item.canSend
            ? 'Can send. ${item.subtitle}'
            : item.subtitle,
        onTap: () => item.open(context),
      ),
    );
  }
}

/// The way in to the profile: whose it is and whether anything the agent needs
/// is still missing.
class _ProfileRow extends ConsumerWidget {
  const _ProfileRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider);
    final name = '${status.value?['candidate'] ?? ''}'.trim();
    final raw = status.value?['missing_profile_fields'];
    final missing = raw is List
        ? raw.map((f) => profileFieldName('$f')).toList()
        : null;
    return KeyedSubtree(
      key: const ValueKey('feature:Candidate Profile'),
      child: NrListRow(
        leading: name.isEmpty
            ? const NrIconTile('user', tint: NrTint.profile)
            : NrMonogram(name),
        title: name.isEmpty ? 'Your profile' : name,
        titleType: NrType.title,
        subtitle: missing == null
            ? 'The facts the agent uses on every form and email.'
            : missing.isEmpty
            ? 'Required details are filled in'
            : null,
        lines: [
          if (missing != null && missing.isNotEmpty)
            WaitingLine(
              '',
              '${missing.length} ${missing.length == 1 ? 'detail' : 'details'} '
                  'missing: ${_listed(missing)}',
            ),
        ],
        onTap: () => context.push('/settings/profile'),
      ),
    );
  }
}

String _listed(List<String> items) => items.length < 2
    ? items.join()
    : '${items.sublist(0, items.length - 1).join(', ')} and ${items.last}';

class _AnswersRow extends ConsumerWidget {
  const _AnswersRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final saved = ref.watch(memoryVaultProvider);
    final waiting = ref.watch(pendingQuestionsProvider).value?.length ?? 0;
    final failed = saved.hasError && !saved.hasValue;
    final count = saved.value?.length;
    final line = failed
        ? 'Could not load. Tap to try again.'
        : count == null
        ? 'Loading your answers'
        : count == 0
        ? 'Answer a question once and it is reused on later forms.'
        : waiting == 0
        ? '$count saved, reused on later forms'
        : '$count saved';
    return NrListRow(
      key: const ValueKey('menu-vault'),
      icon: 'brain',
      tint: NrTint.profile,
      title: 'Saved form answers',
      subtitle: waiting == 0 ? line : null,
      lines: [
        if (waiting > 0)
          WaitingLine(
            count != null && count > 0 ? '$line, ' : '$line ',
            '$waiting waiting',
          ),
      ],
      onTap: failed
          ? () => ref.invalidate(memoryVaultProvider)
          : () => context.push('/settings/profile?section=answers'),
    );
  }
}

class _ResumeRow extends ConsumerWidget {
  const _ResumeRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final status = ref.watch(statusProvider);
    final resume = (status.value?['resume'] as Map? ?? const {})
        .cast<String, dynamic>();
    final name =
        '${resume['original_filename'] ?? resume['attachment_name'] ?? ''}'
            .trim();
    final none = status.hasValue && resume['exists'] != true;
    return KeyedSubtree(
      key: const ValueKey('feature:Resume ATS score'),
      child: NrListRow(
        key: const ValueKey('menu-resume'),
        icon: resumeAndAts.lucide,
        tint: resumeAndAts.tint,
        title: resumeAndAts.label,
        subtitle: !status.hasValue
            ? status.hasError
                  ? 'Resume details could not be loaded'
                  : 'Loading your resume'
            : none
            ? 'No resume yet. Tap to upload your PDF.'
            : name.isEmpty
            ? 'Resume saved'
            : name,
        subtitleColor: none ? NrColors.of(context).needsYouText : null,
        onTap: () => context.go(resumeAndAts.route),
      ),
    );
  }
}

/// Theme in words. The choice itself is made in Settings.
class _AppearanceRow extends ConsumerWidget {
  const _AppearanceRow();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = ref.watch(paletteProvider);
    final dark = ref.watch(themeModeProvider) == ThemeMode.dark;
    return NrListRow(
      key: const ValueKey('menu-appearance'),
      icon: 'sun',
      title: 'Appearance',
      subtitle: '${palette.label}, ${dark ? 'dark' : 'light'}',
      onTap: () => context.push('/settings?focus=appearance'),
    );
  }
}

class _SafetyGroup extends ConsumerStatefulWidget {
  const _SafetyGroup();
  @override
  ConsumerState<_SafetyGroup> createState() => _SafetyGroupState();
}

class _SafetyGroupState extends ConsumerState<_SafetyGroup> {
  bool _busy = false;

  Future<void> _toggle(bool allow) async {
    if (_busy) return;
    if (!allow && !await confirmAutomaticModeOff(context, ref)) return;
    if (!mounted || _busy) return;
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

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(statusProvider);
    final status = state.value;
    final profile = ref.watch(profileProvider).value;
    final stopped = (status?['autopilot'] as Map?)?['stopped'] == true;
    final window = sendWindowLabel('${status?['send_window'] ?? ''}');
    final blocklist = (profile?['autopilot'] as Map?)?['company_blocklist'];
    void openProfile() => context.push('/settings/profile');
    const runs = 'Automatic mode';
    const icon = 'calendar-clock';
    return NrGroup(
      key: const ValueKey('menu-guardrails'),
      children: [
        if (status == null)
          NrListRow(
            icon: icon,
            title: runs,
            subtitle: state.hasError
                ? 'Could not check. Tap to try again.'
                : 'Checking',
            trailing: state.hasError
                ? const SizedBox.shrink()
                : const NrSkeleton(width: s48, height: s32, radius: s16),
            onTap: state.hasError ? () => ref.invalidate(statusProvider) : null,
          )
        else
          NrSwitchRow(
            icon: icon,
            tint: stopped ? NrTint.neutral : NrTint.times,
            title: runs,
            subtitle: _busy
                ? 'Updating'
                : stopped
                ? 'Paused. No searches or sends will start.'
                : 'Turn off to pause every search and send.',
            value: !stopped,
            switchKey: const ValueKey('menu-automation-toggle'),
            onChanged: _busy ? null : _toggle,
          ),
        NrListRow(
          icon: 'clock',
          tint: NrTint.times,
          title: 'Sending hours',
          subtitle: window.isEmpty
              ? 'Not known yet'
              : window.startsWith('Any time')
              ? '$window.'
              : '$window, for automatic mode and recruiter emails.',
          onTap: openProfile,
        ),
        NrListRow(
          icon: 'ban',
          title: 'Blocked companies',
          subtitle: switch (blocklist) {
            _ when profile == null => 'Employers the agent never applies to.',
            List() when blocklist.isEmpty =>
              'None. The agent may apply to any employer.',
            List() when blocklist.length == 1 =>
              '1 employer the agent never applies to.',
            List() =>
              '${blocklist.length} employers the agent never applies to.',
            _ =>
              'The standard list. The agent never applies to these employers.',
          },
          onTap: openProfile,
        ),
      ],
    );
  }
}

/// Form structures the agent recognises again. Structure only, no answers.
class _LearnedForms extends ConsumerWidget {
  const _LearnedForms();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final layouts = ref.watch(formLayoutsProvider);
    final rows = layouts.value ?? const <Map<String, dynamic>>[];
    final failed = layouts.hasError && !layouts.hasValue;
    int number(Object? raw) => int.tryParse('${raw ?? 0}') ?? 0;
    return Column(
      key: const ValueKey('menu-layouts'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        NrListRow(
          icon: 'clipboard-list',
          title: 'Form layouts learned',
          value: layouts.hasValue ? '${rows.length}' : null,
          subtitle: failed
              ? 'Saved layouts could not be loaded. Tap to try again.'
              : !layouts.hasValue
              ? 'Loading'
              : rows.isEmpty
              ? 'No layouts learned yet. Each form that works is remembered here.'
              : 'Reused when another company has the same form. No answers are kept.',
          onTap: failed ? () => ref.invalidate(formLayoutsProvider) : null,
        ),
        for (final item in rows.take(3))
          NrListRow(
            key: ValueKey('layout-row:${item['id']}'),
            padding: EdgeInsets.fromLTRB(
              nrVeryLargeText(context) ? s16 : 72,
              s8,
              s16,
              s8,
            ),
            title:
                '${'${item['ats'] ?? ''}'.isNotEmpty ? item['ats'] : (item['host'] ?? 'site')}'
                ' · ${item['step_kind'] ?? 'form'}',
            subtitle:
                'Worked ${number(item['success_count'])}, '
                'failed ${number(item['fail_count'])}. '
                'Last: ${'${item['last_status'] ?? 'verified'}'.replaceAll('_', ' ')}',
          ),
      ],
    );
  }
}

/// '09:00-18:00, mon,tue,wed,thu,fri (autopilot...)' ->
/// '9:00 AM to 6:00 PM, Mon to Fri'. Hours in another shape stay as sent.
String sendWindowLabel(String raw) {
  final text = raw.split(' (').first.trim();
  if (text.isEmpty) return '';
  final cut = text.indexOf(',');
  final hours = (cut < 0 ? text : text.substring(0, cut)).trim();
  final days = cut < 0 ? '' : text.substring(cut + 1).trim();
  final parts = RegExp(r'^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$')
      .firstMatch(hours);
  String clock(int hour, int minute) =>
      nrTime(DateTime(2000, 1, 1, hour, minute));
  final when = hours == 'any time'
      ? 'Any time'
      : parts == null
      ? hours
      : '${clock(int.parse(parts[1]!), int.parse(parts[2]!))} to '
            '${clock(int.parse(parts[3]!), int.parse(parts[4]!))}';
  return '$when, ${days.isEmpty || days == 'every day' ? 'every day' : _dayRanges(days)}';
}

/// "mon,tue,wed,sat" -> "Mon to Wed, Sat"; days the hub does not name stay as is.
String _dayRanges(String days) {
  const order = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
  final names = days.split(',').map((d) => d.trim()).toList();
  final idx = names.map(order.indexOf).toList();
  if (idx.any((i) => i < 0)) return days;
  String cap(String day) => day[0].toUpperCase() + day.substring(1);
  final runs = <String>[];
  var start = 0;
  for (var i = 1; i <= idx.length; i++) {
    if (i < idx.length && idx[i] == idx[i - 1] + 1) continue;
    runs.add(
      i - start >= 3
          ? '${cap(names[start])} to ${cap(names[i - 1])}'
          : names.sublist(start, i).map(cap).join(', '),
    );
    start = i;
  }
  return runs.join(', ');
}
