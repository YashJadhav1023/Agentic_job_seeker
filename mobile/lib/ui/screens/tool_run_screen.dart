import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../models/tool_spec.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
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

  Future<bool> _confirmLive(
    ToolSpec t, {
    List<String> unlinked = const [],
  }) async {
    final warn = unlinked.isEmpty
        ? ''
        : '\n\nWarning: Not linked yet: ${unlinked.join(', ')}. Applications on unlinked platforms will be skipped until you sign in.';
    return await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(
            icon: const LucideIcon('octagon-alert', size: 26),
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

  /// Null when the tool has no practice mode. Before the form reports its
  /// first values this is the form's own starting value.
  bool? _practice(ToolSpec t) {
    final p = t.properties['dry_run'];
    if (p == null) return null;
    final value = _args.isEmpty
        ? widget.initial['dry_run'] ?? p['default'] ?? true
        : _args['dry_run'];
    return value == true;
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
          final r = await requireClientFrom(ref)
              .call(t.name, {...args, 'platform': board});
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
              return Center(
                child: Text('This app does not know the tool ${widget.name}.'),
              );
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
                  (accountsAsync.asData!.value['platforms'] as Map?) ??
                  const {};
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
            final practice = _practice(t);
            return ListView(
              padding: nrPagePadding(context, top: 4),
              children: [
                Text(
                  toolSummary(t),
                  style: nrText(
                    context,
                    size: 15,
                    color: AppTheme.textSecondaryOf(context),
                  ),
                ),
                if (t.readOnly || t.destructive) ...[
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      if (t.readOnly)
                        const NrStatusPill('Only looks things up', icon: 'eye'),
                      if (t.destructive)
                        const NrStatusPill(
                          'Can act on your accounts',
                          icon: 'zap',
                        ),
                    ],
                  ),
                ],
                const SizedBox(height: 24),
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
                  const SizedBox(height: 16),
                ],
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
                  onChanged: (v) {
                    final before = _practice(t);
                    _args = v;
                    // The button says whether this is practice or real.
                    if (_practice(t) != before) setState(() {});
                  },
                ),
                if (widget.name == 'autopilot_run')
                  Padding(
                    padding: const EdgeInsets.only(bottom: 16),
                    child: Text(
                      'Practice mode here is only for this run. Scheduled runs keep their own setting.',
                      style: nrText(
                        context,
                        size: 13,
                        color: AppTheme.textMutedOf(context),
                      ),
                    ),
                  ),
                if (advanced.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 16),
                    child: Material(
                      color: AppTheme.softOf(context),
                      borderRadius: BorderRadius.circular(
                        AppTheme.radiusObject,
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: ExpansionTile(
                        key: const ValueKey('tool-advanced-options'),
                        shape: const Border(),
                        collapsedShape: const Border(),
                        title: const Text('Advanced'),
                        subtitle: const Text(
                          'Technical settings. The starting values are safe.',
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
                    ),
                  ),
                NrButton(
                  key: const ValueKey('tool-run'),
                  label: _busy
                      ? 'Running…'
                      : switch (practice) {
                          true => 'Start practice run',
                          false => 'Start for real',
                          null => 'Start now',
                        },
                  icon: 'play',
                  busy: _busy,
                  onPressed: () => _run(t),
                ),
                if (_error != null)
                  Padding(
                    key: _errorCard,
                    padding: const EdgeInsets.only(top: 16),
                    child: _ResultBlock(
                      tone: NrTone.danger,
                      icon: 'circle-alert',
                      title: '$_error',
                    ),
                  ),
                if (_result != null) ..._resultWidgets(_result!),
                for (final e in _boardResults.entries) ...[
                  Padding(
                    padding: const EdgeInsets.only(top: 24),
                    child: NrSectionTitle(boardLabel(e.key)),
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
    final rejected =
        r.isError ||
        const {'bad_syntax', 'no_mx', 'invalid'}.contains(emailResult);
    final uncertain = emailCheck && !rejected && emailResult != 'valid';
    final remote = res is Map ? res['remote_browser_url'] as String? : null;
    final needsProfile =
        (r.error ?? '').contains('confirmed_by_user') ||
        (r.error ?? '').contains('profile.yaml is missing');
    final title = needsProfile
        ? 'Live request blocked. No practice run was started instead. Review and confirm your profile before retrying.'
        : r.isError
        ? (r.error ?? 'The task reported an error')
        : emailCheck
        ? emailVerdict
        : r.runId != null
        ? (r.tool == 'find_hr_emails'
              ? 'Contact search accepted'
              : res is Map && res['dry_run'] is bool
              ? (res['dry_run'] == true
                    ? 'Practice run accepted'
                    : 'Real run accepted')
              : 'Task accepted')
        : 'Finished';
    return [
      const SizedBox(height: 16),
      _ResultBlock(
        tone: rejected
            ? NrTone.danger
            : emailResult == 'valid'
            ? NrTone.success
            : uncertain
            ? NrTone.neutral
            : NrTone.info,
        icon: rejected
            ? 'circle-alert'
            : uncertain
            ? 'info'
            : 'circle-check',
        title: title,
        notes: [
          if (emailCheck && res is Map && res['suppressed'] == true)
            'This address is on your do-not-email list.',
          if (res is Map && res['note'] != null) '${res['note']}',
        ],
      ),
      const SizedBox(height: 12),
      if (needsProfile)
        _next(
          NrButton(
            label: 'Review profile & enable live actions',
            icon: 'user',
            onPressed: () async {
              await context.push('/settings/profile');
              if (!mounted) return;
              ref.invalidate(statusProvider);
            },
          ),
        ),
      if (r.isError && '${r.error}'.contains('login'))
        _next(
          NrButton(
            label: 'Link the account now',
            icon: 'link',
            onPressed: () => context.push(
              '/tools/login_platform',
              extra: {
                if ((platform ?? _args['platform']) is String)
                  'platform': platform ?? _args['platform'],
              },
            ),
          ),
        ),
      if (r.runId != null)
        _next(
          NrButton(
            label: 'See progress',
            icon: 'activity',
            kind: NrButtonKind.tonal,
            onPressed: () =>
                context.push('/runs/${Uri.encodeComponent(r.runId!)}'),
          ),
        ),
      if (remote != null)
        _next(
          NrButton(
            label: 'Open remote browser to log in',
            icon: 'external-link',
            kind: NrButtonKind.tonal,
            onPressed: () => launchUrl(
              Uri.parse(remote),
              mode: LaunchMode.externalApplication,
            ),
          ),
        ),
      NrGroup(
        children: [
          NrDisclosure(
            title: 'Technical response',
            childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
            children: [JsonView(res)],
          ),
        ],
      ),
    ];
  }

  static Widget _next(Widget button) =>
      Padding(padding: const EdgeInsets.only(bottom: 12), child: button);
}

/// What came back, on a fill that says how it went.
class _ResultBlock extends StatelessWidget {
  const _ResultBlock({
    required this.tone,
    required this.icon,
    required this.title,
    this.notes = const [],
  });
  final NrTone tone;
  final String icon;
  final String title;
  final List<String> notes;

  @override
  Widget build(BuildContext context) {
    final (fill, ink) = nrToneColors(context, tone);
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            LucideIcon(icon, size: 21, color: ink),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: nrText(
                      context,
                      size: 15,
                      weight: FontWeight.w600,
                      color: ink,
                    ),
                  ),
                  for (final note in notes)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        note,
                        style: nrText(
                          context,
                          size: 14,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The tool's plain description in the words the switch below it uses.
String toolSummary(ToolSpec t) => t.plainDescription.replaceAll(
  'Preview only is on by default',
  'Practice mode is on by default',
);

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
        const NrSectionTitle('Where to apply', size: 16),
        const SizedBox(height: 4),
        SingleChildScrollView(
          key: const ValueKey('apply-board-bar'),
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              FilterChip(
                key: const ValueKey('apply-board:all'),
                label: const Text('All'),
                selected: all,
                onSelected: (on) => onChanged(on ? boards.toSet() : <String>{}),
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

/// "Linked", or "Not linked" with a chevron because the row opens sign-in.
class LinkState extends StatelessWidget {
  const LinkState(this.linked, {super.key});
  final bool linked;

  @override
  Widget build(BuildContext context) {
    final color = linked
        ? AppTheme.textMutedOf(context)
        : AppTheme.warnOf(context);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          linked ? 'Linked' : 'Not linked',
          style: nrText(
            context,
            size: 14,
            weight: linked ? FontWeight.w400 : FontWeight.w600,
            color: color,
          ),
        ),
        if (!linked) ...[
          const SizedBox(width: 4),
          LucideIcon('chevron-right', size: 18, color: color),
        ],
      ],
    );
  }
}

class _AutopilotAccountsCard extends StatelessWidget {
  const _AutopilotAccountsCard({required this.accountsAsync});
  final AsyncValue<Map<String, dynamic>> accountsAsync;

  @override
  Widget build(BuildContext context) {
    final platforms =
        (accountsAsync.asData?.value['platforms'] as Map?) ?? const {};
    final ids = orderedPlatformIds(platforms);
    if (ids.isEmpty) return const SizedBox.shrink();
    return NrSection(
      title: 'Linked accounts',
      child: NrGroup(
        children: [
          for (final id in ids)
            NrListRow(
              key: ValueKey('autopilot-account:$id'),
              title: boardLabel(id),
              leading: LucideIcon(
                platforms[id] == true ? 'circle-check' : 'circle-alert',
                size: 21,
                color: platforms[id] == true
                    ? AppTheme.successOf(context)
                    : AppTheme.warnOf(context),
              ),
              trailing: LinkState(platforms[id] == true),
              onTap: platforms[id] == true
                  ? null
                  : () => context.push(
                      '/tools/login_platform',
                      extra: {'platform': id},
                    ),
            ),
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
