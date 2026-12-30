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
  const AttentionBanner({super.key});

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

  /// Sends an OTP or a form answer; late form answers can be saved for next time.
  Future<void> _sendValue(int id, String value) async {
    final v = value.trim();
    if (v.isEmpty) return;
    try {
      final res = await requireClientFrom(ref)
          .call('attention_resolve', {'id': id, 'value': v});
      if (res.isError) {
        throw ApiException(res.error ?? 'The answer could not be sent.');
      }
      if (!mounted) return;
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
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Error: $e')));
      }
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
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 4),
            const _Step(
              '1',
              'Open the site here in the app, or in your own browser.',
            ),
            const _Step(
              '2',
              'Sign in, or complete any security check the site shows.',
            ),
            const _Step(
              '3',
              'Come back and tap "I\'m done, continue" so the application can go on.',
            ),
            const SizedBox(height: 12),
            NrButton(
              label: 'Open in the app',
              icon: 'smartphone',
              onPressed: () {
                Navigator.pop(ctx);
                _openInApp(r);
              },
            ),
            const SizedBox(height: 10),
            NrButton(
              label: "I'm done, continue",
              icon: 'check',
              kind: NrButtonKind.tonal,
              onPressed: () {
                Navigator.pop(ctx);
                _confirmResolved(id);
              },
            ),
            const SizedBox(height: 14),
            NrGroup(
              dividerIndent: 51,
              children: [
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
    final items = ref.watch(attentionProvider).value ?? const [];
    _poller.setActive(items.isNotEmpty);
    if (items.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final r in items)
          if (r['id'] is int && _sendingSkips.contains(r['id']))
            const SizedBox.shrink()
          else if (r['id'] is int && _pendingSkips.containsKey(r['id']))
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: NrGroup(
                key: ValueKey('skipped-undo-${r['id']}'),
                children: [
                  NrListRow(
                    title: 'Skipped',
                    padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
                    trailing: TextButton(
                      onPressed: () => _undoSkip(r['id'] as int),
                      child: const Text('Undo'),
                    ),
                  ),
                ],
              ),
            )
          else
            Padding(
              // Keyed by request id: the server lists newest first, so a new
              // request above must not hand this card's answer box to another.
              key: ValueKey('attention-card-${r['id']}'),
              padding: const EdgeInsets.only(bottom: 12),
              child: _request(context, r),
            ),
      ],
    );
  }

  Widget _request(BuildContext context, Map<String, dynamic> r) {
    final job = '${r['job'] ?? ''}'.trim();
    final location = '${r['location'] ?? ''}'.trim();
    final openUrl = '${r['open_url'] ?? ''}';
    final ink = AppTheme.warnOf(context);
    final quiet = AppTheme.textSecondaryOf(context);
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppTheme.warnSoftOf(context),
        borderRadius: BorderRadius.circular(AppTheme.radiusField),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              LucideIcon('clock', size: 16, color: ink),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  _timeLeft(r['minutes_left']),
                  style: nrText(
                    context,
                    size: 13,
                    weight: FontWeight.w700,
                    color: ink,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            _title(r),
            style: nrText(
              context,
              size: 20,
              weight: FontWeight.w800,
              height: 1.25,
            ),
          ),
          if (job.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              job,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: nrText(context, size: 15, color: quiet),
            ),
          ],
          if (location.isNotEmpty) ...[
            const SizedBox(height: 4),
            Row(
              children: [
                LucideIcon('map-pin', size: 15, color: quiet),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    location,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(context, size: 14, color: quiet),
                  ),
                ),
              ],
            ),
          ],
          if (_validPostingUrl('${r['url'] ?? ''}'))
            Align(
              alignment: Alignment.centerLeft,
              child: _QuietAction(
                label: r['kind'] == 'question' ? 'Open posting' : 'Open page',
                icon: 'external-link',
                flush: true,
                onPressed: () => openJobPosting(context, '${r['url']}'.trim()),
              ),
            ),
          const SizedBox(height: 14),
          if (r['has_image'] == true) ...[
            _CaptchaImage(
              key: ValueKey('captcha-img-${r['id']}'),
              attentionId: r['id'] as int,
            ),
            const SizedBox(height: 12),
          ],
          if (r['needs_value'] == true)
            _AnswerBox(
              key: ValueKey('answer-${r['id']}'),
              choices: _choices(r),
              multi: _isMulti(r),
              qtype: '${r['qtype'] ?? ''}',
              isCaptcha: r['qtype'] == 'captcha',
              reason: '${r['reason'] ?? ''}',
              numeric: r['kind'] == 'otp',
              onSend: (v) => _sendValue(r['id'] as int, v),
              onSkip: () => _skip(r['id'] as int),
            )
          else ...[
            NrButton(
              key: ValueKey('open-in-app-${r['id']}'),
              kind: NrButtonKind.needsYou,
              icon: 'smartphone',
              label: r['kind'] == 'login' ? 'Sign in here' : 'Open the check',
              onPressed: () => _openInApp(r),
            ),
            const SizedBox(height: 4),
            Wrap(
              alignment: WrapAlignment.center,
              children: [
                _QuietAction(
                  label: 'Use my browser',
                  onPressed: openUrl.isEmpty
                      ? null
                      : () => launchUrl(
                          Uri.parse(openUrl),
                          mode: LaunchMode.externalApplication,
                        ),
                ),
                _QuietAction(
                  label: 'How it works',
                  onPressed: () => _showGuidanceModal(r),
                ),
                _QuietAction(
                  label: 'Skip',
                  onPressed: () => _skip(r['id'] as int),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// Text action inside an apricot block, at least 48 high.
class _QuietAction extends StatelessWidget {
  const _QuietAction({
    required this.label,
    required this.onPressed,
    this.icon,
    this.flush = false,
  });
  final String label;
  final VoidCallback? onPressed;
  final String? icon;

  /// No side padding, to line up with the text above.
  final bool flush;

  @override
  Widget build(BuildContext context) {
    final ink = onPressed == null
        ? AppTheme.textMutedOf(context)
        : AppTheme.textOf(context);
    return TextButton(
      onPressed: onPressed,
      style: TextButton.styleFrom(
        foregroundColor: ink,
        minimumSize: const Size(48, 48),
        padding: EdgeInsets.symmetric(horizontal: flush ? 0 : 12),
        textStyle: nrText(context, size: 14, weight: FontWeight.w700),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            LucideIcon(icon!, size: 16, color: ink),
            const SizedBox(width: 6),
          ],
          Flexible(child: Text(label)),
        ],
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
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 14),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 28,
          height: 28,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: AppTheme.primarySoftOf(context),
            shape: BoxShape.circle,
          ),
          child: Text(
            number,
            textScaler: TextScaler.noScaling,
            style: nrText(
              context,
              size: 14,
              weight: FontWeight.w800,
              height: 1,
              color: AppTheme.primaryTextOf(context),
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(top: 3),
            child: Text(text, style: nrText(context, size: 15)),
          ),
        ),
      ],
    ),
  );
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
            style: nrText(
              context,
              size: 14,
              color: AppTheme.textSecondaryOf(context),
            ),
          );
        }
        return Container(
          width: double.infinity,
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            // The picture is dark text on white in both themes.
            color: Colors.white,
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
class _AnswerBox extends StatefulWidget {
  const _AnswerBox({
    super.key,
    required this.reason,
    required this.numeric,
    this.choices = const [],
    this.multi = false,
    this.qtype = '',
    this.isCaptcha = false,
    required this.onSend,
    required this.onSkip,
  });

  final String reason;
  final bool numeric;
  final List<String> choices;
  final bool multi;
  final String qtype;
  final bool isCaptcha;
  final Future<void> Function(String value) onSend;
  final VoidCallback onSkip;

  @override
  State<_AnswerBox> createState() => _AnswerBoxState();
}

class _AnswerBoxState extends State<_AnswerBox> {
  final _c = TextEditingController();
  final _selected = <String>{};
  List<String> _chipItems = [];
  bool _busy = false;

  bool get _isChipList =>
      !widget.isCaptcha &&
      !widget.numeric &&
      widget.choices.isEmpty &&
      isChipListQuestion({
        'question': widget.reason,
        'multi': widget.multi,
        'qtype': widget.qtype,
      });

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
      await widget.onSend(v);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final isMulti = widget.multi && widget.choices.isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (widget.reason.isNotEmpty) ...[
          Text(
            widget.reason,
            style: nrText(context, size: 15, weight: FontWeight.w600),
          ),
          const SizedBox(height: 10),
        ],
        if (isMulti) ...[
          Text(
            'Select one or more',
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 2,
            children: [
              for (final c in widget.choices)
                FilterChip(
                  backgroundColor: AppTheme.surfaceOf(context),
                  label: Text(c, overflow: TextOverflow.ellipsis),
                  selected: _selected.contains(c),
                  onSelected: (on) => setState(() {
                    if (on) {
                      _selected.add(c);
                    } else {
                      _selected.remove(c);
                    }
                  }),
                ),
            ],
          ),
          const SizedBox(height: 8),
        ] else if (_isChipList) ...[
          MultiItemChipField(
            items: _chipItems,
            controller: _c,
            enabled: !_busy,
            onChanged: (items) => setState(() => _chipItems = items),
          ),
          const SizedBox(height: 8),
        ] else ...[
          if (widget.choices.isNotEmpty) ...[
            Wrap(
              spacing: 8,
              runSpacing: 2,
              children: [
                for (final c in widget.choices)
                  ChoiceChip(
                    backgroundColor: AppTheme.surfaceOf(context),
                    label: Text(c, overflow: TextOverflow.ellipsis),
                    selected: _c.text == c,
                    onSelected: (_) => setState(() {
                      _c.text = c;
                      _c.selection = TextSelection.collapsed(offset: c.length);
                    }),
                  ),
              ],
            ),
            const SizedBox(height: 8),
          ],
          TextField(
            controller: _c,
            scrollPadding: const EdgeInsets.fromLTRB(20, 20, 20, 110),
            maxLength: 1000,
            maxLines: (widget.numeric || widget.isCaptcha) ? 1 : null,
            buildCounter: (
              _, {
              required currentLength,
              required isFocused,
              maxLength,
            }) => null,
            keyboardType: widget.numeric
                ? TextInputType.number
                : TextInputType.text,
            textInputAction: TextInputAction.send,
            autofillHints: widget.numeric
                ? const [AutofillHints.oneTimeCode]
                : null,
            decoration: InputDecoration(
              labelText: widget.isCaptcha
                  ? 'Type what the picture shows'
                  : widget.numeric
                  ? 'Verification code'
                  : 'Your answer',
              filled: true,
              fillColor: AppTheme.surfaceOf(context),
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(AppTheme.radiusObject),
              ),
            ),
            onSubmitted: (_) => _send(),
          ),
          const SizedBox(height: 8),
        ],
        const SizedBox(height: 4),
        Row(
          children: [
            _QuietAction(label: 'Skip', onPressed: widget.onSkip),
            const SizedBox(width: 8),
            Expanded(
              child: NrButton(
                label: 'Send',
                icon: 'send',
                kind: NrButtonKind.needsYou,
                busy: _busy,
                onPressed: _send,
              ),
            ),
          ],
        ),
      ],
    );
  }
}
