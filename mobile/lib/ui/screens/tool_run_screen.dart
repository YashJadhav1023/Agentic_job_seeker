import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../models/tool_spec.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/schema_form.dart';
import 'resume_ats_screen.dart';

/// Generic runner for any hub tool: form generated from its schema, safety confirmation, result viewer.
class ToolRunScreen extends ConsumerStatefulWidget {
  const ToolRunScreen({super.key, required this.name, this.initial = const {}});
  final String name;
  final Map<String, dynamic> initial;

  @override
  ConsumerState<ToolRunScreen> createState() => _ToolRunScreenState();
}

class _ToolRunScreenState extends ConsumerState<ToolRunScreen> {
  final _form = GlobalKey<SchemaFormState>();
  final _advancedForm = GlobalKey<SchemaFormState>();
  final _errorCard = GlobalKey();
  Map<String, dynamic> _args = {};
  Map<String, dynamic> _advancedArgs = {};
  bool _busy = false;
  ToolResult? _result;
  Object? _error;
  bool _platformsPreselected = false;
  bool _platformsTouched = false;
  List<String>? _initialPlatformsOverride;

  bool get _hasInitialPlatforms => widget.initial['platforms'] != null;

  /// Apply to Jobs is the one screen for every board: the owner picks one or
  /// more boards here instead of opening a separate screen per board.
  late final Set<String> _boards = {
    if (widget.initial['platform'] is String)
      widget.initial['platform'] as String
    else
      'linkedin',
  };

  /// Results per board for a multi-board Apply to Jobs run.
  final Map<String, ToolResult> _boardResults = {};

  bool get _multiBoard => widget.name == 'apply_jobs';

  /// Technical on/off flags go under Advanced options; the safety switches
  /// (preview / auto-apply) and required fields stay visible.
  static bool _isAdvanced(
    String name,
    Map<String, dynamic> p,
    List<String> req,
  ) =>
      p['type'] == 'boolean' &&
      !const {'dry_run', 'auto_apply'}.contains(name) &&
      !req.contains(name);

  Map<String, dynamic> _currentArgs() => {
    ...(_form.currentState?.values ?? _args),
    ...(_advancedForm.currentState?.values ?? _advancedArgs),
  };

  /// A call is "live" when the tool can act on the outside world and dry-run is not explicitly on.
  bool _isLive(ToolSpec t, Map<String, dynamic> args) =>
      (t.destructive || args['auto_apply'] == true) && args['dry_run'] != true;

  Future<bool> _confirmLive(ToolSpec t, {List<String> unlinked = const []}) async {
    final warn = unlinked.isEmpty
        ? ''
        : '\n\nWarning: Not linked yet: ${unlinked.join(', ')}. Applications on unlinked platforms will be skipped until you sign in.';
    return await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(
            icon: const Icon(Icons.warning_amber_rounded),
            title: const Text('Run for real?'),
            content: Text(
              '${t.title} may submit applications or send emails from your account.\n\n'
              'The server still enforces your daily caps, suppression list and the profile safety switch.$warn',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(c, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(c, true),
                child: const Text('Run live'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _run(ToolSpec t) async {
    if (_busy) return;
    if (!(_form.currentState?.validate() ?? true)) return;
    if (_multiBoard && _boards.isEmpty) {
      setState(() => _error = 'Choose at least one job board.');
      return;
    }
    final args = Map<String, dynamic>.of(_currentArgs());
    if (t.name == 'find_hr_emails' &&
        !const ['country', 'state', 'city'].any(
          (field) =>
              args[field] is String &&
              (args[field] as String).trim().isNotEmpty,
        )) {
      setState(() {
        _result = null;
        _error = 'Enter at least one location: country, state or city.';
      });
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final errorContext = _errorCard.currentContext;
        if (mounted && errorContext != null) {
          Scrollable.ensureVisible(errorContext);
        }
      });
      return;
    }
    final unlinked = <String>[];
    if (t.name == 'autopilot_run' && _isLive(t, args)) {
      final acct = ref.read(accountsProvider).asData?.value;
      if (acct != null) {
        final platMap = (acct['platforms'] as Map?) ?? const {};
        final rawPlats = args['platforms'];
        final selected = rawPlats is List && rawPlats.isNotEmpty
            ? rawPlats.map((e) => '$e'.toLowerCase()).toList()
            : const ['linkedin', 'naukri'];
        for (final p in selected) {
          if (const {'linkedin', 'naukri'}.contains(p) && platMap[p] != true) {
            unlinked.add(p == 'linkedin' ? 'LinkedIn' : 'Naukri');
          }
        }
      }
    }
    if (_isLive(t, args) && !await _confirmLive(t, unlinked: unlinked)) return;
    if (!mounted) return;
    setState(() {
      _busy = true;
      _error = null;
      _result = null;
      _boardResults.clear();
    });
    try {
      // Preview Autopilot otherwise accepts a run which immediately stops.
      if (t.name == 'autopilot_run' && args['dry_run'] != false) {
        final status = await ref.refresh(statusProvider.future);
        if (!mounted) return;
        if ((status['autopilot'] as Map?)?['stopped'] == true) {
          throw ApiException('Applications are paused.');
        }
      }
      if (_multiBoard) {
        for (final board in _boardOptions(t).where(_boards.contains)) {
          final r = await requireClientFrom(
            ref,
          ).call(t.name, {...args, 'platform': board});
          if (!mounted) return;
          if (r.isError && stopRefusalMessage(r.error) != null) {
            throw ApiException(r.error!);
          }
          setState(() => _boardResults[board] = r);
          // Refresh after every board, so a later failure never hides the
          // runs that already started.
          if (r.runId != null) {
            ref.invalidate(runsProvider);
            ref.invalidate(queueProvider);
          }
        }
        return;
      }
      final r = await requireClientFrom(ref).call(t.name, args);
      if (!mounted) return;
      if (r.isError && stopRefusalMessage(r.error) != null) {
        throw ApiException(r.error!);
      }
      setState(() => _result = r);
      if (r.runId != null) {
        ref.invalidate(runsProvider);
        ref.invalidate(queueProvider);
      }
      if (const {
        'autopilot_stop',
        'login_platform',
        'suppress_contact',
        'add_hr_contact',
      }.contains(t.name)) {
        ref.invalidate(statusProvider);
      }
    } catch (e) {
      if (mounted) {
        final stop = stopRefusalMessage(e);
        setState(() => _error = stop ?? e);
        if (stop != null) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            final errorContext = _errorCard.currentContext;
            if (mounted && errorContext != null) {
              Scrollable.ensureVisible(errorContext);
            }
          });
        }
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.name == 'verify_resume_pdf') {
      return const ResumeAtsScreen();
    }
    final tools = ref.watch(toolsProvider);
    return Scaffold(
      appBar: AppBar(title: Text(toolTitle(widget.name))),
      body: ContentFrame(
        maxWidth: 960,
        child: AsyncBody<List<ToolSpec>>(
          value: tools,
          onRetry: () => ref.invalidate(toolsProvider),
        data: (list) {
          final t = list.where((x) => x.name == widget.name).firstOrNull;
          if (t == null) {
            return Center(child: Text('Unknown tool ${widget.name}'));
          }
          final basic = <String, Map<String, dynamic>>{};
          final advanced = <String, Map<String, dynamic>>{};
          t.properties.forEach((name, p) {
            if (_multiBoard && name == 'platform') return;
            (_isAdvanced(name, p, t.required) ? advanced : basic)[name] = p;
          });
          final required = [
            for (final r in t.required)
              if (!(_multiBoard && r == 'platform')) r,
          ];
          final accountsAsync = widget.name == 'autopilot_run'
              ? ref.watch(accountsProvider)
              : null;
          if (widget.name == 'autopilot_run' &&
              !_platformsPreselected &&
              !_platformsTouched &&
              !_hasInitialPlatforms &&
              accountsAsync != null &&
              accountsAsync.asData != null) {
            final platMap =
                (accountsAsync.asData!.value['platforms'] as Map?) ?? const {};
            final enumVals =
                ((t.properties['platforms']?['items'] as Map?)?['enum']
                        as List?)
                    ?.map((e) => '$e')
                    .toList();
            if (enumVals != null && enumVals.isNotEmpty) {
              final preselected = [
                for (final id in orderedPlatformIds(platMap))
                  if (platMap[id] == true && enumVals.contains(id)) id,
              ];
              _platformsPreselected = true;
              if (preselected.isNotEmpty) {
                if (_form.currentState == null) {
                  _initialPlatformsOverride = preselected;
                } else {
                  WidgetsBinding.instance.addPostFrameCallback((_) {
                    if (!mounted || _platformsTouched) return;
                    _form.currentState?.setDefaultValue(
                      'platforms',
                      preselected,
                    );
                  });
                }
              }
            }
          }
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              DecoratedBox(
                decoration: BoxDecoration(
                  border: BorderDirectional(
                    start: BorderSide(color: AppTheme.primaryOf(context), width: 3),
                  ),
                ),
                child: Padding(
                  padding: const EdgeInsetsDirectional.only(start: 10),
                  child: Text(
                    t.plainDescription,
                    style: Theme.of(context).textTheme.bodyMedium,
                  ),
                ),
              ),
              if (t.readOnly || t.destructive) ...[
                const SizedBox(height: 4),
                Wrap(
                  spacing: 8,
                  children: [
                    if (t.readOnly)
                      const Chip(
                        avatar: Icon(Icons.visibility, size: 16),
                        label: Text('Read-only'),
                      ),
                    if (t.destructive)
                      const Chip(
                        avatar: Icon(Icons.bolt, size: 16),
                        label: Text('Can act on your accounts'),
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 10),
              if (_multiBoard) ...[
                BoardBar(
                  boards: _boardOptions(t),
                  selected: _boards,
                  onChanged: (next) => setState(() {
                    _boards
                      ..clear()
                      ..addAll(next);
                    if (_error == 'Choose at least one job board.') {
                      _error = null;
                    }
                  }),
                ),
                const SizedBox(height: 12),
              ],
              if (widget.name == 'autopilot_run')
                const Padding(
                  padding: EdgeInsets.only(bottom: 12),
                  child: InfoNotice(
                    message: 'Dry Run below controls this manual run only. Scheduled runs use their saved mode or the profile default. Review your profile and schedule separately.',
                    icon: Icons.info_outline,
                  ),
                ),
              SchemaForm(
                key: _form,
                properties: basic,
                required: required,
                initial: _initialPlatformsOverride == null
                    ? widget.initial
                    : {
                        ...widget.initial,
                        'platforms': _initialPlatformsOverride,
                      },
                optionLabel: widget.name == 'autopilot_run'
                    ? (field, value) =>
                          field == 'platforms' ? boardLabel(value) : value
                    : null,
                onUserChanged: widget.name == 'autopilot_run'
                    ? (field) {
                        if (field == 'platforms') _platformsTouched = true;
                      }
                    : null,
                onChanged: (v) => _args = v,
              ),
              if (advanced.isNotEmpty)
                ExpansionTile(
                  key: const ValueKey('tool-advanced-options'),
                  tilePadding: EdgeInsets.zero,
                  title: const Text('Advanced options'),
                  subtitle: const Text(
                    'Technical settings. The defaults are safe.',
                  ),
                  maintainState: true,
                  children: [
                    SchemaForm(
                      key: _advancedForm,
                      properties: advanced,
                      required: const [],
                      initial: widget.initial,
                      onChanged: (v) => _advancedArgs = v,
                    ),
                  ],
                ),
              const SizedBox(height: 8),
              FilledButton.icon(
                onPressed: _busy ? null : () => _run(t),
                icon: _busy
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.play_arrow),
                label: Text(_busy ? 'Running…' : 'Run'),
              ),
              const SizedBox(height: 16),
              if (_error != null)
                Card(
                  key: _errorCard,
                  color: Theme.of(context).colorScheme.errorContainer,
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Text('$_error'),
                  ),
                ),
              if (_result != null) ..._resultWidgets(_result!),
              for (final e in _boardResults.entries) ...[
                Padding(
                  padding: const EdgeInsets.only(top: 8, bottom: 4),
                  child: Text(
                    boardLabel(e.key),
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                ),
                ..._resultWidgets(e.value, platform: e.key),
              ],
              if (widget.name == 'autopilot_run')
                _AutopilotAccountsCard(accountsAsync: accountsAsync!),
              ],
            );
          },
        ),
      ),
    );
  }

  List<Widget> _resultWidgets(ToolResult r, {String? platform}) {
    final res = r.result;
    final emailCheck = r.tool == 'verify_email' && !r.isError;
    final emailResult = emailCheck && res is Map ? res['result'] : null;
    final emailVerdict = switch (emailResult) {
      'valid' => 'Deliverable',
      'no_mx' => 'Not deliverable: no mail server',
      'invalid' => 'Not deliverable: mailbox rejected',
      'bad_syntax' => 'Invalid email address syntax.',
      'catch_all' => 'Risky: catch-all domain',
      _ => 'Unknown: mailbox could not be verified',
    };
    final rejected = r.isError ||
        const {'bad_syntax', 'no_mx', 'invalid'}.contains(emailResult);
    final uncertain = emailCheck && !rejected && emailResult != 'valid';
    final remote = res is Map ? res['remote_browser_url'] as String? : null;
    final needsProfile =
        (r.error ?? '').contains('confirmed_by_user') ||
        (r.error ?? '').contains('profile.yaml is missing');
    return [
      Row(
        children: [
          Icon(
            rejected
                ? Icons.error_outline
                : uncertain
                ? Icons.info_outline
                : Icons.check_circle_outline,
            color: rejected
                ? Theme.of(context).colorScheme.error
                : uncertain
                ? AppTheme.warnOf(context)
                : AppTheme.primaryOf(context),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              needsProfile
                  ? 'Live request blocked. No preview was started instead. Review and confirm your profile before retrying.'
                  : r.isError
                  ? (r.error ?? 'Tool reported an error')
                  : emailCheck
                  ? emailVerdict
                  : r.runId != null
                  ? (r.tool == 'find_hr_emails'
                        ? 'Contact discovery accepted'
                        : res is Map && res['dry_run'] is bool
                        ? (res['dry_run'] == true
                              ? 'Preview task accepted'
                              : 'Live task accepted')
                        : 'Task accepted')
                  : 'Finished',
            ),
          ),
        ],
      ),
      if (emailCheck && res is Map && res['suppressed'] == true)
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 8),
          child: Text('This address is on your do-not-email list.'),
        ),
      if (needsProfile)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: FilledButton.icon(
            onPressed: () async {
              await context.push('/settings/profile');
              if (!mounted) return;
              ref.invalidate(statusProvider);
            },
            icon: const Icon(Icons.manage_accounts_outlined),
            label: const Text('Review profile & enable live actions'),
          ),
        ),
      if (res is Map && res['note'] != null)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Text('${res['note']}'),
        ),
      if (r.isError && '${r.error}'.contains('login'))
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: FilledButton.icon(
            onPressed: () => context.push(
              '/tools/login_platform',
              extra: {
                if ((platform ?? _args['platform']) is String)
                  'platform': platform ?? _args['platform'],
              },
            ),
            icon: const Icon(Icons.link_rounded),
            label: const Text('Link the account now'),
          ),
        ),
      if (r.runId != null)
        FilledButton.tonalIcon(
          onPressed: () =>
              context.push('/runs/${Uri.encodeComponent(r.runId!)}'),
          icon: const Icon(Icons.terminal),
          label: const Text('Follow live log'),
        ),
      if (remote != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: OutlinedButton.icon(
            onPressed: () => launchUrl(
              Uri.parse(remote),
              mode: LaunchMode.externalApplication,
            ),
            icon: const Icon(Icons.open_in_browser),
            label: const Text('Open remote browser to log in'),
          ),
        ),
      const SizedBox(height: 8),
      ExpansionTile(
        title: const Text('Technical response'),
        children: [JsonView(res)],
      ),
    ];
  }
}

/// Boards offered by the server's apply_jobs schema, in its order.
List<String> _boardOptions(ToolSpec t) {
  final values = (t.properties['platform']?['enum'] as List?)
      ?.map((e) => '$e')
      .toList();
  return values == null || values.isEmpty
      ? const ['linkedin', 'naukri', 'indeed']
      : values;
}

const _platformOrder = ['linkedin', 'naukri', 'indeed'];

List<String> orderedPlatformIds(Map platMap) {
  final keys = platMap.keys.map((e) => '$e').toList();
  final result = <String>[
    for (final id in _platformOrder)
      if (keys.contains(id)) id,
  ];
  for (final id in keys) {
    if (!result.contains(id)) result.add(id);
  }
  return result;
}

String boardLabel(String id) => switch (id) {
  'linkedin' => 'LinkedIn',
  'naukri' => 'Naukri',
  'indeed' => 'Indeed',
  'glassdoor' => 'Glassdoor',
  _ => id.isEmpty ? id : id[0].toUpperCase() + id.substring(1),
};

/// Scrollable multi-select of job boards with an "All" toggle.
class BoardBar extends StatelessWidget {
  const BoardBar({
    super.key,
    required this.boards,
    required this.selected,
    required this.onChanged,
  });
  final List<String> boards;
  final Set<String> selected;
  final ValueChanged<Set<String>> onChanged;

  @override
  Widget build(BuildContext context) {
    final all = boards.every(selected.contains);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Job boards', style: Theme.of(context).textTheme.titleSmall),
        const SizedBox(height: 6),
        SingleChildScrollView(
          key: const ValueKey('apply-board-bar'),
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              FilterChip(
                key: const ValueKey('apply-board:all'),
                label: const Text('All'),
                selected: all,
                onSelected: (on) =>
                    onChanged(on ? boards.toSet() : <String>{}),
              ),
              for (final b in boards) ...[
                const SizedBox(width: 8),
                FilterChip(
                  key: ValueKey('apply-board:$b'),
                  label: Text(boardLabel(b)),
                  selected: selected.contains(b),
                  onSelected: (on) {
                    final next = {...selected};
                    on ? next.add(b) : next.remove(b);
                    onChanged(next);
                  },
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _AutopilotAccountsCard extends StatelessWidget {
  const _AutopilotAccountsCard({required this.accountsAsync});
  final AsyncValue<Map<String, dynamic>> accountsAsync;

  @override
  Widget build(BuildContext context) {
    final platforms = (accountsAsync.asData?.value['platforms'] as Map?) ?? const {};
    final ids = orderedPlatformIds(platforms);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Wrap(
        spacing: 8,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text(
            'Linked accounts',
            style: Theme.of(context).textTheme.labelMedium,
          ),
          for (final id in ids) ...[
            Builder(
              builder: (context) {
                final linked = platforms[id] == true;
                return ActionChip(
                  avatar: Icon(
                    linked
                        ? Icons.check_circle_outline_rounded
                        : Icons.error_outline_rounded,
                    size: 16,
                    color: linked
                        ? AppTheme.successOf(context)
                        : AppTheme.warnOf(context),
                  ),
                  label: Text(
                    '${boardLabel(id)}: ${linked ? 'Linked' : 'Not linked'}',
                  ),
                  visualDensity: VisualDensity.compact,
                  onPressed: linked
                      ? null
                      : () => context.push(
                          '/tools/login_platform',
                          extra: {'platform': id},
                        ),
                );
              },
            ),
          ],
        ],
      ),
    );
  }
}

ApiClient requireClientFrom(WidgetRef ref) {
  final c = ref.read(clientProvider);
  if (c == null) throw ApiException('Server not configured - open Settings');
  return c;
}
