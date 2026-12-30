import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/tool_spec.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';

/// Every hub tool, grouped by category, with search and a mark on the ones
/// that can act on the owner's accounts.
class ToolsScreen extends ConsumerStatefulWidget {
  const ToolsScreen({super.key});

  @override
  ConsumerState<ToolsScreen> createState() => _ToolsScreenState();
}

class _ToolsScreenState extends ConsumerState<ToolsScreen> {
  final _searchCtl = TextEditingController();
  String _q = '';
  String? _selectedCategory;

  @override
  void dispose() {
    _searchCtl.dispose();
    super.dispose();
  }

  static const _icons = {
    'Status': 'activity',
    'Discover jobs': 'search',
    'Apply': 'briefcase',
    'Autopilot': 'bot',
    'Find contacts': 'user-search',
    'Outreach': 'mail',
    'Other': 'layout-grid',
  };

  @override
  Widget build(BuildContext context) {
    final tools = ref.watch(toolsProvider);
    return Scaffold(
      body: NrPage(
        maxWidth: 960,
        header: NrHeader(
          title: 'All tools',
          actions: [
            NrIconButton(
              icon: 'refresh-cw',
              tooltip: 'Refresh tools',
              onPressed: () => ref.invalidate(toolsProvider),
            ),
          ],
        ),
        onRefresh: () async {
          try {
            await ref.refresh(toolsProvider.future).then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: tools.when(
          skipLoadingOnRefresh: true,
          loading: () => const [
            NrSkeletonList(rows: 6, padding: EdgeInsets.zero),
          ],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(toolsProvider),
            ),
          ],
          data: _catalogue,
        ),
      ),
    );
  }

  List<Widget> _catalogue(List<ToolSpec> list) {
    final categories = categoryOrder
        .where((c) => list.any((t) => t.category == c))
        .toList();
    bool matches(ToolSpec t) =>
        _q.isEmpty ||
        t.name.toLowerCase().contains(_q) ||
        t.title.toLowerCase().contains(_q) ||
        t.description.toLowerCase().contains(_q) ||
        t.plainDescription.toLowerCase().contains(_q);
    final groups = [
      for (final c in categories)
        if (_selectedCategory == null || _selectedCategory == c)
          if (list.where((t) => t.category == c && matches(t)).toList()
              case final group when group.isNotEmpty)
            (c, group),
    ];
    return [
      NrSearchField(
        controller: _searchCtl,
        hint: 'Search ${list.length} tools',
        onChanged: (v) => setState(() => _q = v.trim().toLowerCase()),
      ),
      const SizedBox(height: s8),
      NrChipBar<String?>(
        padding: EdgeInsets.zero,
        items: [
          NrChipItem(null, 'All', count: list.length),
          for (final c in categories) NrChipItem(c, c),
        ],
        selected: _selectedCategory,
        onSelected: (c) => setState(
          () => _selectedCategory = c == _selectedCategory ? null : c,
        ),
      ),
      if (groups.isEmpty) ...[
        const SizedBox(height: s8),
        NrCard(
          child: NrEmpty(
            kind: NrIllustrationKind.search,
            title: 'No tool matches',
            message: _q.isEmpty
                ? 'Pick another group to see its tools.'
                : 'Nothing found for "$_q". Try a shorter word.',
          ),
        ),
      ],
      for (final (name, group) in groups)
        NrSection(
          title: name,
          child: NrGroup(
            children: [
              for (final t in group)
                _ToolRow(t, icon: _icons[t.category] ?? 'layout-grid'),
            ],
          ),
        ),
    ];
  }
}

class _ToolRow extends StatelessWidget {
  const _ToolRow(this.t, {required this.icon});
  final ToolSpec t;
  final String icon;

  @override
  Widget build(BuildContext context) => NrListRow(
    icon: icon,
    title: t.title,
    subtitle: t.plainDescription,
    subtitleMaxLines: nrLargeText(context) ? null : 2,
    lines: [if (t.destructive) const ActsOnAccounts()],
    onTap: () => context.push('/tools/${t.name}'),
  );
}

/// Says that a tool can send, apply or change something for real.
class ActsOnAccounts extends StatelessWidget {
  const ActsOnAccounts({super.key});

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      LucideIcon('zap', size: s16, color: AppTheme.textSecondaryOf(context)),
      const SizedBox(width: s4),
      Expanded(
        child: Text(
          'Can act on your accounts',
          style: nrType(
            context,
            NrType.small,
            strong: true,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
      ),
    ],
  );
}
