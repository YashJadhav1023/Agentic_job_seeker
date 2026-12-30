import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'link_account_screen.dart';

/// What NextRole knows about one sign-in.
enum SiteLoginState { signedIn, saved, needsSignIn, unfinished, unknown }

/// One row of GET /api/v1/site-accounts, read so that servers which only send
/// host, status and created still work.
class SiteLogin {
  const SiteLogin({
    required this.host,
    required this.label,
    required this.state,
    this.board,
    this.isBoard = false,
    this.createdByApp,
    this.created,
    this.lastSignedIn,
    this.lastChecked,
    this.detail = '',
    this.canSignIn = false,
    this.neverSignedIn = false,
  });

  factory SiteLogin.fromJson(Map<String, dynamic> row) {
    final host = '${row['host'] ?? ''}'.trim().toLowerCase();
    final kind = '${row['kind'] ?? ''}';
    final board = kind == 'employer' ? null : _boardOf(host);
    final isBoard = kind == 'board' || board != null;
    final signedIn = _date(row['last_signed_in']);
    final checked = _date(row['last_checked']);
    var state = switch ('${row['state'] ?? ''}') {
      'signed_in' => SiteLoginState.signedIn,
      'saved' => SiteLoginState.saved,
      'needs_sign_in' => SiteLoginState.needsSignIn,
      'unfinished' => SiteLoginState.unfinished,
      // An older server says only whether the account was confirmed. That is
      // not proof of a working sign-in.
      '' => switch ('${row['status'] ?? ''}') {
        'confirmed' => SiteLoginState.saved,
        'pending' => SiteLoginState.unfinished,
        _ => SiteLoginState.unknown,
      },
      _ => SiteLoginState.unknown,
    };
    // Never claim a sign-in without the time it was seen working.
    if (state == SiteLoginState.signedIn &&
        signedIn == null &&
        checked == null) {
      state = SiteLoginState.saved;
    }
    final name = '${row['label'] ?? ''}'.trim();
    final canSignIn = row['can_sign_in'];
    return SiteLogin(
      host: host,
      label: name.isNotEmpty
          ? name
          : board != null
          ? siteLoginBoards[board]!
          : siteLoginName(host),
      state: state,
      board: board,
      isBoard: isBoard,
      createdByApp: switch ('${row['source'] ?? ''}') {
        'created_by_app' => true,
        'signed_in_by_you' => false,
        // Older servers list only the accounts NextRole made.
        '' when row['state'] == null && !isBoard => true,
        _ => null,
      },
      created: _date(row['created']),
      lastSignedIn: signedIn,
      lastChecked: checked,
      detail: '${row['detail'] ?? ''}'.trim(),
      // Only the three boards have a sign-in page the app can open.
      canSignIn: board != null && canSignIn != false,
      neverSignedIn:
          isBoard &&
          row['status'] == 'pending' &&
          signedIn == null &&
          state == SiteLoginState.needsSignIn,
    );
  }

  final String host;
  final String label;

  /// Two companies can share one Workday host, so the host alone is not enough.
  String get id => '$host|$label';
  final SiteLoginState state;

  /// Id for the sign-in flow: linkedin, naukri or indeed.
  final String? board;
  final bool isBoard;

  /// True when NextRole made the account, false when the owner signed in,
  /// null when the server does not say.
  final bool? createdByApp;
  final DateTime? created;
  final DateTime? lastSignedIn;
  final DateTime? lastChecked;
  final String detail;
  final bool canSignIn;
  final bool neverSignedIn;

  bool get needsYou => state == SiteLoginState.needsSignIn;

  bool get hasHadSignIn =>
      state != SiteLoginState.unfinished && state != SiteLoginState.unknown;

  String get stateLabel => switch (state) {
    SiteLoginState.signedIn => 'Signed in',
    SiteLoginState.saved => 'Saved',
    SiteLoginState.needsSignIn =>
      neverSignedIn ? 'Not signed in' : 'Sign in again',
    SiteLoginState.unfinished => 'Not finished',
    SiteLoginState.unknown => 'Not checked',
  };

  NrTone get tone => switch (state) {
    SiteLoginState.signedIn => NrTone.success,
    SiteLoginState.needsSignIn => NrTone.needsYou,
    SiteLoginState.saved => NrTone.info,
    _ => NrTone.neutral,
  };

  String? get madeBy => switch (createdByApp) {
    true => 'Created by NextRole',
    false => 'You signed in',
    null => null,
  };

  /// The newest moment that backs up the state, in words.
  String? evidence(DateTime now) {
    final signed = lastSignedIn, checked = lastChecked;
    if (checked != null && (signed == null || !signed.isAfter(checked))) {
      return 'checked ${siteLoginWhen(checked, now)}';
    }
    if (signed != null) return 'signed in ${siteLoginWhen(signed, now)}';
    if (state == SiteLoginState.unfinished && created != null) {
      return 'started ${siteLoginWhen(created!, now)}';
    }
    return null;
  }

  static DateTime? _date(Object? raw) => nrParseDate(raw, assumeUtc: true);
}

/// Boards NextRole can open a sign-in page for, in display order.
const siteLoginBoards = {
  'linkedin': 'LinkedIn',
  'naukri': 'Naukri',
  'indeed': 'Indeed',
};

String? _boardOf(String host) {
  for (final id in siteLoginBoards.keys) {
    if (host == id || host == '$id.com' || host.endsWith('.$id.com')) return id;
  }
  return null;
}

/// "nextracker.wd5.myworkdayjobs.com" reads as "Nextracker".
String siteLoginName(String host) {
  const generic = {
    'www', 'careers', 'career', 'jobs', 'job', 'apply', 'my', 'login', //
    'boards', 'job-boards', 'recruiting', 'hiring', 'talent', 'secure',
  };
  final parts = host.split('.').where((p) => p.isNotEmpty).toList();
  if (parts.length < 2) return host.isEmpty ? 'Unknown site' : host;
  final name = parts
      .take(parts.length - 1)
      .firstWhere((p) => !generic.contains(p), orElse: () => '');
  if (name.isEmpty) return host;
  return name[0].toUpperCase() + name.substring(1);
}

/// "today 3:23 PM", "yesterday 9:10 AM", "Sat, 26 Dec, 9:10 AM".
String siteLoginWhen(DateTime at, DateTime now) {
  final day = nrDay(at, now: now);
  return day == 'Today' || day == 'Yesterday'
      ? '${day.toLowerCase()} ${nrTime(at)}'
      : '$day, ${nrTime(at)}';
}

/// Every login the server reports, boards first. A board the server leaves out
/// (older versions) is filled in from the linked-accounts list, which only
/// knows that a sign-in is saved, not that it works.
final siteLoginsProvider = FutureProvider.autoDispose<List<SiteLogin>>((
  ref,
) async {
  final client = requireClient(ref);
  final rows = await ref.watch(siteAccountsProvider.future);
  final seen = <String>{};
  final logins = [
    for (final row in rows)
      if (SiteLogin.fromJson(row) case final login
          when login.host.isNotEmpty && seen.add(login.id))
        login,
  ];
  final missing = [
    for (final id in siteLoginBoards.keys)
      if (!logins.any((l) => l.board == id)) id,
  ];
  if (missing.isNotEmpty) {
    Map<dynamic, dynamic>? linked;
    try {
      linked = (await client.accounts())['platforms'] as Map?;
    } catch (_) {
      // The boards then show as not checked; the rest of the list still works.
    }
    for (final id in missing) {
      final saved = linked?[id];
      logins.add(
        SiteLogin(
          host: '$id.com',
          label: siteLoginBoards[id]!,
          board: id,
          isBoard: true,
          canSignIn: true,
          neverSignedIn: saved == false,
          state: switch (saved) {
            true => SiteLoginState.saved,
            false => SiteLoginState.needsSignIn,
            _ => SiteLoginState.unknown,
          },
        ),
      );
    }
  }
  final boards = siteLoginBoards.keys.toList();
  int rank(SiteLogin l) {
    if (!l.isBoard) {
      return switch (l.state) {
        SiteLoginState.needsSignIn => 20,
        SiteLoginState.unfinished => 21,
        _ => 22,
      };
    }
    final at = boards.indexOf(l.board ?? '');
    return at < 0 ? 10 : at;
  }

  return logins..sort((a, b) {
    final order = rank(a).compareTo(rank(b));
    return order != 0
        ? order
        : a.label.toLowerCase().compareTo(b.label.toLowerCase());
  });
});

String _count(int n, String one, String many) => '$n ${n == 1 ? one : many}';

String _totals(List<SiteLogin> logins) {
  final boards = logins.where((l) => l.isBoard).length;
  return '${_count(boards, 'job board', 'job boards')}, '
      '${_count(logins.length - boards, 'company site', 'company sites')}';
}

/// Every site NextRole has a login for, and which ones need the owner.
class SiteLoginsScreen extends ConsumerStatefulWidget {
  const SiteLoginsScreen({super.key, this.now = DateTime.now});

  /// Test seam for "today" and "yesterday".
  final DateTime Function() now;

  @override
  ConsumerState<SiteLoginsScreen> createState() => _SiteLoginsScreenState();
}

class _SiteLoginsScreenState extends ConsumerState<SiteLoginsScreen>
    with WidgetsBindingObserver {
  static const _searchFrom = 9;
  final _search = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        ref.read(clientProvider) != null &&
        !ref.read(siteLoginsProvider).isLoading) {
      unawaited(_refresh());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _search.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    ref.invalidate(siteAccountsProvider);
    try {
      await ref.read(siteLoginsProvider.future);
    } catch (_) {
      // The watched provider shows the failure and a way to try again.
    }
  }

  Future<void> _signIn(SiteLogin login) async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => LinkAccountScreen(platform: login.board),
      ),
    );
    if (mounted) await _refresh();
  }

  Future<void> _open(SiteLogin login) async {
    final signIn = await showNrSheet<bool>(
      context,
      builder: (_) => _LoginSheet(login: login, now: widget.now()),
    );
    if (signIn == true && mounted) await _signIn(login);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Site logins')),
    body: ref.watch(clientProvider) == null
        ? ListView(
            padding: nrPagePadding(context),
            children: const [
              NotConnectedCard(
                message:
                    'Connect your server to see the sites you are '
                    'signed in to.',
              ),
            ],
          )
        : _body(context, ref.watch(siteLoginsProvider)),
  );

  Widget _body(BuildContext context, AsyncValue<List<SiteLogin>> value) {
    final logins = value.value;
    if (logins == null) {
      return value.hasError
          ? ErrorPanel(error: value.error!, onRetry: _refresh)
          : const NrSkeletonList();
    }
    final searchable = logins.length >= _searchFrom;
    final query = searchable ? _search.text.trim().toLowerCase() : '';
    final shown = [
      for (final l in logins)
        if (query.isEmpty ||
            l.label.toLowerCase().contains(query) ||
            l.host.contains(query))
          l,
    ];
    final boards = shown.where((l) => l.isBoard).toList();
    final sites = shown.where((l) => !l.isBoard).toList();
    final waiting = logins.where((l) => l.needsYou).length;
    final working = logins
        .where((l) => l.state == SiteLoginState.signedIn)
        .length;
    return ContentFrame(
      child: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          key: const ValueKey('site-logins-list'),
          physics: const AlwaysScrollableScrollPhysics(),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: nrPagePadding(context),
          children: [
            Semantics(
              header: true,
              child: Text(
                waiting > 0
                    ? _count(waiting, 'site needs you', 'sites need you')
                    : '$working of ${logins.length} signed in',
                style: nrText(context, size: 24, weight: FontWeight.w800),
              ),
            ),
            const SizedBox(height: 4),
            Text(
              _totals(logins),
              style: nrText(
                context,
                size: 14,
                color: AppTheme.textMutedOf(context),
              ),
            ),
            if (value.hasError && !value.isLoading) ...[
              const SizedBox(height: 16),
              InfoNotice(
                attention: true,
                message:
                    'Could not refresh. This is the last list NextRole '
                    'received.',
                action: TextButton(
                  onPressed: _refresh,
                  child: const Text('Try again'),
                ),
              ),
            ],
            if (searchable) ...[
              const SizedBox(height: 16),
              NrSearchField(
                fieldKey: const ValueKey('site-logins-search'),
                controller: _search,
                hint: 'Search sites',
                onChanged: (_) => setState(() {}),
              ),
            ],
            if (shown.isEmpty)
              NrEmpty(
                kind: NrIllustrationKind.search,
                title: 'No site matches',
                message:
                    'No login matches "${_search.text.trim()}". Try the '
                    'company name.',
                actionLabel: 'Clear search',
                onAction: () => setState(_search.clear),
              ),
            if (boards.isNotEmpty) _group(context, 'Job boards', boards),
            if (sites.isNotEmpty)
              _group(context, 'Company sites', sites)
            else if (query.isEmpty)
              NrSection(
                title: 'Company sites',
                child: Text(
                  'None yet. A company site appears here after NextRole makes '
                  'an account on it, or after you sign in to it while '
                  'NextRole is applying.',
                  style: nrText(
                    context,
                    size: 14.5,
                    color: AppTheme.textSecondaryOf(context),
                  ),
                ),
              ),
            const SizedBox(height: 28),
            NrGroup(
              children: [
                NrDisclosure(
                  title: 'How sign-ins work',
                  icon: 'shield-check',
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  children: [
                    for (final line in const [
                      '"Signed in" means the account worked at the time shown. '
                          'Sites can sign you out at any moment.',
                      '"Saved" means there is an account, but nothing has '
                          'tested it recently.',
                      'When a site signs you out, only you can sign in again. '
                          'NextRole does not get past security checks or '
                          'two-step codes for you.',
                      'Passwords are never shown here.',
                    ])
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(
                          line,
                          style: nrText(
                            context,
                            size: 14,
                            color: AppTheme.textSecondaryOf(context),
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _group(BuildContext context, String title, List<SiteLogin> logins) =>
      NrSection(
        title: title,
        child: NrGroup(
          dividerIndent: 70,
          children: [
            for (final login in logins)
              _LoginRow(
                key: ValueKey('site-login:${login.id}'),
                login: login,
                now: widget.now(),
                onOpen: () => _open(login),
                onSignIn: login.canSignIn ? () => _signIn(login) : null,
              ),
          ],
        ),
      );
}

class _LoginRow extends StatelessWidget {
  const _LoginRow({
    super.key,
    required this.login,
    required this.now,
    required this.onOpen,
    required this.onSignIn,
  });

  final SiteLogin login;
  final DateTime now;
  final VoidCallback onOpen;
  final VoidCallback? onSignIn;

  @override
  Widget build(BuildContext context) {
    final muted = AppTheme.textMutedOf(context);
    final proof = login.evidence(now);
    // "You signed in yesterday 9:05 PM", not "You signed in, signed in ...".
    final facts =
        login.createdByApp == false && (proof?.startsWith('signed in') ?? false)
        ? 'You $proof'
        : [?login.madeBy, ?proof].join(', ');
    final settled =
        login.state == SiteLoginState.signedIn ||
        login.state == SiteLoginState.saved;
    // A working sign-in keeps its button in the details, so the list shows an
    // action only where there is something to do.
    final action = settled
        ? null
        : onSignIn != null
        ? ('Sign in', onSignIn!)
        : login.needsYou
        ? ('How to sign in', onOpen)
        : null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Semantics(
          button: true,
          child: InkWell(
            onTap: onOpen,
            child: Padding(
              padding: EdgeInsets.fromLTRB(16, 14, 12, action == null ? 14 : 8),
              child: Row(
                children: [
                  NrMonogram(login.label, size: 40),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Wrap(
                          spacing: 8,
                          runSpacing: 4,
                          alignment: WrapAlignment.spaceBetween,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              login.label,
                              style: nrText(
                                context,
                                size: 15.5,
                                weight: FontWeight.w700,
                                height: 1.35,
                              ),
                            ),
                            _StatePill(login),
                          ],
                        ),
                        if (!login.isBoard && login.host != login.label) ...[
                          const SizedBox(height: 2),
                          Text(
                            login.host,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: nrText(context, size: 13, color: muted),
                          ),
                        ],
                        if (facts.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            facts[0].toUpperCase() + facts.substring(1),
                            style: nrText(context, size: 13, color: muted),
                          ),
                        ],
                        // The only state whose reason the pill cannot carry,
                        // such as a board asking for a human check.
                        if (login.state == SiteLoginState.unknown &&
                            login.detail.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            login.detail,
                            style: nrText(
                              context,
                              size: 13,
                              color: AppTheme.textSecondaryOf(context),
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(width: 6),
                  LucideIcon('chevron-right', size: 18, color: muted),
                ],
              ),
            ),
          ),
        ),
        if (action case (final label, final run))
          Padding(
            padding: const EdgeInsets.fromLTRB(70, 0, 16, 14),
            child: Align(
              alignment: Alignment.centerLeft,
              child: Semantics(
                label: '$label, ${login.label}',
                button: true,
                onTap: run,
                excludeSemantics: true,
                child: NrButton(
                  label: label,
                  kind: NrButtonKind.tonal,
                  height: 48,
                  expand: false,
                  onPressed: run,
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _StatePill extends StatelessWidget {
  const _StatePill(this.login);
  final SiteLogin login;

  @override
  Widget build(BuildContext context) => switch (login.tone) {
    // The neutral pill has the same fill as the row, so use the page colour.
    NrTone.neutral => NrBadge(
      login.stateLabel,
      fontSize: 12.5,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      background: AppTheme.bgOf(context),
      foreground: AppTheme.textSecondaryOf(context),
    ),
    _ => NrStatusPill(
      login.stateLabel,
      tone: login.tone,
      icon: login.state == SiteLoginState.signedIn ? 'check' : null,
    ),
  };
}

/// Details of one login. Pops true when the owner wants to sign in.
class _LoginSheet extends StatelessWidget {
  const _LoginSheet({required this.login, required this.now});
  final SiteLogin login;
  final DateTime now;

  String get _meaning => switch (login.state) {
    SiteLoginState.signedIn =>
      'This account worked at the time shown below. The site can still sign '
          'you out later.',
    SiteLoginState.saved =>
      'There is an account here, but nothing has tested it recently. '
          'NextRole finds out the next time it uses the site.',
    SiteLoginState.needsSignIn when login.neverSignedIn =>
      'You have not signed in to this site for NextRole yet.',
    SiteLoginState.needsSignIn =>
      'NextRole cannot use this account until you sign in again.',
    SiteLoginState.unfinished =>
      'An account was started here, but NextRole has not seen it finished. '
          'The site may still want an email link or one more step.',
    SiteLoginState.unknown =>
      'NextRole has no result for this site, so it cannot say if you are '
          'signed in.',
  };

  String? get _how {
    if (login.canSignIn) {
      return 'You sign in on the real site. NextRole does not do it for you '
          'and does not get past security checks or two-step codes.';
    }
    if (login.state == SiteLoginState.signedIn) return null;
    return login.isBoard
        ? 'This site cannot be opened for sign-in from the app.'
        : 'You cannot open this site from here. When an application needs '
              'you to sign in, NextRole pauses and asks you on Home. Open '
              'that request and sign in there. NextRole does not get past '
              'security checks or two-step codes for you.';
  }

  @override
  Widget build(BuildContext context) {
    final facts = [
      if (login.madeBy != null) ('Account', login.madeBy!),
      if (login.created != null)
        ('Created', siteLoginWhen(login.created!, now)),
      if (login.lastSignedIn != null)
        ('Last signed in', siteLoginWhen(login.lastSignedIn!, now)),
      if (login.lastChecked != null)
        ('Last checked', siteLoginWhen(login.lastChecked!, now)),
    ];
    Widget text(String value) => Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Text(
        value,
        style: nrText(
          context,
          size: 15,
          color: AppTheme.textSecondaryOf(context),
        ),
      ),
    );
    return NrSheet(
      title: login.label,
      subtitle: login.host == login.label ? null : login.host,
      footer: !login.canSignIn
          ? null
          : NrButton(
              key: const ValueKey('site-login-sign-in'),
              label: login.neverSignedIn || !login.hasHadSignIn
                  ? 'Sign in'
                  : 'Sign in again',
              kind: login.needsYou ? NrButtonKind.primary : NrButtonKind.tonal,
              onPressed: () => Navigator.of(context).pop(true),
            ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(alignment: Alignment.centerLeft, child: _StatePill(login)),
          text(login.detail.isEmpty ? _meaning : login.detail),
          if (_how case final how?) text(how),
          if (facts.isNotEmpty) ...[
            const SizedBox(height: 20),
            NrGroup(
              children: [
                for (final (name, value) in facts)
                  NrListRow(
                    title: name,
                    subtitle: value[0].toUpperCase() + value.substring(1),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// One row for More and Settings that says how the logins are doing and opens
/// [SiteLoginsScreen]. Set [grouped] when it already sits in an [NrGroup].
class SiteLoginsSummary extends ConsumerWidget {
  const SiteLoginsSummary({super.key, this.grouped = false});
  final bool grouped;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final value = ref.watch(siteLoginsProvider);
    final logins = value.value;
    final waiting = logins?.where((l) => l.needsYou).length ?? 0;
    final need = _count(waiting, 'needs you', 'need you');
    // With large text the count joins the second line instead of a pill.
    final roomy = MediaQuery.textScalerOf(context).scale(10) <= 13;
    final row = NrListRow(
      key: const ValueKey('site-logins-summary'),
      title: 'Site logins',
      icon: 'log-in',
      subtitle: logins == null
          ? value.hasError
                ? 'Could not load. Open to try again.'
                : 'Loading your logins'
          : waiting > 0 && !roomy
          ? '${_totals(logins)}. $need'
          : _totals(logins),
      trailing: waiting == 0 || !roomy
          ? null
          : Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                NrStatusPill(need, tone: NrTone.needsYou),
                const SizedBox(width: 6),
                LucideIcon(
                  'chevron-right',
                  size: 18,
                  color: AppTheme.textMutedOf(context),
                ),
              ],
            ),
      onTap: () => Navigator.of(
        context,
      ).push(MaterialPageRoute<void>(builder: (_) => const SiteLoginsScreen())),
    );
    return grouped ? row : NrGroup(children: [row]);
  }
}
