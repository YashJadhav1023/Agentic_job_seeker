import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../screens/remote_view_screen.dart';
import '../screens/tool_run_screen.dart' show requireClientFrom;
import '../theme.dart';
import 'job_widgets.dart' show openJobPosting;
import 'lucide_icon.dart';
import 'multi_item_input.dart';
import 'nextrole.dart';
import 'polling_helper.dart';

/// Everything the bot is waiting on right now: a code, a form answer, a sign-in
/// or a security check. One apricot block per request.
class AttentionBanner extends ConsumerStatefulWidget {
  const AttentionBanner({
    super.key,
    this.titleType = NrType.title,
    this.oneAtATime = false,
    this.answersOnly = false,
    this.firstId,
  });

  /// `display` when it is the first thing on its screen.
  final NrType titleType;

  /// Shows one request in full and counts the others in a row under it.
  final bool oneAtATime;

  /// Only the requests that are answered by typing: questions and codes.
  final bool answersOnly;

  /// The request an alert was about. It stands first.
  final Object? firstId;

  @override
  ConsumerState<AttentionBanner> createState() => _AttentionBannerState();
}

class _PendingSkip {
  _PendingSkip({required this.id, required this.client, required this.timer});
  final int id;
  final ApiClient client;
  final Timer timer;
}

class _AttentionBannerState extends ConsumerState<AttentionBanner>
    with WidgetsBindingObserver {
  static const _skipUndoDelay = Duration(seconds: 5);
  late final AdaptivePoller _poller;
  final _pendingSkips = <int, _PendingSkip>{};
  final _sendingSkips = <int>{};

  /// Requests with their other ways open.
  final _waysOpen = <Object?>{};

  /// The request in full with [AttentionBanner.oneAtATime]. It stays that one
  /// when a newer request arrives, so a half typed answer is not lost.
  Object? _first;
  bool _all = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _poller = AdaptivePoller(
      onPoll: () {
        if (mounted &&
            ref.read(clientProvider) != null &&
            !ref.read(attentionProvider).isLoading) {
          ref.invalidate(attentionProvider);
        }
      },
    )..start();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      _poller.handleLifecycle(state);

  @override
  void dispose() {
    final pending = _pendingSkips.values.toList();
    _pendingSkips.clear();
    for (final p in pending) {
      p.timer.cancel();
      unawaited(_sendSkip(p.client, p.id));
    }
    _poller.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<String?> _sendSkip(ApiClient client, int id) async {
    try {
      final result = await client.call('attention_resolve', {
        'id': id,
        'status': 'skipped',
      });
      if (result.isError) {
        return result.error ?? 'This request could not be skipped.';
      }
      return null;
    } catch (error) {
      return '$error';
    }
  }

  Future<void> _commitSkip(ApiClient client, int id) async {
    final err = await _sendSkip(client, id);
    if (!mounted) return;
    _sendingSkips.remove(id);
    if (err != null) {
      setState(() {});
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
      return;
    }
    ref.invalidate(attentionProvider);
  }

  void _undoSkip(int id) {
    final entry = _pendingSkips.remove(id);
    if (entry == null) return;
    entry.timer.cancel();
    if (mounted) setState(() {});
  }

  void _skip(int id) {
    if (_pendingSkips.containsKey(id) || _sendingSkips.contains(id)) return;
    final ApiClient client;
    try {
      client = requireClientFrom(ref);
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$error')));
      }
      return;
    }
    final timer = Timer(_skipUndoDelay, () {
      final entry = _pendingSkips.remove(id);
      if (entry == null) return;
      _sendingSkips.add(id);
      if (mounted) setState(() {});
      unawaited(_commitSkip(entry.client, entry.id));
    });
    setState(() {
      _pendingSkips[id] = _PendingSkip(id: id, client: client, timer: timer);
    });
  }

  /// The reply to an answer was lost. Says what the list tells about it.
  Future<String> _afterLostReply(int id) async {
    try {
      final open = await ref.refresh(attentionProvider.future);
      return open.any((r) => r['id'] == id)
          ? 'Your server did not confirm it and still waits for this answer. Send it again.'
          : 'No reply came, but this request is closed now. Follow the application in Activity.';
    } catch (_) {
      return 'No reply came. Check your connection, then look here again: the request goes away when your answer arrived.';
    }
  }

  /// Sends an OTP or a form answer; late form answers can be saved for next
  /// time. True when nothing more can be done with it here.
  Future<bool> _sendValue(int id, String value) async {
    final v = value.trim();
    if (v.isEmpty) return false;
    try {
      final res = await requireClientFrom(ref)
          .call('attention_resolve', {'id': id, 'value': v});
      if (res.isError) {
        throw ApiException(res.error ?? 'The answer could not be sent.');
      }
      if (!mounted) return true;
      final closed = res.result is Map && res.result['closed'] == true;
      final savedForNextTime =
          res.result is Map && res.result['saved_for_next_time'] == true;
      final result = res.result is Map ? res.result as Map : const {};
      ref.invalidate(attentionProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              closed
                  ? 'Sent. NextRole is carrying on.'
                  // A government id. It is held for this one form.
                  : result['once'] == true
                  ? 'Kept only for this application, for one day at most. It is not used anywhere else.'
                  : result['continues'] == true
                  ? 'Saved. The application will continue with it.'
                  : result['already_answered'] == true
                  ? 'This question was already answered. Nothing was changed.'
                  : result['invalid'] == true
                  ? 'That answer does not fit this question, so it was not saved. Try another one.'
                  : savedForNextTime
                  ? 'Too late for this form, but your answer was saved for next time.'
                  : 'This request has expired, so NextRole moved on.',
            ),
          ),
        );
      }
      return result['invalid'] != true;
    } catch (e) {
      if (!mounted) return false;
      final text = e is ApiException && e.maybeDone
          ? await _afterLostReply(id)
          : 'Error: $e';
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(text)));
      }
      return false;
    }
  }

  Future<void> _confirmResolved(int id) async {
    try {
      // Mark as done so the bot proceeds immediately without waiting for poll timeout
      final result = await requireClientFrom(ref)
          .call('attention_resolve', {'id': id, 'status': 'done'});
      if (result.isError) {
        throw ApiException(
          result.error ?? 'The request could not be resolved.',
        );
      }
      if (!mounted) return;
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Thanks. NextRole is carrying on. Follow it in Activity.',
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Error: $e')));
      }
    }
  }

  void _openInApp(Map<String, dynamic> r) {
    final id = r['id'] as int;
    final extra = <String, dynamic>{
      'site': '${r['site'] ?? ''}',
      'job': '${r['job'] ?? ''}',
      'open_url': '${r['open_url'] ?? ''}',
      'kind': '${r['kind'] ?? ''}',
    };
    if (GoRouter.maybeOf(context) != null) {
      context.push('/attention/$id/view', extra: extra);
    } else {
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => RemoteViewScreen(
            attentionId: id,
            site: extra['site'] as String?,
            job: extra['job'] as String?,
            fallbackUrl: extra['open_url'] as String?,
            kind: extra['kind'] as String?,
          ),
        ),
      );
    }
  }

  void _showGuidanceModal(Map<String, dynamic> r) {
    final site = '${r['site'] ?? 'the company site'}';
    final job = '${r['job'] ?? ''}';
    final login = '${r['kind'] ?? 'login'}' == 'login';
    final openUrl = '${r['open_url'] ?? ''}';
    final id = r['id'] as int;

    showNrSheet<void>(
      context,
      builder: (ctx) => NrSheet(
        title: login ? 'Sign in to $site' : 'Security check on $site',
        subtitle: job.isEmpty ? null : job,
        footer: NrButton(
          label: 'Open in the app',
          icon: 'smartphone',
          onPressed: () {
            Navigator.pop(ctx);
            _openInApp(r);
          },
        ),
        bodyPadding: EdgeInsets.zero,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(s16, s16, s16, s8),
              child: Column(
                spacing: s16,
                children: [
                  _Step(
                    '1',
                    'Open the site here in the app, or in your own browser.',
                  ),
                  _Step(
                    '2',
                    'Sign in, or complete any security check the site shows.',
                  ),
                  _Step(
                    '3',
                    'Come back and tap "I\'m done, continue" so the application can go on.',
                  ),
                ],
              ),
            ),
            NrListRow(
              icon: 'check',
              title: "I'm done, continue",
              onTap: () {
                Navigator.pop(ctx);
                _confirmResolved(id);
              },
            ),
            const Divider(indent: 72, endIndent: s16),
            NrListRow(
              icon: 'globe',
              title: 'Use my browser',
              subtitle: openUrl.isEmpty
                  ? 'Not available for this request.'
                  : null,
              onTap: openUrl.isEmpty
                  ? null
                  : () => launchUrl(
                      Uri.parse(openUrl),
                      mode: LaunchMode.externalApplication,
                    ),
            ),
            const Divider(indent: 72, endIndent: s16),
            NrListRow(
              icon: 'ban',
              title: 'Skip this job',
              trailing: const SizedBox.shrink(),
              onTap: () {
                Navigator.pop(ctx);
                _skip(id);
              },
            ),
          ],
        ),
      ),
    );
  }

  static bool _validPostingUrl(String raw) {
    final url = raw.trim();
    if (url.isEmpty || RegExp(r'\s').hasMatch(url)) return false;
    final uri = Uri.tryParse(url);
    return uri != null &&
        const {'http', 'https'}.contains(uri.scheme) &&
        uri.host.isNotEmpty;
  }

  static Map<String, dynamic> _expectMap(Map<String, dynamic> r) {
    var expect = r['expect'];
    if (expect is String && expect.trim().isNotEmpty) {
      try {
        expect = jsonDecode(expect);
      } on FormatException {
        return const {};
      }
    }
    return expect is Map ? expect.cast<String, dynamic>() : const {};
  }

  static List<String> _choices(Map<String, dynamic> r) {
    final raw = _expectMap(r)['choices'];
    if (raw is! List) return const [];
    return [
      for (final c in raw)
        if (c is String && c.trim().isNotEmpty) c,
    ];
  }

  static bool _isMulti(Map<String, dynamic> r) =>
      _expectMap(r)['multi'] == true;

  static String _title(Map<String, dynamic> r) {
    final site = '${r['site'] ?? ''}'.trim();
    final on = site.isEmpty ? 'the site' : site;
    return switch (r['kind']) {
      'login' => 'Sign in to $on',
      'otp' => 'Enter the code from $on',
      'question' => 'Question from $on',
      _ => 'Security check on $on',
    };
  }

  static String _timeLeft(Object? minutes) =>
      minutes == null ? 'Waiting for you' : '$minutes min left';

  @override
  Widget build(BuildContext context) {
    _poller.setVisible(TickerMode.valuesOf(context).enabled);
    final attention = ref.watch(attentionProvider);
    final items = [
      for (final r in attention.value ?? const <Map<String, dynamic>>[])
        if (!widget.answersOnly || r['needs_value'] == true) r,
    ];
    final asked = items.indexWhere((r) => r['id'] == widget.firstId);
    if (asked > 0) items.insert(0, items.removeAt(asked));
    _poller.setActive(items.isNotEmpty);

    final hidden = <Map<String, dynamic>>[];
    if (widget.oneAtATime && items.isNotEmpty) {
      if (!items.any((r) => r['id'] == _first)) {
        _all = false;
        _first = items.first['id'];
      }
      if (!_all) {
        hidden.addAll(
          items.where(
            (r) => r['id'] != _first && !_pendingSkips.containsKey(r['id']),
          ),
        );
      }
    }
    Widget undo(int id) => Padding(
      padding: const EdgeInsets.only(bottom: nrBlockGap),
      child: NrGroup(
        key: ValueKey('skipped-undo-$id'),
        children: [
          NrListRow(
            title: 'Skipped',
            trailing: NrLink('Undo', onPressed: () => _undoSkip(id)),
          ),
        ],
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Never look as if nobody is waiting when that is not known.
        if (attention.hasError)
          Padding(
            padding: const EdgeInsets.only(bottom: nrBlockGap),
            child: NrCard(
              key: const ValueKey('attention-unchecked'),
              padding: const EdgeInsets.symmetric(
                horizontal: s16,
                vertical: s8,
              ),
              child: NrPartError(
                'Requests from job sites could not be checked. One may be waiting for you.',
                onRetry: () => ref.invalidate(attentionProvider),
              ),
            ),
          ),
        for (final r in items)
          if (r['id'] is int && _sendingSkips.contains(r['id']))
            const SizedBox.shrink()
          else if (r['id'] is int && _pendingSkips.containsKey(r['id']))
            undo(r['id'] as int)
          else if (!hidden.contains(r))
            Padding(
              // Keyed by request id: the server lists newest first, so a new
              // request above must not hand this card's answer box to another.
              key: ValueKey('attention-card-${r['id']}'),
              padding: const EdgeInsets.only(bottom: nrBlockGap),
              child: _request(context, r),
            ),
        if (hidden.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: nrBlockGap),
            child: NrGroup(
              key: const ValueKey('attention-more'),
              children: [
                NrListRow(
                  icon: 'clock',
                  tint: NrTint.needsYou,
                  title:
                      '${hidden.length} more ${hidden.length == 1 ? 'is' : 'are'} waiting',
                  subtitle: hidden.map(_title).join(', '),
                  onTap: () => setState(() => _all = true),
                ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _request(BuildContext context, Map<String, dynamic> r) {
    final c = NrColors.of(context);
    final job = '${r['job'] ?? ''}'.trim();
    final location = '${r['location'] ?? ''}'.trim();
    final openUrl = '${r['open_url'] ?? ''}';
    final small = nrType(context, NrType.small);
    final asks = r['needs_value'] == true;
    final ways = <(String, String, VoidCallback)>[
      if (_validPostingUrl('${r['url'] ?? ''}'))
        (
          r['kind'] == 'question' ? 'Open posting' : 'Open page',
          'external-link',
          () => openJobPosting(context, '${r['url']}'.trim()),
        ),
      if (!asks) ...[
        if (openUrl.isNotEmpty)
          (
            'Use my browser',
            'globe',
            () => launchUrl(
              Uri.parse(openUrl),
              mode: LaunchMode.externalApplication,
            ),
          ),
        ('How it works', 'info', () => _showGuidanceModal(r)),
      ],
    ];
    final open = _waysOpen.contains(r['id']);
    final skip = WarmLink(
      'Skip',
      onPressed: () => _skip(r['id'] as int),
      semanticLabel: 'Skip this request',
    );
    return Container(
      padding: const EdgeInsets.fromLTRB(s16, s16, s16, s8),
      decoration: BoxDecoration(
        color: c.needsYouSoft,
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              LucideIcon('clock', size: s16, color: c.needsYouText),
              const SizedBox(width: s4),
              Expanded(
                child: Text(
                  _timeLeft(r['minutes_left']),
                  style: nrType(
                    context,
                    NrType.small,
                    strong: true,
                    color: c.needsYouText,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: s8),
          Text(_title(r), style: nrType(context, widget.titleType)),
          if (job.isNotEmpty) ...[
            const SizedBox(height: s8),
            Text(job, style: small),
          ],
          if (location.isNotEmpty) Text(location, style: small),
          const SizedBox(height: s16),
          if (r['has_image'] == true) ...[
            _CaptchaImage(
              key: ValueKey('captcha-img-${r['id']}'),
              attentionId: r['id'] as int,
            ),
            const SizedBox(height: s16),
          ],
          if (asks)
            _AnswerBox(
              key: ValueKey('answer-${r['id']}'),
              id: r['id'],
              choices: _choices(r),
              multi: _isMulti(r),
              qtype: '${r['qtype'] ?? ''}',
              isCaptcha: r['qtype'] == 'captcha',
              reason: '${r['reason'] ?? ''}',
              code: r['kind'] == 'otp',
              onSend: (v) => _sendValue(r['id'] as int, v),
            )
          else
            NrButton(
              key: ValueKey('open-in-app-${r['id']}'),
              kind: NrButtonKind.needsYou,
              label: r['kind'] == 'login' ? 'Sign in here' : 'Open the check',
              onPressed: () => _openInApp(r),
            ),
          const SizedBox(height: s8),
          OverflowBar(
            alignment: MainAxisAlignment.spaceBetween,
            children: [
              skip,
              if (ways.length == 1)
                WarmLink(ways.first.$1, onPressed: ways.first.$3)
              else if (ways.isNotEmpty)
                Semantics(
                  expanded: open,
                  child: WarmLink(
                    'Other ways',
                    icon: open ? 'chevron-up' : 'chevron-down',
                    onPressed: () => setState(
                      () => open
                          ? _waysOpen.remove(r['id'])
                          : _waysOpen.add(r['id']),
                    ),
                  ),
                ),
            ],
          ),
          if (open && ways.length > 1)
            for (final (label, icon, action) in ways)
              InkWell(
                borderRadius: BorderRadius.circular(AppTheme.radiusTile),
                onTap: action,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: s48),
                  child: Row(
                    children: [
                      LucideIcon(icon, size: s24, color: c.needsYouText),
                      const SizedBox(width: s16),
                      Expanded(
                        child: Text(
                          label,
                          style: nrType(context, NrType.text, strong: true),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
        ],
      ),
    );
  }
}

/// Words to tap inside an orange block, 48 high and flush with its text.
class WarmLink extends StatelessWidget {
  const WarmLink(
    this.label, {
    super.key,
    required this.onPressed,
    this.icon,
    this.semanticLabel,
    this.padding = EdgeInsets.zero,
    this.centred = false,
  });
  final String label;
  final VoidCallback onPressed;
  final String? icon;
  final String? semanticLabel;
  final EdgeInsets padding;

  /// In the middle of the width it is given, as a second button.
  final bool centred;

  @override
  Widget build(BuildContext context) {
    final ink = NrColors.of(context).needsYouText;
    return Semantics(
      container: true,
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(AppTheme.radiusTile),
        onTap: onPressed,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: s48, minWidth: s48),
          child: Padding(
            padding: padding,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              mainAxisAlignment: centred
                  ? MainAxisAlignment.center
                  : MainAxisAlignment.start,
              children: [
                Flexible(
                  child: Text(
                    label,
                    textAlign: centred ? TextAlign.center : null,
                    semanticsLabel: semanticLabel,
                    style: nrType(
                      context,
                      NrType.text,
                      strong: true,
                      color: ink,
                    ),
                  ),
                ),
                if (icon != null) ...[
                  const SizedBox(width: s4),
                  LucideIcon(icon!, size: s16, color: ink),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Numbered instruction.
class _Step extends StatelessWidget {
  const _Step(this.number, this.text);
  final String number;
  final String text;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: s32,
          height: s32,
          alignment: Alignment.center,
          decoration: BoxDecoration(color: c.selected, shape: BoxShape.circle),
          child: Text(
            number,
            textScaler: TextScaler.noScaling,
            style: nrType(context, NrType.text, strong: true, color: c.link),
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(top: s4),
            child: Text(text, style: nrType(context, NrType.text)),
          ),
        ),
      ],
    );
  }
}

/// Fetches a captcha crop PNG with the Bearer API token (never an unauthenticated Image.network).
class _CaptchaImage extends ConsumerStatefulWidget {
  const _CaptchaImage({super.key, required this.attentionId});
  final int attentionId;

  @override
  ConsumerState<_CaptchaImage> createState() => _CaptchaImageState();
}

class _CaptchaImageState extends ConsumerState<_CaptchaImage> {
  Future<List<int>>? _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<List<int>> _load() async {
    return requireClientFrom(ref).attentionImage(widget.attentionId);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<int>>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState == ConnectionState.waiting) {
          return const NrSkeleton(height: 88, radius: AppTheme.radiusObject);
        }
        final bytes = snap.data;
        if (snap.hasError || bytes == null || bytes.isEmpty) {
          return Text(
            'The picture could not be loaded. It may have expired.',
            style: nrType(context, NrType.small),
          );
        }
        return Container(
          width: double.infinity,
          padding: const EdgeInsets.all(s8),
          decoration: BoxDecoration(
            // The picture is dark text on white in both themes.
            color: NrColors.morningBlueLight.card,
            borderRadius: BorderRadius.circular(AppTheme.radiusObject),
          ),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 220),
            child: Image.memory(
              Uint8List.fromList(bytes),
              fit: BoxFit.contain,
              gaplessPlayback: true,
              semanticLabel: 'Captcha image',
            ),
          ),
        );
      },
    );
  }
}

/// Text box for a request the bot is waiting on (an OTP or a form answer).
class _AnswerBox extends ConsumerStatefulWidget {
  const _AnswerBox({
    super.key,
    required this.id,
    required this.reason,
    required this.code,
    this.choices = const [],
    this.multi = false,
    this.qtype = '',
    this.isCaptcha = false,
    required this.onSend,
  });

  final Object? id;
  final String reason;

  /// A code from an email or a message. Many have letters in them.
  final bool code;
  final List<String> choices;
  final bool multi;
  final String qtype;
  final bool isCaptcha;
  final Future<bool> Function(String value) onSend;

  @override
  ConsumerState<_AnswerBox> createState() => _AnswerBoxState();
}

class _AnswerBoxState extends ConsumerState<_AnswerBox> {
  final _c = TextEditingController();
  final _selected = <String>{};
  List<String> _chipItems = [];
  bool _busy = false;

  bool get _isChipList =>
      !widget.isCaptcha &&
      !widget.code &&
      widget.choices.isEmpty &&
      isChipListQuestion({
        'question': widget.reason,
        'multi': widget.multi,
        'qtype': widget.qtype,
      });

  late final _drafts = ref.read(answerDraftsProvider);

  @override
  void initState() {
    super.initState();
    if (widget.code || widget.isCaptcha) return;
    final draft = _drafts.read('live', widget.id, widget.reason);
    if (draft != null) {
      _c.text = draft.text;
      if (_isChipList) {
        _chipItems = [...draft.picked];
      } else {
        _selected.addAll(draft.picked.where(widget.choices.contains));
      }
    }
    _c.addListener(_keep);
  }

  void _keep({bool sent = false}) {
    if (widget.code || widget.isCaptcha) return;
    _drafts.write(
      'live',
      widget.id,
      widget.reason,
      sent
          ? null
          : AnswerDraft(
              text: _c.text,
              picked: _isChipList ? _chipItems : [..._selected],
            ),
    );
  }

  void _change(VoidCallback change) {
    setState(change);
    _keep();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_busy) return;
    final String v;
    if (_isChipList) {
      v = encodeMultiItems(_chipItems, pendingText: _c.text);
    } else if (widget.multi && widget.choices.isNotEmpty) {
      final ordered = [
        for (final o in widget.choices)
          if (_selected.contains(o)) o,
      ];
      if (ordered.isEmpty) return;
      v = jsonEncode(ordered);
    } else {
      v = _c.text.trim();
    }
    if (v.isEmpty) return;
    setState(() => _busy = true);
    try {
      if (await widget.onSend(v)) _keep(sent: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final isMulti = widget.multi && widget.choices.isNotEmpty;
    final c = NrColors.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.reason.isNotEmpty) ...[
          Text(
            widget.reason,
            style: nrType(context, NrType.text, strong: true),
          ),
          const SizedBox(height: s8),
        ],
        if (isMulti) ...[
          Text('Select one or more', style: nrType(context, NrType.small)),
          const SizedBox(height: s8),
          NrChoiceGrid<String>(
            multi: true,
            choices: [for (final v in widget.choices) NrChoice(v, v)],
            selected: _selected,
            onSelected: (v) => _change(() {
              if (!_selected.remove(v)) _selected.add(v);
            }),
          ),
        ] else if (_isChipList)
          MultiItemChipField(
            items: _chipItems,
            controller: _c,
            enabled: !_busy,
            onChanged: (items) => _change(() => _chipItems = items),
          )
        else ...[
          if (widget.choices.isNotEmpty) ...[
            NrChoiceGrid<String>(
              choices: [for (final v in widget.choices) NrChoice(v, v)],
              selected: {if (widget.choices.contains(_c.text)) _c.text},
              onSelected: (v) => setState(() {
                _c.text = v;
                _c.selection = TextSelection.collapsed(offset: v.length);
              }),
            ),
            const SizedBox(height: s16),
          ],
          NrLabelled(
            widget.isCaptcha
                ? 'Type what the picture shows'
                : widget.code
                ? 'Verification code'
                : 'Your answer',
            child: TextField(
              controller: _c,
              scrollPadding: const EdgeInsets.fromLTRB(s16, s16, s16, 112),
              maxLength: 1000,
              maxLines: (widget.code || widget.isCaptcha) ? 1 : null,
              buildCounter: (
                _, {
                required currentLength,
                required isFocused,
                maxLength,
              }) => null,
              // Letters and digits as they are typed, also in passwords.
              keyboardType: widget.code || widget.isCaptcha
                  ? TextInputType.visiblePassword
                  : TextInputType.text,
              autocorrect: !widget.code && !widget.isCaptcha,
              textInputAction: TextInputAction.send,
              autofillHints: widget.code
                  ? const [AutofillHints.oneTimeCode]
                  : null,
              decoration: InputDecoration(filled: true, fillColor: c.card),
              onSubmitted: (_) => _send(),
            ),
          ),
        ],
        const SizedBox(height: s16),
        NrButton(
          label: 'Send',
          kind: NrButtonKind.needsYou,
          busy: _busy,
          onPressed: _send,
        ),
      ],
    );
  }
}
