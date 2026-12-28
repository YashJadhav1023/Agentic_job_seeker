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
import 'multi_item_input.dart';
import 'polling_helper.dart';

/// Interactive Human Interface: prompts the user when a career portal requires
/// account creation, sign-in, or a security verification check.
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
      final result = await client
          .call('attention_resolve', {'id': id, 'status': 'skipped'});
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
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(err)));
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
      ref.invalidate(attentionProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              closed
                  ? 'Sent. The bot is continuing.'
                  : savedForNextTime
                      ? 'Bot moved on, but your answer was saved for next time.'
                      : 'This request has expired; the bot moved on.',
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
              'Your update was sent. Check Progress for the next step.',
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
    final site = '${r['site'] ?? 'Company Portal'}';
    final job = '${r['job'] ?? ''}';
    final kind = '${r['kind'] ?? 'login'}';
    final openUrl = '${r['open_url'] ?? ''}';
    final id = r['id'] as int;

    showModalBottomSheet(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: AppTheme.surfaceOf(context),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(ctx).bottom),
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(8),
                      decoration: BoxDecoration(
                        color: AppTheme.warning.withValues(alpha: 0.15),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Icon(
                        Icons.person_pin_rounded,
                        color: AppTheme.warnOf(context),
                        size: 22,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            kind == 'login'
                                ? 'Sign In / Account Required'
                                : 'Security Check Required',
                            style: TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 16,
                              color: AppTheme.textOf(context),
                            ),
                          ),
                          Text(
                            site,
                            style: TextStyle(
                              fontSize: 12.5,
                              color: AppTheme.textSecondaryOf(context),
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip: 'Close',
                      icon: const Icon(Icons.close_rounded),
                      onPressed: () => Navigator.pop(ctx),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                if (job.isNotEmpty) ...[
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: AppTheme.surfaceOf(context),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: AppTheme.borderOf(context)),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Target Position:',
                          style: TextStyle(
                            fontSize: 11.5,
                            color: AppTheme.textMutedOf(context),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          job,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: AppTheme.textOf(context),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 16),
                ],
                Text(
                  'How it works:',
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 13.5,
                    color: AppTheme.textOf(context),
                  ),
                ),
                const SizedBox(height: 8),
                _buildStep(
                  '1',
                  'Tap "Open in app" (recommended on phone) or "Open Browser" (noVNC fallback).',
                ),
                _buildStep(
                  '2',
                  'Sign in to your account or complete any security check shown on the site.',
                ),
                _buildStep(
                  '3',
                  'Return here and tap "I\'ve Logged In — Continue Application" so your application can resume.',
                ),
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    icon: const Icon(Icons.touch_app_rounded, size: 18),
                    label: const Text(
                      'Open in app',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    onPressed: () {
                      Navigator.pop(ctx);
                      _openInApp(r);
                    },
                  ),
                ),
                const SizedBox(height: 10),
                LayoutBuilder(
                  builder: (context, constraints) {
                    final stack =
                        constraints.maxWidth < 340 ||
                        MediaQuery.textScalerOf(context).scale(1) > 1.25;
                    final skipButton = OutlinedButton(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _skip(id);
                      },
                      child: const Text(
                        'Skip Job',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    );
                    final openButton = OutlinedButton.icon(
                      icon: const Icon(Icons.open_in_browser_rounded, size: 18),
                      label: const Text(
                        'Open Browser',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      onPressed: openUrl.isEmpty
                          ? null
                          : () {
                              launchUrl(
                                Uri.parse(openUrl),
                                mode: LaunchMode.externalApplication,
                              );
                            },
                    );
                    if (stack) {
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          openButton,
                          const SizedBox(height: 10),
                          skipButton,
                        ],
                      );
                    }
                    return Row(
                      children: [
                        Expanded(child: skipButton),
                        const SizedBox(width: 10),
                        Expanded(flex: 2, child: openButton),
                      ],
                    );
                  },
                ),
                const SizedBox(height: 10),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.tonalIcon(
                    icon: const Icon(
                      Icons.check_circle_outline_rounded,
                      size: 18,
                    ),
                    label: const Text("I've Logged In — Continue Application"),
                    onPressed: () {
                      Navigator.pop(ctx);
                      _confirmResolved(id);
                    },
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildStep(String num, String text) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 18,
            height: 18,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: AppTheme.primarySoftOf(context),
              shape: BoxShape.circle,
              border: Border.all(color: AppTheme.primaryOf(context), width: 1),
            ),
            child: Text(
              num,
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.bold,
                color: AppTheme.primaryOf(context),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 12.5,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
        ],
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

  static bool _isMulti(Map<String, dynamic> r) => _expectMap(r)['multi'] == true;

  static String _title(Map<String, dynamic> r) {
    final site = '${r['site']}';
    switch (r['kind']) {
      case 'login':
        return 'Account / Login Required: $site';
      case 'otp':
        return 'Code needed: $site';
      case 'question':
        return 'Question from $site';
      default:
        return 'Human Verification: $site';
    }
  }

  @override
  Widget build(BuildContext context) {
    _poller.setVisible(TickerMode.valuesOf(context).enabled);
    final items = ref.watch(attentionProvider).value ?? const [];
    _poller.setActive(items.isNotEmpty);
    if (items.isEmpty) return const SizedBox.shrink();

    return Column(
      children: [
        for (final r in items)
          if (r['id'] is int && _sendingSkips.contains(r['id']))
            const SizedBox.shrink()
          else if (r['id'] is int && _pendingSkips.containsKey(r['id']))
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Container(
                key: ValueKey('skipped-undo-${r['id']}'),
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                decoration: BoxDecoration(
                  color: AppTheme.surfaceOf(context),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: AppTheme.borderOf(context)),
                ),
                child: Row(
                  children: [
                    Icon(
                      Icons.skip_next_rounded,
                      size: 18,
                      color: AppTheme.textMutedOf(context),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      'Skipped -',
                      style: TextStyle(
                        fontSize: 13,
                        color: AppTheme.textSecondaryOf(context),
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    TextButton(
                      onPressed: () => _undoSkip(r['id'] as int),
                      child: const Text('Undo'),
                    ),
                  ],
                ),
              ),
            )
          else
            Padding(
            // Keyed by request id: the server lists newest first, so a new
            // request above must not hand this card's answer box to another.
            key: ValueKey('attention-card-${r['id']}'),
            padding: const EdgeInsets.only(bottom: 12),
            child: Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(
                  color: AppTheme.warning.withValues(alpha: 0.5),
                  width: 1.2,
                ),
                boxShadow: [
                  BoxShadow(
                    color: AppTheme.warning.withValues(alpha: 0.08),
                    blurRadius: 10,
                    offset: const Offset(0, 3),
                  ),
                ],
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.all(6),
                        decoration: BoxDecoration(
                          color: AppTheme.warning.withValues(alpha: 0.15),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Icon(
                          Icons.front_hand_rounded,
                          color: AppTheme.warnOf(context),
                          size: 18,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _title(r),
                              style: TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13.5,
                                color: AppTheme.textOf(context),
                              ),
                            ),
                            if ('${r['job'] ?? ''}'.isNotEmpty)
                              Text(
                                '${r['job']}',
                                style: TextStyle(
                                  color: AppTheme.textSecondaryOf(context),
                                  fontSize: 12,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                          ],
                        ),
                      ),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 7,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          color: AppTheme.warning.withValues(alpha: 0.15),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text(
                          r['minutes_left'] == null
                              ? 'Awaiting input'
                              : '${r['minutes_left']}m left',
                          style: TextStyle(
                            color: AppTheme.warnOf(context),
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  if ('${r['location'] ?? ''}'.trim().isNotEmpty) ...[
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        Icon(
                          Icons.location_on_outlined,
                          size: 14,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                        const SizedBox(width: 4),
                        Expanded(
                          child: Text(
                            '${r['location']}'.trim(),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: AppTheme.textSecondaryOf(context),
                              fontSize: 12,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                  if (_validPostingUrl('${r['url'] ?? ''}'))
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        icon: const Icon(Icons.open_in_new_rounded, size: 16),
                        label: Text(
                          r['kind'] == 'question' ? 'Open posting' : 'Open page',
                        ),
                        onPressed: () =>
                            openJobPosting(context, '${r['url']}'.trim()),
                      ),
                    ),
                  const SizedBox(height: 12),
                  if (r['has_image'] == true) ...[
                    _CaptchaImage(
                      key: ValueKey('captcha-img-${r['id']}'),
                      attentionId: r['id'] as int,
                    ),
                    const SizedBox(height: 10),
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
                  else
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      alignment: WrapAlignment.end,
                      children: [
                        TextButton(
                          onPressed: () => _skip(r['id'] as int),
                          child: Text(
                            'Skip',
                            style: TextStyle(color: AppTheme.textMutedOf(context)),
                          ),
                        ),
                        const SizedBox(width: 8),
                        OutlinedButton.icon(
                          icon: const Icon(
                            Icons.info_outline_rounded,
                            size: 16,
                          ),
                          label: const Text('Help & Steps'),
                          onPressed: () => _showGuidanceModal(r),
                        ),
                        OutlinedButton.icon(
                          icon: const Icon(
                            Icons.open_in_browser_rounded,
                            size: 16,
                          ),
                          label: const Text('Sign In / Register'),
                          onPressed: '${r['open_url'] ?? ''}'.isEmpty
                              ? null
                              : () => launchUrl(
                                  Uri.parse('${r['open_url']}'),
                                  mode: LaunchMode.externalApplication,
                                ),
                        ),
                        FilledButton.icon(
                          key: ValueKey('open-in-app-${r['id']}'),
                          icon: const Icon(
                            Icons.touch_app_rounded,
                            size: 16,
                          ),
                          label: const Text('Open in app'),
                          onPressed: () => _openInApp(r),
                        ),
                      ],
                    ),
                ],
              ),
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
          return Container(
            height: 72,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              border: Border.all(color: AppTheme.borderOf(context)),
              borderRadius: BorderRadius.circular(10),
            ),
            child: const SizedBox(
              width: 20,
              height: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          );
        }
        final bytes = snap.data;
        if (snap.hasError || bytes == null || bytes.isEmpty) {
          return Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              border: Border.all(color: AppTheme.borderOf(context)),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Text(
              'Captcha image could not be loaded (it may have expired).',
              style: TextStyle(fontSize: 12, color: AppTheme.textMutedOf(context)),
            ),
          );
        }
        return Container(
          width: double.infinity,
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(color: AppTheme.borderOf(context)),
            borderRadius: BorderRadius.circular(10),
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
      final ordered = [for (final o in widget.choices) if (_selected.contains(o)) o];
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
            style: TextStyle(
              fontSize: 12.5,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          const SizedBox(height: 8),
        ],
        if (isMulti) ...[
          Text(
            'Select one or more',
            style: TextStyle(
              fontSize: 11.5,
              fontWeight: FontWeight.w600,
              color: AppTheme.textMutedOf(context),
            ),
          ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: [
              for (final c in widget.choices)
                FilterChip(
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
              runSpacing: 4,
              children: [
                for (final c in widget.choices)
                  ChoiceChip(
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
            buildCounter:
                (_, {required currentLength, required isFocused, maxLength}) =>
                    null,
            keyboardType: widget.numeric
                ? TextInputType.number
                : TextInputType.text,
            textInputAction: TextInputAction.send,
            autofillHints: widget.numeric
                ? const [AutofillHints.oneTimeCode]
                : null,
            decoration: InputDecoration(
              labelText: widget.isCaptcha
                  ? 'Enter captcha text'
                  : widget.numeric
                      ? 'Verification code'
                      : 'Your answer',
              border: const OutlineInputBorder(),
            ),
            onSubmitted: (_) => _send(),
          ),
          const SizedBox(height: 8),
        ],
        Row(
          mainAxisAlignment: MainAxisAlignment.end,
          children: [
            TextButton(
              onPressed: widget.onSkip,
              child: Text(
                'Skip',
                style: TextStyle(color: AppTheme.textMutedOf(context)),
              ),
            ),
            const SizedBox(width: 8),
            FilledButton.icon(
              icon: const Icon(Icons.send_rounded, size: 16),
              label: const Text('Send'),
              onPressed: _busy ? null : _send,
            ),
          ],
        ),
      ],
    );
  }
}
