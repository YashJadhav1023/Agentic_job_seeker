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
import 'feature_menu_screen.dart' show setAutomatedRuns;
import 'resume_ats_screen.dart';
import 'site_logins_screen.dart'
    show SiteLoginState, StateWords, siteLoginWords;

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
  final _scroll = ScrollController();
  Map<String, dynamic> _args = {};
  Map<String, dynamic> _advancedArgs = {};
  bool _busy = false;
  ToolResult? _result;
  Object? _error;
  bool _platformsPreselected = false;
  bool _platformsTouched = false;

  /// "Start applying" has its own page for this tool. Fields, defaults, checks
  /// and the request are the same as in the generated form.
  bool get _starting => widget.name == 'autopilot_run';

  /// What is chosen on that page. Null until the tool is known.
  Map<String, dynamic>? _start;
  bool _moreOpen = false;
  bool _turningOn = false;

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

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  Map<String, dynamic> _currentArgs() => {
    if (_starting)
      for (final MapEntry(:key, :value) in (_start ?? const {}).entries)
        if (value != null && !(value is List && value.isEmpty)) key: value,
    if (!_starting) ...(_form.currentState?.values ?? _args),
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
            scrollable: true,
            icon: const LucideIcon('octagon-alert', size: s24),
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
    if (_starting) return _start?['dry_run'] == true;
    final value = _args.isEmpty
        ? widget.initial['dry_run'] ?? p['default'] ?? true
        : _args['dry_run'];
    return value == true;
  }

  Future<void> _run(ToolSpec t) async {
    if (_busy) return;
    if (!(_form.currentState?.validate() ?? true)) return;
    if (!(_advancedForm.currentState?.validate() ?? true)) {
      setState(() => _moreOpen = true);
      return;
    }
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
      if (mounted) {
        setState(() => _busy = false);
        // The answer stands above the choices on the start page.
        if (_starting && _scroll.hasClients) _scroll.jumpTo(0);
      }
    }
  }

  Future<void> _turnOn() async {
    if (_turningOn) return;
    setState(() => _turningOn = true);
    try {
      await setAutomatedRuns(ref, true);
      if (!mounted) return;
      ref.invalidate(statusProvider);
      setState(() => _error = null);
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$error')));
      }
    } finally {
      if (mounted) setState(() => _turningOn = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.name == 'verify_resume_pdf') {
      return const ResumeAtsScreen();
    }
    final tools = ref.watch(toolsProvider);
    final tool = tools.value
        ?.where((candidate) => candidate.name == widget.name)
        .firstOrNull;
    if (_starting) return _startPage(context, tools, tool);
    return Scaffold(
      body: NrPage(
        controller: _scroll,
        header: NrHeader(title: toolTitle(widget.name)),
        children: _loaded(tools, tool, (t) => _toolForm(context, t)),
      ),
    );
  }

  /// The page while the list of tools loads, fails or does not know this one.
  List<Widget> _loaded(
    AsyncValue<List<ToolSpec>> tools,
    ToolSpec? tool,
    List<Widget> Function(ToolSpec) data,
  ) => tools.when(
    skipLoadingOnRefresh: true,
    loading: () => const [NrSkeletonList(padding: EdgeInsets.zero)],
    error: (error, _) => [
      ErrorPanel(error: error, onRetry: () => ref.invalidate(toolsProvider)),
    ],
    data: (_) => tool == null
        ? [Text('This app does not know the tool ${widget.name}.')]
        : data(tool),
  );

  /// The fields of a tool in its simple and its technical part.
  (Map<String, Map<String, dynamic>>, Map<String, Map<String, dynamic>>)
  _fields(ToolSpec t) {
    final basic = <String, Map<String, dynamic>>{};
    final advanced = <String, Map<String, dynamic>>{};
    t.properties.forEach((name, p) {
      if (_multiBoard && name == 'platform') return;
      (_isAdvanced(name, p, t.required) ? advanced : basic)[name] = p;
    });
    return (basic, advanced);
  }

  List<Widget> _errorBlock() => [
    if (_error != null)
      Padding(
        key: _errorCard,
        padding: const EdgeInsets.symmetric(vertical: s8),
        child: _ResultBlock(
          tone: NrTone.danger,
          icon: 'circle-alert',
          title: '$_error',
        ),
      ),
  ];

  /// The form of any other tool. In one column, so that nothing typed is lost
  /// when it scrolls away.
  List<Widget> _toolForm(BuildContext context, ToolSpec t) {
    final (basic, advanced) = _fields(t);
    final required = [
      for (final r in t.required)
        if (!(_multiBoard && r == 'platform')) r,
    ];
    final practice = _practice(t);
    // Practice is explained at its switch.
    final description = practice == null
        ? t.plainDescription
        : t.plainDescription
              .replaceAll(
                RegExp(r'\s*Practice mode is on by default[^.]*\.'),
                '',
              )
              .trim();
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    Widget fact(String icon, String text) => Padding(
      padding: const EdgeInsets.only(top: s8),
      child: Row(
        children: [
          LucideIcon(icon, size: s16, color: AppTheme.textSecondaryOf(context)),
          const SizedBox(width: s8),
          Expanded(child: Text(text, style: small)),
        ],
      ),
    );
    return [
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(description, style: nrType(context, NrType.text)),
          if (t.readOnly) fact('eye', 'Only looks things up'),
          if (t.destructive) fact('zap', 'Can act on your accounts'),
          const SizedBox(height: nrBlockGap),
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
            const SizedBox(height: nrBlockGap),
          ],
          SchemaForm(
            key: _form,
            properties: basic,
            required: required,
            initial: widget.initial,
            onChanged: (v) {
              final before = _practice(t);
              _args = v;
              // The button says whether this is practice or real.
              if (_practice(t) != before) setState(() {});
            },
          ),
          if (advanced.isNotEmpty) ...[
            _MoreOptions(
              title: 'Advanced',
              subtitle: 'Technical settings. The starting values are safe.',
              open: _moreOpen,
              onToggle: () => setState(() => _moreOpen = !_moreOpen),
              child: SchemaForm(
                key: _advancedForm,
                properties: advanced,
                required: const [],
                initial: widget.initial,
                grouped: false,
                onChanged: (v) => _advancedArgs = v,
              ),
            ),
            const SizedBox(height: nrBlockGap),
          ],
          if (practice == false && t.destructive) ...[
            const InfoNotice(
              attention: true,
              message:
                  'This can send real applications and emails. Your daily '
                  'limits and blocked list still apply.',
            ),
            const SizedBox(height: nrBlockGap),
          ],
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
          ..._errorBlock(),
          if (_result != null) ..._resultWidgets(_result!),
          for (final e in _boardResults.entries)
            NrSection(
              title: boardLabel(e.key),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: _resultWidgets(e.value, platform: e.key),
              ),
            ),
        ],
      ),
    ];
  }

  // -------------------------------------------------------------------------
  // Start applying

  static const _startSwitches = {
    'discover': ('Find new jobs', 'search', NrTint.jobs),
    'apply': ('Apply', 'briefcase', NrTint.jobs),
    'email': ('Email recruiters', 'mail', NrTint.people),
  };

  List<String> _siteIds(ToolSpec t) => [
    for (final e
        in ((t.properties['platforms']?['items'] as Map?)?['enum'] as List?) ??
            const [])
      '$e',
  ];

  void _prepareStart(ToolSpec t, AsyncValue<Map<String, dynamic>> accounts) {
    _start ??= {
      for (final name in ['dry_run', 'platforms', ..._startSwitches.keys])
        if (t.properties[name] case final p?)
          name:
              widget.initial[name] ??
              p['default'] ??
              // An omitted dry_run must never look like a live request.
              (name == 'dry_run' ? true : null),
    };
    final platforms = accounts.asData?.value['platforms'];
    if (_platformsPreselected ||
        _platformsTouched ||
        _hasInitialPlatforms ||
        accounts.asData == null) {
      return;
    }
    final offered = _siteIds(t);
    if (offered.isEmpty) return;
    _platformsPreselected = true;
    final linked = [
      for (final id in orderedPlatformIds(platforms is Map ? platforms : {}))
        if ((platforms as Map)[id] == true && offered.contains(id)) id,
    ];
    if (linked.isNotEmpty) _start!['platforms'] = linked;
  }

  Set<String> get _sites => {
    for (final id in (_start?['platforms'] as List?) ?? const []) '$id',
  };

  Widget _startPage(
    BuildContext context,
    AsyncValue<List<ToolSpec>> tools,
    ToolSpec? tool,
  ) {
    final accounts = ref.watch(accountsProvider);
    final status = ref.watch(statusProvider);
    final off = (status.value?['autopilot'] as Map?)?['stopped'] == true;
    if (tool != null) _prepareStart(tool, accounts);
    final practice = tool == null ? null : _practice(tool);
    final sentence = off
        ? 'Automatic mode is off. Nothing can start, not even practice.'
        : 'Only this time. Start times keep their own setting.';
    final pinned = !nrVeryLargeText(context);
    return Scaffold(
      extendBody: true,
      body: NrPage(
        controller: _scroll,
        header: const NrHeader(title: 'Start applying'),
        children: _loaded(
          tools,
          tool,
          (t) => [
            // Large text needs the bar for the button alone. What stops the
            // start is said first, what only explains it last.
            if (!pinned && off) ...[
              Text(
                sentence,
                style: nrType(context, NrType.small, strong: true),
              ),
              const SizedBox(height: nrBlockGap),
            ],
            _startForm(context, t, accounts, status.value),
            if (!pinned && !off) ...[
              const SizedBox(height: nrBlockGap),
              Text(sentence, style: nrType(context, NrType.small)),
            ],
          ],
        ),
      ),
      bottomNavigationBar: tool == null
          ? null
          : NrActionBar(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (pinned) ...[
                    Text(
                      sentence,
                      textAlign: TextAlign.center,
                      style: nrType(context, NrType.small, strong: off),
                    ),
                    const SizedBox(height: s16),
                  ],
                  if (off)
                    NrButton(
                      key: const ValueKey('start-turn-on'),
                      label: 'Turn on automatic mode',
                      busy: _turningOn,
                      onPressed: _turnOn,
                    )
                  else
                    NrButton(
                      key: const ValueKey('tool-run'),
                      label: _busy
                          ? 'Running…'
                          : practice == false
                          ? 'Start for real'
                          : 'Start practice',
                      icon: 'play',
                      busy: _busy,
                      onPressed: () => _run(tool),
                    ),
                ],
              ),
            ),
    );
  }

  Widget _startForm(
    BuildContext context,
    ToolSpec t,
    AsyncValue<Map<String, dynamic>> accounts,
    Map<String, dynamic>? status,
  ) {
    final (basic, advanced) = _fields(t);
    final own = {'dry_run', 'platforms', ..._startSwitches.keys};
    final more = {
      for (final MapEntry(:key, :value) in {...basic, ...advanced}.entries)
        if (!own.contains(key)) key: value,
    };
    final sites = _siteIds(t);
    final switches = [
      for (final e in _startSwitches.entries)
        if (t.properties.containsKey(e.key)) e,
    ];
    final notAllowed = status?['real_actions_allowed'] == false;
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    final phone = [
      for (final id in sites)
        if (id == 'naukri' || id == 'indeed') boardLabel(id),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_error != null || _result != null) ...[
          ..._errorBlock(),
          if (_result != null) ..._resultWidgets(_result!),
          const SizedBox(height: nrBlockGap),
        ],
        if (t.properties.containsKey('dry_run'))
          NrCard(
            child: NrChoiceGrid<bool>(
              choices: [
                const NrChoice(
                  true,
                  'Practice',
                  detail: 'Finds jobs and drafts emails. Nothing is sent.',
                  icon: 'shield-check',
                  key: ValueKey('start-mode:practice'),
                ),
                NrChoice(
                  false,
                  'For real',
                  detail: notAllowed
                      ? 'Not allowed yet. Tap to change this in Profile.'
                      : 'Applies and emails recruiters, up to your daily limits.',
                  icon: 'send',
                  key: const ValueKey('start-mode:real'),
                ),
              ],
              selected: {_start!['dry_run'] == true},
              onSelected: (practice) async {
                if (!practice && notAllowed) {
                  await context.push('/settings/profile?section=sending');
                  if (mounted) ref.invalidate(statusProvider);
                  return;
                }
                setState(() => _start!['dry_run'] = practice);
              },
            ),
          ),
        if (sites.isNotEmpty)
          NrSection(
            title: 'Where',
            child: NrCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  LayoutBuilder(
                    builder: (context, box) {
                      final boxes = [
                        for (final id in sites)
                          SiteChoice(
                            key: ValueKey('start-site:$id'),
                            label: boardLabel(id),
                            selected: _sites.contains(id),
                            onTap: () => setState(() {
                              _platformsTouched = true;
                              final next = _sites;
                              if (!next.remove(id)) next.add(id);
                              _start!['platforms'] = [
                                for (final s in sites)
                                  if (next.contains(s)) s,
                              ];
                            }),
                          ),
                      ];
                      final beside = SiteChoice.threeFit(
                        context,
                        box.maxWidth,
                        [for (final id in sites) boardLabel(id)],
                      );
                      return Flex(
                        direction: beside ? Axis.horizontal : Axis.vertical,
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: beside
                            ? CrossAxisAlignment.center
                            : CrossAxisAlignment.stretch,
                        children: [
                          for (final (i, box) in boxes.indexed) ...[
                            if (i > 0) const SizedBox(width: s8, height: s8),
                            beside ? Expanded(child: box) : box,
                          ],
                        ],
                      );
                    },
                  ),
                  if (_sites.isEmpty) ...[
                    const SizedBox(height: s8),
                    Text(
                      'None chosen. Your server then uses its usual sites.',
                      style: small,
                    ),
                  ],
                  if (phone.isNotEmpty) ...[
                    const SizedBox(height: s8),
                    Text(
                      'With ${phone.join(' and ')} you finish on your phone.',
                      style: small,
                    ),
                  ],
                ],
              ),
            ),
          ),
        if (switches.isNotEmpty)
          NrSection(
            title: 'What it does',
            child: NrGroup(
              children: [
                for (final MapEntry(key: name, value: (title, icon, tint))
                    in switches)
                  NrSwitchRow(
                    key: ValueKey('field:$name'),
                    title: title,
                    icon: icon,
                    tint: tint,
                    // The server does each of them unless it is told not to.
                    value: _start![name] != false,
                    onChanged: (on) => setState(() => _start![name] = on),
                  ),
              ],
            ),
          ),
        if (more.isNotEmpty) ...[
          const SizedBox(height: nrBlockGap),
          _MoreOptions(
            title: 'More options',
            open: _moreOpen,
            onToggle: () => setState(() => _moreOpen = !_moreOpen),
            child: SchemaForm(
              key: _advancedForm,
              properties: more,
              required: t.required,
              initial: widget.initial,
              grouped: false,
              onChanged: (v) => _advancedArgs = v,
            ),
          ),
        ],
        _AutopilotAccountsCard(
          accountsAsync: accounts,
          onRetry: () => ref.invalidate(accountsProvider),
        ),
      ],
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
      const SizedBox(height: s16),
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
          // The server's own note on a started task is written for programs
          // ("stop with cancel_run"); it stays in the technical response.
          if (r.runId != null && !r.isError)
            res is Map && (res['queued'] == true || res['state'] == 'queued')
                ? 'It starts by itself as soon as there is room.'
                : 'It has started. You can follow it and stop it here.'
          else if (res is Map && res['note'] != null)
            '${res['note']}',
        ],
      ),
      const SizedBox(height: s16),
      if (needsProfile)
        _next(
          NrButton(
            label: 'Review profile and enable live actions',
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
            childrenPadding: const EdgeInsets.all(s8),
            children: [JsonView(res)],
          ),
        ],
      ),
    ];
  }

  static Widget _next(Widget button) => Padding(
    padding: const EdgeInsets.only(bottom: s16),
    child: button,
  );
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
      child: NrCard(
        color: fill,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            LucideIcon(icon, size: s24, color: ink),
            const SizedBox(width: s16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: nrType(
                      context,
                      NrType.text,
                      strong: true,
                      color: ink,
                    ),
                  ),
                  for (final note in notes)
                    Padding(
                      padding: const EdgeInsets.only(top: s8),
                      child: Text(note, style: nrType(context, NrType.small)),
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

/// Multi-select of job boards with an "All" answer.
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

  static const _all = '';

  @override
  Widget build(BuildContext context) {
    final all = boards.every(selected.contains);
    return NrSection(
      title: 'Where to apply',
      child: NrChoiceGrid<String>(
        key: const ValueKey('apply-board-bar'),
        multi: true,
        choices: [
          const NrChoice(_all, 'All', key: ValueKey('apply-board:all')),
          for (final b in boards)
            NrChoice(b, boardLabel(b), key: ValueKey('apply-board:$b')),
        ],
        selected: {...selected, if (all) _all},
        onSelected: (b) {
          if (b == _all) return onChanged(all ? <String>{} : boards.toSet());
          onChanged(
            selected.contains(b)
                ? ({...selected}..remove(b))
                : {...selected, b},
          );
        },
      ),
    );
  }
}

/// One job site to tick on the start page. Three stand beside each other when
/// their names fit.
class SiteChoice extends StatelessWidget {
  const SiteChoice({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
  });
  final String label;
  final bool selected;
  final VoidCallback? onTap;

  static bool threeFit(BuildContext context, double width, List<String> names) {
    if (names.length > 3) return false;
    final room = (width - s8 * (names.length - 1)) / names.length;
    return names.every((name) {
      final painter = TextPainter(
        text: TextSpan(
          text: name,
          style: nrType(context, NrType.text, strong: true),
        ),
        textDirection: TextDirection.ltr,
        textScaler: MediaQuery.textScalerOf(context),
      )..layout();
      final needs = painter.width.ceilToDouble() + s16 + s4 + s8;
      painter.dispose();
      return needs <= room;
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Semantics(
      container: true,
      button: true,
      checked: selected,
      enabled: onTap != null,
      label: label,
      onTap: onTap,
      excludeSemantics: true,
      child: Material(
        color: selected ? c.selected : c.card,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
          side: BorderSide(
            color: selected ? c.selectedEdge : c.controlEdge,
            width: selected ? 2 : 1,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: s48),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: s4, vertical: s8),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  if (selected) ...[
                    LucideIcon('check', size: s16, color: c.link),
                    const SizedBox(width: s4),
                  ],
                  Flexible(
                    child: Text(
                      label,
                      style: nrType(
                        context,
                        NrType.text,
                        strong: true,
                        color: selected ? c.link : c.text,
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
}

/// The state of a job site sign-in when only its saved session is known. It is
/// not proven, so it is never green.
class LinkState extends StatelessWidget {
  const LinkState(this.linked, {super.key});
  final bool linked;

  @override
  Widget build(BuildContext context) {
    final (words, tone) = siteLoginWords(
      linked ? SiteLoginState.saved : SiteLoginState.needsSignIn,
      never: true,
    );
    return StateWords(words, tone: tone);
  }
}

class _AutopilotAccountsCard extends StatelessWidget {
  const _AutopilotAccountsCard({
    required this.accountsAsync,
    required this.onRetry,
  });
  final AsyncValue<Map<String, dynamic>> accountsAsync;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final platforms =
        (accountsAsync.asData?.value['platforms'] as Map?) ?? const {};
    final ids = orderedPlatformIds(platforms);
    if (ids.isEmpty && !accountsAsync.hasError) return const SizedBox.shrink();
    return NrSection(
      title: 'Linked accounts',
      child: ids.isEmpty
          ? NrPartError('Your sign-ins could not be checked.', onRetry: onRetry)
          : NrGroup(
              children: [
                for (final id in ids)
                  NrListRow(
                    key: ValueKey('autopilot-account:$id'),
                    title: boardLabel(id),
                    icon: 'globe',
                    lines: [LinkState(platforms[id] == true)],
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

/// Folded settings that keep what was typed while they are closed.
class _MoreOptions extends StatelessWidget {
  const _MoreOptions({
    required this.title,
    this.subtitle,
    required this.open,
    required this.onToggle,
    required this.child,
  });
  final String title;
  final String? subtitle;
  final bool open;
  final VoidCallback onToggle;
  final Widget child;

  @override
  Widget build(BuildContext context) => NrCard(
    padding: EdgeInsets.zero,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          button: true,
          expanded: open,
          child: NrListRow(
            key: const ValueKey('tool-advanced-options'),
            title: title,
            subtitle: subtitle,
            onTap: onToggle,
            trailing: AnimatedRotation(
              turns: open ? .5 : 0,
              duration: nrMotion(context),
              child: LucideIcon(
                'chevron-down',
                size: s16,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
        ),
        Visibility(visible: open, maintainState: true, child: child),
      ],
    ),
  );
}

ApiClient requireClientFrom(WidgetRef ref) {
  final c = ref.read(clientProvider);
  if (c == null) throw ApiException('Server not configured - open Settings');
  return c;
}
