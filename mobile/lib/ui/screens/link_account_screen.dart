import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/account_widgets.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'remote_view_screen.dart';
import 'tool_run_screen.dart' show requireClientFrom;

const _platforms = <(String, String, String, Color)>[
  ('linkedin', 'LinkedIn', 'In', Color(0xFF0A66C2)),
  ('naukri', 'Naukri', 'N', Color(0xFF2563EB)),
  ('indeed', 'Indeed', 'Id', Color(0xFF475569)),
];

/// One-tap account linking. "Link" asks the server to open its sign-in browser and opens a single-use link to it, so
/// there is no extra login page. The screen then waits until the account shows as linked.
class LinkAccountScreen extends ConsumerStatefulWidget {
  const LinkAccountScreen({
    super.key,
    this.platform,
    this.launchBrowser,
    this.openInAppViewer,
  });

  /// Start linking this platform as soon as the screen opens (used by the "Set up" shortcuts).
  final String? platform;

  /// Test seam: opens the legacy VNC sign-in URL instead of the OS browser. Null in the app (uses url_launcher).
  final Future<bool> Function(Uri url)? launchBrowser;

  /// Test seam: opens the in-app remote login viewer instead of pushing `RemoteViewScreen`.
  final Future<void> Function(int attentionId, String platform, String label)?
  openInAppViewer;

  @override
  ConsumerState<LinkAccountScreen> createState() => _LinkAccountScreenState();
}

class _LinkAccountScreenState extends ConsumerState<LinkAccountScreen> {
  String? _busy; // platform being linked
  String? _message;
  Timer? _poll;
  int _polls = 0;
  String? _activeRunId;
  bool _queued = false;
  Uri? _pendingUrl;
  Timer? _queuePoll;
  int _opToken = 0;
  bool _launchFailed = false;
  bool _openingPending = false;

  @override
  void initState() {
    super.initState();
    final p = widget.platform;
    if (p != null && _platforms.any((e) => e.$1 == p)) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _link(p));
    }
  }

  @override
  void dispose() {
    _opToken++;
    _poll?.cancel();
    _queuePoll?.cancel();
    super.dispose();
  }

  Future<void> _link(String platform) async {
    final opToken = ++_opToken;
    _poll?.cancel();
    _queuePoll?.cancel();
    _poll = null;
    _queuePoll = null;
    _openingPending = false;
    setState(() {
      _busy = platform;
      _launchFailed = false;
      _activeRunId = null;
      _queued = false;
      _pendingUrl = null;
      _message = 'Opening the sign-in browser…';
    });
    try {
      final client = requireClientFrom(ref);
      final r = await client.browserSession(platform, mode: 'inapp');
      if (!mounted || opToken != _opToken) return;
      final queued = r['queued'] == true;
      final rawRun = r['run_id'];
      final runId = rawRun is String ? rawRun : null;
      if (runId == null || runId.trim().isEmpty) {
        throw const FormatException('Missing sign-in run. Try again.');
      }
      final pos = (r['position'] as num?)?.toInt() ?? 0;
      if (r['mode'] == 'inapp') {
        if (!queued) {
          setState(() {
            _activeRunId = runId;
            _queued = false;
            _pendingUrl = null;
            _message = 'Starting in-app sign-in for ${_label(platform)}…';
          });
          await _openInApp(platform, runId, opToken);
        } else {
          setState(() {
            _busy = platform;
            _activeRunId = runId;
            _queued = true;
            _pendingUrl = null;
            _message = pos > 0
                ? 'Waiting in queue: another browser task is active (position $pos). In-app sign-in opens automatically once ready.'
                : 'Waiting in queue: another browser task is active. In-app sign-in opens automatically once ready.';
          });
          _watchQueue(platform, runId, null, opToken, inApp: true);
        }
        return;
      }
      final rawUrl = r['url'];
      final url = Uri.parse(rawUrl is String ? rawUrl : '');
      if (!queued) {
        setState(() {
          _activeRunId = runId;
          _queued = false;
          _pendingUrl = url;
        });
        await _openBrowser(platform, url, opToken);
      } else {
        // The sign-in run is queued behind another browser task: Chrome has not started yet, so opening the
        // link now would show a blank window. Wait for the run to start, then open a fresh ticket.
        setState(() {
          _busy = platform;
          _activeRunId = runId;
          _queued = true;
          _pendingUrl = url;
          _message = pos > 0
              ? 'Waiting in queue: another browser task is active (position $pos). Sign-in opens automatically once Chrome starts.'
              : 'Waiting in queue: another browser task is active. Sign-in opens automatically once Chrome starts.';
        });
        _watchQueue(platform, runId, url, opToken);
      }
    } catch (e) {
      if (!mounted || opToken != _opToken) return;
      setState(() {
        _busy = null;
        _activeRunId = null;
        _queued = false;
        _pendingUrl = null;
        _message = 'Could not start: $e';
      });
    }
  }

  Future<bool> _launchBrowser(Uri url) async {
    final launcher = widget.launchBrowser;
    if (launcher != null) return launcher(url);
    return launchUrl(url, mode: LaunchMode.externalApplication);
  }

  Future<void> _openBrowser(String platform, Uri url, int opToken) async {
    if (!mounted || opToken != _opToken) return;
    _poll?.cancel();
    _queuePoll?.cancel();
    setState(() {
      _launchFailed = false;
      _pendingUrl = url;
      _queued = false;
    });
    bool ok;
    try {
      ok = await _launchBrowser(url);
    } catch (_) {
      ok = false;
    }
    if (!mounted || opToken != _opToken) return;
    setState(() {
      _launchFailed = !ok;
      _message = ok
          ? 'Sign in to ${_label(platform)} in the browser. This page updates when sign-in finishes.'
          : 'Could not open the browser. Tap Open sign-in page to try again.';
    });
    if (ok) _waitForLink(platform, opToken);
  }

  Future<void> _openInApp(String platform, String runId, int opToken) async {
    final client = requireClientFrom(ref);
    int? attentionId;
    for (var i = 0; i < 40; i++) {
      if (!mounted || opToken != _opToken) return;
      try {
        final info = await client.browserSessionAttention(runId);
        if (!mounted || opToken != _opToken) return;
        final rawId = info['attention_id'];
        if (rawId is int && rawId > 0) {
          attentionId = rawId;
          break;
        }
        final run = await client.run(runId, tail: 1);
        if (!mounted || opToken != _opToken) return;
        if (run['exit_code'] != null || run['state'] == 'cancelled') {
          break;
        }
      } on ApiException catch (e) {
        if (e.status == 401 || e.status == 403) break;
      } catch (_) {
        // Transient network hiccup while browser boots.
      }
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    if (!mounted || opToken != _opToken) return;
    if (attentionId == null) {
      setState(() {
        _busy = null;
        _activeRunId = null;
        _queued = false;
        _pendingUrl = null;
        _message =
            'Could not start in-app sign-in for ${_label(platform)}. Tap Link to try again.';
      });
      return;
    }
    final customViewer = widget.openInAppViewer;
    if (customViewer != null) {
      await customViewer(attentionId, platform, _label(platform));
    } else {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => RemoteViewScreen(
            attentionId: attentionId!,
            site: _label(platform),
            kind: 'login',
          ),
        ),
      );
    }
    if (!mounted || opToken != _opToken) return;
    bool linked = false;
    try {
      final run = await client.run(runId, tail: 1);
      if (run['exit_code'] == 0 && run['state'] != 'cancelled') {
        final accounts = await ref.refresh(accountsProvider.future);
        linked = (accounts['platforms'] as Map?)?[platform] == true;
      } else if (run['running'] == true) {
        // User navigated back while the login session is still running; resume watching.
        _waitForLink(platform, opToken);
        setState(() {
          _message = 'Waiting for ${_label(platform)} sign-in to finish…';
        });
        return;
      } else {
        // Non-zero exit or cancelled attempt must not claim an old saved session is a fresh sign-in.
        ref.invalidate(accountsProvider);
        linked = false;
      }
    } catch (_) {
      linked = false;
    }
    if (!mounted || opToken != _opToken) return;
    ref.invalidate(statusProvider);
    ref.invalidate(
      siteAccountsProvider,
    ); // the Site logins row shows it at once
    setState(() {
      _busy = null;
      _activeRunId = null;
      _queued = false;
      _pendingUrl = null;
      _message = linked
          ? '${_label(platform)} is linked.'
          : 'New sign-in could not be confirmed. Tap Link to try again.';
    });
  }

  void _watchQueue(
    String platform,
    String? runId,
    Uri? url,
    int opToken, {
    bool inApp = false,
  }) {
    _queuePoll?.cancel();
    _queuePoll = null;
    if (runId == null) {
      setState(() {
        _busy = null;
        _activeRunId = null;
        _queued = false;
        _pendingUrl = null;
        _message =
            'Sign-in stopped before the browser opened. Tap Link to try again.';
      });
      return;
    }
    final client = requireClientFrom(ref);
    var tickBusy = false;
    var transientErrors = 0;
    var queuePolls = 0;
    void finishStopped(String msg) {
      if (!mounted || opToken != _opToken) return;
      _queuePoll?.cancel();
      _queuePoll = null;
      setState(() {
        _busy = null;
        _activeRunId = null;
        _queued = false;
        _pendingUrl = null;
        _message = msg;
      });
    }

    _queuePoll = Timer.periodic(const Duration(seconds: 2), (t) async {
      if (!mounted || opToken != _opToken) {
        t.cancel();
        return;
      }
      if (tickBusy) return;
      tickBusy = true;
      try {
        queuePolls++;
        Map<String, dynamic> run;
        try {
          run = await client.run(runId, tail: 1);
          transientErrors = 0;
        } on ApiException catch (e) {
          if (!mounted || opToken != _opToken) {
            t.cancel();
            return;
          }
          if (e.status == 404) {
            t.cancel();
            _queuePoll = null;
            ref.invalidate(accountsProvider);
            finishStopped(
              'Sign-in was cancelled or stopped. Tap Link to try again.',
            );
            return;
          }
          if (e.status == 401 || e.status == 403) {
            finishStopped(
              e.unauthorized
                  ? 'Server token rejected (HTTP 401). Check Settings and try again.'
                  : 'Sign-in check failed (HTTP ${e.status}). Tap Link to try again.',
            );
            return;
          }
          transientErrors++;
          if (transientErrors >= 5 || queuePolls >= 150) {
            finishStopped(
              'Lost connection while waiting for sign-in (${e.message}). Tap Link to try again.',
            );
          }
          return;
        } catch (_) {
          if (!mounted || opToken != _opToken) {
            t.cancel();
            return;
          }
          transientErrors++;
          if (transientErrors >= 5 || queuePolls >= 150) {
            finishStopped(
              'Lost connection while waiting for sign-in. Tap Link to try again.',
            );
          }
          return;
        }
        if (!mounted || opToken != _opToken) {
          t.cancel();
          return;
        }
        if (run['queued'] == true) {
          if (queuePolls >= 150) {
            finishStopped(
              'Timed out waiting in the queue. Tap Link to try again.',
            );
            return;
          }
          final pos = (run['position'] as num?)?.toInt() ?? 0;
          setState(() {
            _queued = true;
            _message = pos > 0
                ? 'Waiting in queue: another browser task is active (position $pos). Sign-in opens automatically once Chrome starts.'
                : 'Waiting in queue: another browser task is active. Sign-in opens automatically once Chrome starts.';
          });
          return;
        }
        if (run['running'] == true) {
          t.cancel();
          _queuePoll = null;
          setState(() => _queued = false);
          if (inApp) {
            await _openInApp(platform, runId, opToken);
            return;
          }
          var freshUrl = url ?? Uri();
          try {
            final fresh = await client.browserSession(platform);
            if (!mounted || opToken != _opToken) return;
            final rawRun = fresh['run_id'];
            final freshRunId = rawRun is String ? rawRun : null;
            final rawFresh = fresh['url'];
            final freshStr = rawFresh is String ? rawFresh : null;
            if (freshRunId == null ||
                freshRunId.trim().isEmpty ||
                freshStr == null ||
                freshStr.isEmpty) {
              finishStopped(
                'Sign-in could not be confirmed. Tap Link to try again.',
              );
              return;
            }
            final parsedUrl = Uri.parse(freshStr);
            _activeRunId = freshRunId;
            freshUrl = parsedUrl;
            if (fresh['queued'] == true) {
              setState(() {
                _queued = true;
                _pendingUrl = freshUrl;
                _message = 'Waiting in queue for the sign-in browser.';
              });
              _watchQueue(platform, freshRunId, freshUrl, opToken);
              return;
            }
          } catch (_) {
            // Keep the original URL if fetching a fresh ticket fails.
          }
          if (!mounted || opToken != _opToken) return;
          await _openBrowser(platform, freshUrl, opToken);
          return;
        }
        if (run['exit_code'] != null || run['state'] == 'cancelled') {
          t.cancel();
          _queuePoll = null;
          ref.invalidate(accountsProvider);
          finishStopped(
            'Sign-in stopped before the browser opened. Tap Link to try again.',
          );
        }
      } finally {
        tickBusy = false;
      }
    });
  }

  Future<void> _openPending() async {
    final platform = _busy;
    if (platform == null || _openingPending) return;
    final opToken = ++_opToken;
    _poll?.cancel();
    _queuePoll?.cancel();
    _openingPending = true;
    try {
      // Single-use tickets (120s TTL) are consumed on first open, so always mint a fresh ticket on manual open.
      final fresh = await requireClientFrom(ref).browserSession(platform);
      if (!mounted || opToken != _opToken) return;
      final rawRun = fresh['run_id'];
      final freshRunId = rawRun is String ? rawRun : null;
      final rawFresh = fresh['url'];
      final freshStr = rawFresh is String ? rawFresh : null;
      if (freshRunId == null ||
          freshRunId.trim().isEmpty ||
          freshStr == null ||
          freshStr.isEmpty) {
        throw const FormatException('Incomplete sign-in session.');
      }
      final freshUrl = Uri.parse(freshStr);
      _activeRunId = freshRunId;
      if (fresh['queued'] == true) {
        setState(() {
          _queued = true;
          _launchFailed = false;
          _pendingUrl = freshUrl;
          _message = 'Waiting in queue for the sign-in browser.';
        });
        _watchQueue(platform, freshRunId, freshUrl, opToken);
      } else {
        await _openBrowser(platform, freshUrl, opToken);
      }
    } catch (e) {
      if (!mounted || opToken != _opToken) return;
      setState(() {
        _launchFailed = true;
        _message =
            'Could not open sign-in. Check your connection and try again.';
      });
    } finally {
      if (opToken == _opToken) _openingPending = false;
    }
  }

  Future<void> _cancelWait() async {
    final id = _activeRunId;
    _opToken++;
    _poll?.cancel();
    _queuePoll?.cancel();
    _poll = null;
    _queuePoll = null;
    _openingPending = false;
    try {
      if (id != null) {
        await requireClientFrom(ref).call('cancel_run', {'run_id': id});
      }
    } catch (_) {
      // Best effort: the local wait is cleared below either way.
    }
    if (!mounted) return;
    setState(() {
      _busy = null;
      _activeRunId = null;
      _queued = false;
      _pendingUrl = null;
      _message = 'Sign-in wait cancelled.';
    });
  }

  void _waitForLink(String platform, int opToken) {
    _poll?.cancel();
    final runId = _activeRunId;
    final client = requireClientFrom(ref);
    var checking = false;
    _polls = 0;
    _poll = Timer.periodic(const Duration(seconds: 3), (t) async {
      if (!mounted || opToken != _opToken) {
        t.cancel();
        return;
      }
      if (checking) return;
      checking = true;
      _polls++;
      bool linked = false;
      bool finished = runId == null;
      try {
        if (runId != null) {
          final run = await client.run(runId, tail: 1);
          if (!mounted || !t.isActive || opToken != _opToken) return;
          finished = run['exit_code'] != null || run['state'] == 'cancelled';
          if (run['exit_code'] == 0 && run['state'] != 'cancelled') {
            // A saved account flag alone can predate this attempt.
            final accounts = await ref.refresh(accountsProvider.future);
            linked = (accounts['platforms'] as Map?)?[platform] == true;
          }
        }
      } on ApiException catch (error) {
        finished = const [401, 403, 404].contains(error.status);
      } catch (_) {
        finished = false;
      } finally {
        checking = false;
      }
      if (!mounted || !t.isActive || opToken != _opToken) return;
      if (finished || _polls >= 200) {
        t.cancel();
        ref.invalidate(statusProvider);
        ref.invalidate(
          siteAccountsProvider,
        ); // the Site logins row shows it at once
        setState(() {
          _busy = null;
          _activeRunId = null;
          _queued = false;
          _pendingUrl = null;
          _message = linked
              ? '${_label(platform)} is linked.'
              : finished
              ? 'New sign-in could not be confirmed. Try again.'
              : 'Timed out waiting for sign-in. Tap Link to try again.';
        });
      }
    });
  }

  String _label(String id) => _platforms.firstWhere((e) => e.$1 == id).$2;

  /// Tells the owner where the sign-in stands, with the two ways out of it.
  Widget _progress() {
    final message = _message!;
    final busy = _busy != null;
    final waiting = busy && !_launchFailed;
    final done = !busy && message.endsWith(' is linked.');
    final tone = waiting
        ? NrTone.info
        : done
        ? NrTone.success
        : !busy && message.contains('cancelled')
        ? NrTone.neutral
        : NrTone.danger;
    return NrNotice(
      message,
      tone: tone,
      busy: waiting,
      actions: [
        if (busy && _pendingUrl != null && !_queued)
          NrButton(
            label: 'Open sign-in page',
            expand: false,
            height: 48,
            onPressed: _openPending,
          ),
        if (busy &&
            (_queued || _pendingUrl != null) &&
            (_activeRunId != null || _launchFailed))
          NrButton(
            label: 'Cancel wait',
            kind: NrButtonKind.plain,
            expand: false,
            height: 48,
            onPressed: _cancelWait,
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final accounts = ref.watch(accountsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Link accounts')),
      body: ContentFrame(
        maxWidth: 720,
        child: AsyncBody<Map<String, dynamic>>(
          value: accounts,
          onRetry: () => ref.invalidate(accountsProvider),
          data: (a) {
            final linked = ((a['platforms'] as Map?) ?? const {})
                .cast<String, dynamic>();
            return ListView(
              padding: nrPagePadding(context, top: 8),
              children: [
                Text(
                  'Sign in once and your assistant can search and apply for you.',
                  style: nrText(
                    context,
                    size: 15,
                    color: AppTheme.textSecondaryOf(context),
                  ),
                ),
                const SizedBox(height: nrBlockGap),
                if (_message != null) ...[
                  _progress(),
                  const SizedBox(height: nrBlockGap),
                ],
                NrGroup(
                  dividerIndent: 70,
                  children: [
                    for (final (id, label, mark, color) in _platforms)
                      StatusRow(
                        leading: AccountMark(
                          mark,
                          color: color,
                          active: linked[id] == true,
                        ),
                        title: label,
                        subtitle: [
                          linked[id] == true ? 'Sign-in saved' : 'Not linked',
                          if (id == 'naukri')
                            'You finish applying on your phone',
                        ].join('. '),
                        trailing: FilledButton(
                          style: FilledButton.styleFrom(
                            minimumSize: const Size(48, 48),
                            padding: const EdgeInsets.symmetric(horizontal: 18),
                            backgroundColor: linked[id] == true
                                ? AppTheme.primarySoftOf(context)
                                : AppTheme.primary,
                            foregroundColor: linked[id] == true
                                ? AppTheme.primaryTextOf(context)
                                : Colors.white,
                          ),
                          onPressed: _busy != null ? null : () => _link(id),
                          child: Text(
                            linked[id] == true ? 'Re-link' : 'Link',
                            semanticsLabel: linked[id] == true
                                ? 'Re-link $label'
                                : 'Link $label',
                          ),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: nrBlockGap),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    LucideIcon(
                      'lock',
                      size: 18,
                      color: AppTheme.textMutedOf(context),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        'You type your password into the real site. This app does not save it. '
                        'The signed-in session stays on your server and is used for searching and applying.',
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}
