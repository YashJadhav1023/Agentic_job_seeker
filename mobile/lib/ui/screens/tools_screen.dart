import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/tool_spec.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'tool_run_screen.dart' show toolSummary;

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
      appBar: AppBar(
        title: const Text('All tools'),
        actions: [
          IconButton(
            tooltip: 'Refresh tools',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(toolsProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<List<ToolSpec>>(
          value: tools,
          onRetry: () => ref.invalidate(toolsProvider),
          data: (list) => _catalogue(context, list),
        ),
      ),
    );
  }

  Widget _catalogue(BuildContext context, List<ToolSpec> list) {
    final categories = categoryOrder
        .where((c) => list.any((t) => t.category == c))
        .toList();
    bool matches(ToolSpec t) =>
        _q.isEmpty ||
        t.name.toLowerCase().contains(_q) ||
        t.title.toLowerCase().contains(_q) ||
        t.description.toLowerCase().contains(_q) ||
        t.plainDescription.toLowerCase().contains(_q);
    // A heading is a String, a tool is a ToolSpec.
    final entries = <Object>[
      for (final c in categories)
        if (_selectedCategory == null || _selectedCategory == c)
          if (list.where((t) => t.category == c && matches(t)).toList()
              case final group when group.isNotEmpty) ...[
            c,
            ...group,
          ],
    ];
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(nrGutter, 4, nrGutter, 8),
          child: NrSearchField(
            controller: _searchCtl,
            hint: 'Search ${list.length} tools',
            onChanged: (v) => setState(() => _q = v.trim().toLowerCase()),
          ),
        ),
        NrChipBar<String?>(
          items: [
            NrChipItem(null, 'All', count: list.length),
            for (final c in categories) NrChipItem(c, c),
          ],
          selected: _selectedCategory,
          onSelected: (c) => setState(
            () => _selectedCategory = c == _selectedCategory ? null : c,
          ),
        ),
        Expanded(
          child: entries.isEmpty
              ? SingleChildScrollView(
                  padding: nrPagePadding(context),
                  child: NrEmpty(
                    kind: NrIllustrationKind.search,
                    title: 'No tool matches',
                    message: _q.isEmpty
                        ? 'Pick another group to see its tools.'
                        : 'Nothing found for "$_q". Try a shorter word.',
                  ),
                )
              : RefreshIndicator(
                  onRefresh: () => ref.refresh(toolsProvider.future),
                  child: ListView.builder(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: EdgeInsets.only(bottom: nrBottomInset(context)),
                    itemCount: entries.length,
                    itemBuilder: (_, i) => switch (entries[i]) {
                      final ToolSpec t => _ToolRow(
                        t,
                        icon: _icons[t.category] ?? 'layout-grid',
                      ),
                      final heading => Padding(
                        padding: const EdgeInsets.fromLTRB(
                          nrGutter,
                          20,
                          nrGutter,
                          4,
                        ),
                        child: NrSectionTitle('$heading'),
                      ),
                    },
                  ),
                ),
        ),
      ],
    );
  }
}

class _ToolRow extends StatelessWidget {
  const _ToolRow(this.t, {required this.icon});
  final ToolSpec t;
  final String icon;

  @override
  Widget build(BuildContext context) => NrListRow(
    padding: const EdgeInsets.symmetric(horizontal: nrGutter, vertical: 10),
    leading: Container(
      width: 42,
      height: 42,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: AppTheme.softOf(context),
        borderRadius: BorderRadius.circular(13),
      ),
      child: LucideIcon(
        icon,
        size: 20,
        color: AppTheme.textSecondaryOf(context),
      ),
    ),
    title: t.title,
    subtitle: toolSummary(t),
    subtitleMaxLines: 2,
    onTap: () => context.push('/tools/${t.name}'),
    trailing: t.destructive
        ? Semantics(
            label: 'Can act on your accounts',
            child: LucideIcon(
              'zap',
              size: 18,
              color: AppTheme.primaryOf(context),
            ),
          )
        : null,
  );
}
