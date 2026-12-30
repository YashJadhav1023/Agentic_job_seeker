import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../screens/tool_run_screen.dart' show requireClientFrom;
import '../theme.dart';

/// Full-screen in-app remote browser for login and security-check attention waits.
///
/// Streams JPEG frames over the authenticated API (`GET /api/v1/attention/:id/view/frame`)
/// and forwards allowlisted touch, scroll, key, text, and navigation commands without
/// exposing VNC/CDP ports or requiring pinch-zoom in an external browser.
class RemoteViewScreen extends ConsumerStatefulWidget {
  const RemoteViewScreen({
    super.key,
    required this.attentionId,
    this.site,
    this.job,
    this.fallbackUrl,
    this.kind,
    this.pollInterval = const Duration(milliseconds: 500),
    this.slowConnectAfter = const Duration(seconds: 8),
  });

  final int attentionId;
  final String? site;
  final String? job;
  final String? fallbackUrl;
  final String? kind;
  final Duration pollInterval;
  final Duration slowConnectAfter;

  @override
  ConsumerState<RemoteViewScreen> createState() => _RemoteViewScreenState();
}

class _RemoteViewScreenState extends ConsumerState<RemoteViewScreen>
    with WidgetsBindingObserver {
  final _textController = TextEditingController();
  final _transformController = TransformationController();

  Timer? _timer;
  Timer? _tapClearTimer;
  Timer? _slowTimer;
  bool _foreground = true;
  bool _pollInFlight = false;
  int _pollGen = 0;
  bool _sending = false;
  bool _resolving = false;
  bool _obscureText = true;
  bool _ended = false;

  Uint8List? _frameBytes;
  String? _etag;
  int _pageWidth = 1280;
  int _pageHeight = 780;
  String _pageUrl = '';
  String _pageTitle = '';
  String? _errorText;
  Offset? _lastTapNormalized;
  bool _connectSlow = false;
  bool _captureFailed = false;
  String _sessionState = '';

  bool get _canNav =>
      !_ended &&
      !_sending &&
      (_frameBytes != null ||
          _sessionState == 'active' ||
          _sessionState == 'starting');

  String get _connectionMessage {
    if (_captureFailed) return 'Could not capture the page. Retrying…';
    if (_connectSlow) return 'Page is still loading or blocked by the site.';
    return switch (_sessionState) {
      'waiting' => 'Waiting for the browser session…',
      'starting' => 'Starting the browser…',
      'active' => 'Waiting for the live page…',
      _ => 'Connecting to live page...',
    };
  }

  void _startSlowTimer() {
    _connectSlow = false;
    _slowTimer?.cancel();
    _slowTimer = Timer(widget.slowConnectAfter, () {
      if (mounted && _frameBytes == null && !_ended) {
        setState(() => _connectSlow = true);
      }
    });
  }

  String _endedMessageFrom(ApiException e) {
    if (e.status == 401) {
      return 'Authentication expired. Check your API token in Settings.';
    }
    final msg = e.message.trim();
    if (msg.contains('skipped') || msg.contains('Completed')) {
      return msg;
    }
    return 'This browser session has ended or expired.';
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _startSlowTimer();
    _schedulePoll(Duration.zero);
  }

  void _cancelPoll() {
    _pollGen++;
    _pollInFlight = false;
    _timer?.cancel();
    _timer = null;
  }

  void _endSession(String message) {
    _slowTimer?.cancel();
    _cancelPoll();
    _textController.clear();
    if (!mounted) return;
    setState(() {
      _ended = true;
      _resolving = false;
      _errorText = message;
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final active = state == AppLifecycleState.resumed;
    if (_foreground == active) return;
    _foreground = active;
    _cancelPoll();
    if (active && !_ended && !_resolving) {
      _schedulePoll(Duration.zero);
    } else if (!active) {
      _textController.clear();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _tapClearTimer?.cancel();
    _slowTimer?.cancel();
    _textController.clear();
    _textController.dispose();
    _transformController.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _schedulePoll(Duration delay) {
    _timer?.cancel();
    if (!mounted || !_foreground || _ended) return;
    _timer = Timer(delay, () {
      if (mounted && _foreground && !_ended) {
        unawaited(_fetchFrame());
      }
    });
  }

  Future<void> _fetchFrame() async {
    if (_pollInFlight || _ended || !_foreground || !mounted) return;
    final client = ref.read(clientProvider);
    if (client == null) {
      _endSession('Connect your server in Settings first.');
      return;
    }
    final gen = _pollGen;
    _pollInFlight = true;
    var nextDelay = widget.pollInterval;
    try {
      final frame = await client.attentionViewFrame(
        widget.attentionId,
        etag: _etag,
      );
      if (!mounted || _ended || _resolving || !_foreground || gen != _pollGen) {
        return;
      }
      setState(() {
        _errorText = null;
        if (frame.statusCode == 204) {
          final isCaptureFailure = frame.captureError == 'capture_failed';
          // A short capture failure keeps the typed text; any other loss of the page clears it.
          if (!isCaptureFailure) {
            _textController.clear();
          }
          if (_frameBytes != null) {
            // Reconnect without sending the old ETag or targeting stale pixels.
            _frameBytes = null;
            _etag = null;
            _pageTitle = _pageUrl = '';
            _startSlowTimer();
          }
          _sessionState = frame.sessionState;
          _captureFailed = isCaptureFailure;
        } else if (frame.statusCode == 200 && frame.bytes != null) {
          _slowTimer?.cancel();
          _captureFailed = _connectSlow = false;
          _frameBytes = frame.bytes;
          _etag = frame.etag;
          _pageWidth = frame.width;
          _pageHeight = frame.height;
          _pageUrl = frame.url;
          _pageTitle = frame.title;
        } else if (frame.statusCode == 304) {
          _pageWidth = frame.width;
          _pageHeight = frame.height;
          _pageUrl = frame.url;
          _pageTitle = frame.title;
        }
      });
    } on ApiException catch (e) {
      if (!mounted || _ended || _resolving || !_foreground || gen != _pollGen) {
        return;
      }
      if (e.status == 404 || e.status == 401) {
        _endSession(_endedMessageFrom(e));
        return;
      }
      setState(() => _errorText = e.message);
      nextDelay = const Duration(seconds: 2);
    } catch (e) {
      if (!mounted || _ended || _resolving || !_foreground || gen != _pollGen) {
        return;
      }
      setState(() => _errorText = 'Connection interrupted. Retrying...');
      nextDelay = const Duration(seconds: 2);
    } finally {
      if (gen == _pollGen) {
        _pollInFlight = false;
        if (mounted && _foreground && !_ended && !_resolving) {
          _schedulePoll(nextDelay);
        }
      }
    }
  }

  Future<void> _sendInput(
    Map<String, dynamic> cmd, {
    bool clearText = false,
    bool allowWithoutFrame = false,
  }) async {
    if (_ended || _sending || (!allowWithoutFrame && _frameBytes == null)) return;
    final client = ref.read(clientProvider);
    if (client == null) return;
    setState(() => _sending = true);
    try {
      await client.attentionViewInput(widget.attentionId, cmd);
      if (!mounted || _ended) return;
      if (clearText) {
        _textController.clear();
      }
      if (_errorText != null) {
        setState(() => _errorText = null);
      }
      _schedulePoll(const Duration(milliseconds: 120));
    } on ApiException catch (e) {
      if (!mounted || _ended) return;
      if (e.status == 404 || e.status == 401) {
        _endSession(_endedMessageFrom(e));
      } else {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _sendText() async {
    final text = _textController.text;
    if (text.isEmpty) return;
    await _sendInput({'type': 'text', 'text': text}, clearText: true);
  }

  Future<void> _resolve(String status) async {
    if (_resolving) return;
    setState(() => _resolving = true);
    _cancelPoll();
    try {
      final result = await requireClientFrom(ref).call(
        'attention_resolve',
        {'id': widget.attentionId, 'status': status},
      );
      if (result.isError) {
        throw ApiException(result.error ?? 'Could not update request.');
      }
      if (!mounted) return;
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      final msg = status == 'done'
          ? 'Sent. The bot is continuing.'
          : 'Skipped this job.';
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
      if (Navigator.of(context).canPop()) {
        Navigator.of(context).pop();
      } else {
        _endSession(msg);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _resolving = false);
        _schedulePoll(widget.pollInterval);
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('$e')));
      }
    }
  }

  String _resolvedFallbackUrl() {
    final explicit = (widget.fallbackUrl ?? '').trim();
    if (explicit.isNotEmpty) return explicit;
    final items = ref.read(attentionProvider).value ?? const [];
    for (final item in items) {
      if (item['id'] == widget.attentionId) {
        return '${item['open_url'] ?? ''}'.trim();
      }
    }
    return '';
  }

  Future<void> _openFallback() async {
    final raw = _resolvedFallbackUrl();
    final uri = Uri.tryParse(raw);
    if (uri == null ||
        (uri.scheme != 'https' && uri.scheme != 'http') ||
        uri.host.isEmpty) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Fallback browser link is invalid.')),
        );
      }
      return;
    }
    try {
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (!opened && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not open external browser.')),
        );
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not open external browser.')),
        );
      }
    }
  }

  /// Compute the rendered `BoxFit.contain` rectangle for the remote page image.
  Rect _containRect(Size boxSize) {
    if (boxSize.width <= 0 ||
        boxSize.height <= 0 ||
        _pageWidth <= 0 ||
        _pageHeight <= 0) {
      return Rect.zero;
    }
    final pageAspect = _pageWidth / _pageHeight;
    final boxAspect = boxSize.width / boxSize.height;
    double rw;
    double rh;
    if (boxAspect > pageAspect) {
      rh = boxSize.height;
      rw = rh * pageAspect;
    } else {
      rw = boxSize.width;
      rh = rw / pageAspect;
    }
    final dx = (boxSize.width - rw) / 2;
    final dy = (boxSize.height - rh) / 2;
    return Rect.fromLTWH(dx, dy, rw, rh);
  }

  void _handleTap(TapUpDetails details, Size boxSize) {
    if (_frameBytes == null || _ended) return;
    final rect = _containRect(boxSize);
    if (rect.isEmpty || !rect.contains(details.localPosition)) return;
    final nx = ((details.localPosition.dx - rect.left) / rect.width)
        .clamp(0.0, 1.0);
    final ny = ((details.localPosition.dy - rect.top) / rect.height)
        .clamp(0.0, 1.0);
    _tapClearTimer?.cancel();
    setState(() => _lastTapNormalized = Offset(nx, ny));
    _tapClearTimer = Timer(const Duration(milliseconds: 450), () {
      if (mounted) setState(() => _lastTapNormalized = null);
    });
    unawaited(_sendInput({'type': 'click', 'x': nx, 'y': ny}));
  }

  String _headerTitle() {
    final direct = (widget.site ?? '').trim();
    if (direct.isNotEmpty) return direct;
    final items = ref.watch(attentionProvider).value ?? const [];
    for (final item in items) {
      if (item['id'] == widget.attentionId) {
        final s = '${item['site'] ?? ''}'.trim();
        if (s.isNotEmpty) return s;
      }
    }
    return _pageTitle.isNotEmpty ? _pageTitle : 'Remote Browser';
  }

  @override
  Widget build(BuildContext context) {
    final fallbackUrl = _resolvedFallbackUrl();
    final title = _headerTitle();
    final sub = _pageUrl.isNotEmpty ? _pageUrl : (widget.job ?? '').trim();

    return Scaffold(
      appBar: AppBar(
        titleSpacing: 4,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
            if (sub.isNotEmpty)
              Text(
                sub,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 11.5,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Page back',
            icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
            onPressed: !_canNav
                ? null
                : () => _sendInput(
                    {'type': 'nav', 'action': 'back'},
                    allowWithoutFrame: true,
                  ),
          ),
          IconButton(
            tooltip: 'Reload page',
            icon: const Icon(Icons.refresh_rounded, size: 20),
            onPressed: !_canNav
                ? null
                : () => _sendInput(
                    {'type': 'nav', 'action': 'reload'},
                    allowWithoutFrame: true,
                  ),
          ),
          if (fallbackUrl.isNotEmpty)
            IconButton(
              tooltip: 'Open in browser (noVNC)',
              icon: const Icon(Icons.open_in_browser_rounded, size: 20),
              onPressed: _openFallback,
            ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            if (_errorText != null && !_ended)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 6,
                ),
                color: AppTheme.warning.withValues(alpha: 0.16),
                child: Text(
                  _errorText!,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    color: AppTheme.warnOf(context),
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            Expanded(
              child: ColoredBox(
                color: const Color(0xFF0A1328),
                child: _ended
                    ? _EndedView(
                        message:
                            _errorText ??
                            'This browser session has ended or expired.',
                        onBack: () {
                          if (Navigator.of(context).canPop()) {
                            Navigator.of(context).pop();
                          }
                        },
                      )
                    : _frameBytes == null
                    ? Center(
                        child: SingleChildScrollView(
                          padding: const EdgeInsets.all(24),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (!_captureFailed) ...[
                                const SizedBox.square(
                                  dimension: 32,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 3,
                                    color: Colors.white,
                                    backgroundColor: Color(0xFF233859),
                                  ),
                                ),
                                const SizedBox(height: 12),
                              ],
                              Text(
                                _connectionMessage,
                                style: const TextStyle(color: Colors.white70),
                                textAlign: TextAlign.center,
                              ),
                              if ((_captureFailed || _connectSlow) && fallbackUrl.isNotEmpty) ...[
                                const SizedBox(height: 16),
                                OutlinedButton.icon(
                                  onPressed: _openFallback,
                                  icon: const Icon(Icons.open_in_browser_rounded, size: 18),
                                  label: const Text('Open in browser (noVNC)'),
                                  style: OutlinedButton.styleFrom(
                                    foregroundColor: Colors.white,
                                    backgroundColor: Colors.transparent,
                                    side: const BorderSide(color: Colors.white38),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      )
                    : LayoutBuilder(
                        builder: (context, constraints) {
                          final boxSize = Size(
                            constraints.maxWidth,
                            constraints.maxHeight,
                          );
                          final rect = _containRect(boxSize);
                          return InteractiveViewer(
                            transformationController: _transformController,
                            minScale: 1.0,
                            maxScale: 4.0,
                            child: GestureDetector(
                              key: const ValueKey('remote-view-canvas'),
                              behavior: HitTestBehavior.opaque,
                              onTapUp: (d) => _handleTap(d, boxSize),
                              child: SizedBox(
                                width: boxSize.width,
                                height: boxSize.height,
                                child: Stack(
                                  children: [
                                    Positioned.fromRect(
                                      rect: rect,
                                      child: Image.memory(
                                        _frameBytes!,
                                        fit: BoxFit.fill,
                                        gaplessPlayback: true,
                                        filterQuality: FilterQuality.medium,
                                      ),
                                    ),
                                    if (_lastTapNormalized != null)
                                      Positioned(
                                        left:
                                            rect.left +
                                            _lastTapNormalized!.dx * rect.width -
                                            14,
                                        top:
                                            rect.top +
                                            _lastTapNormalized!.dy *
                                                rect.height -
                                            14,
                                        child: IgnorePointer(
                                          child: Container(
                                            width: 28,
                                            height: 28,
                                            decoration: BoxDecoration(
                                              shape: BoxShape.circle,
                                              color: AppTheme.primary
                                                  .withValues(alpha: 0.28),
                                              border: Border.all(
                                                color: Colors.white,
                                                width: 2,
                                              ),
                                            ),
                                          ),
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                            ),
                          );
                        },
                      ),
              ),
            ),
            if (!_ended)
              Container(
                decoration: BoxDecoration(
                  color: AppTheme.surfaceOf(context),
                  border: Border(
                    top: BorderSide(color: AppTheme.borderOf(context)),
                  ),
                ),
                padding: const EdgeInsets.fromLTRB(10, 8, 10, 10),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: [
                          _KeyChip(
                            label: 'Scroll Up',
                            icon: Icons.keyboard_arrow_up_rounded,
                            onTap: _frameBytes == null
                                ? null
                                : () => _sendInput({
                                    'type': 'wheel',
                                    'dx': 0,
                                    'dy': -360,
                                  }),
                          ),
                          _KeyChip(
                            label: 'Scroll Down',
                            icon: Icons.keyboard_arrow_down_rounded,
                            onTap: _frameBytes == null
                                ? null
                                : () => _sendInput({
                                    'type': 'wheel',
                                    'dx': 0,
                                    'dy': 360,
                                  }),
                          ),
                          _KeyChip(
                            label: 'Tab',
                            onTap: _frameBytes == null
                                ? null
                                : () =>
                                    _sendInput({'type': 'key', 'key': 'Tab'}),
                          ),
                          _KeyChip(
                            label: 'Enter',
                            onTap: _frameBytes == null
                                ? null
                                : () =>
                                    _sendInput({'type': 'key', 'key': 'Enter'}),
                          ),
                          _KeyChip(
                            label: 'Backspace',
                            icon: Icons.backspace_outlined,
                            onTap: _frameBytes == null
                                ? null
                                : () => _sendInput({
                                    'type': 'key',
                                    'key': 'Backspace',
                                  }),
                          ),
                          _KeyChip(
                            label: 'Esc',
                            onTap: _frameBytes == null
                                ? null
                                : () => _sendInput({
                                    'type': 'key',
                                    'key': 'Escape',
                                  }),
                          ),
                          if (fallbackUrl.isNotEmpty)
                            _KeyChip(
                              label: 'noVNC',
                              icon: Icons.open_in_new_rounded,
                              onTap: _openFallback,
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            key: const ValueKey('remote-view-text-input'),
                            controller: _textController,
                            enabled: _frameBytes != null,
                            obscureText: _obscureText,
                            autocorrect: false,
                            enableSuggestions: false,
                            enableIMEPersonalizedLearning: false,
                            textInputAction: TextInputAction.send,
                            onSubmitted: (_) => _sendText(),
                            decoration: InputDecoration(
                              isDense: true,
                              hintText: 'Type into active field...',
                              border: const OutlineInputBorder(),
                              contentPadding: const EdgeInsets.symmetric(
                                horizontal: 10,
                                vertical: 10,
                              ),
                              suffixIcon: IconButton(
                                tooltip: _obscureText
                                    ? 'Show text'
                                    : 'Hide text',
                                icon: Icon(
                                  _obscureText
                                      ? Icons.visibility_outlined
                                      : Icons.visibility_off_outlined,
                                  size: 18,
                                ),
                                onPressed: () => setState(
                                  () => _obscureText = !_obscureText,
                                ),
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        FilledButton(
                          key: const ValueKey('remote-view-send'),
                          onPressed: (_sending || _frameBytes == null)
                              ? null
                              : _sendText,
                          child: const Text('Send'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    LayoutBuilder(
                      builder: (context, constraints) {
                        final stack =
                            constraints.maxWidth < 310 ||
                            MediaQuery.textScalerOf(context).scale(1) > 1.3;
                        final skipBtn = OutlinedButton(
                          onPressed: _resolving
                              ? null
                              : () => _resolve('skipped'),
                          child: const Text(
                            'Skip Job',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        );
                        final doneBtn = FilledButton.icon(
                          key: const ValueKey('remote-view-done'),
                          icon: const Icon(
                            Icons.check_circle_outline_rounded,
                            size: 18,
                          ),
                          label: const Text(
                            'Done, continue',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          onPressed: _resolving ? null : () => _resolve('done'),
                        );
                        if (stack) {
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              doneBtn,
                              const SizedBox(height: 6),
                              skipBtn,
                            ],
                          );
                        }
                        return Row(
                          children: [
                            Expanded(child: skipBtn),
                            const SizedBox(width: 8),
                            Expanded(flex: 2, child: doneBtn),
                          ],
                        );
                      },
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

class _KeyChip extends StatelessWidget {
  const _KeyChip({required this.label, required this.onTap, this.icon});

  final String label;
  final VoidCallback? onTap;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(right: 6),
      child: ActionChip(
        avatar: icon == null ? null : Icon(icon, size: 15),
        label: Text(label, style: const TextStyle(fontSize: 12)),
        visualDensity: VisualDensity.compact,
        onPressed: onTap,
      ),
    );
  }
}

class _EndedView extends StatelessWidget {
  const _EndedView({required this.message, required this.onBack});

  final String message;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.browser_not_supported_rounded,
              color: Colors.white70,
              size: 40,
            ),
            const SizedBox(height: 12),
            Text(
              message,
              style: const TextStyle(color: Colors.white, fontSize: 14),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            FilledButton(onPressed: onBack, child: const Text('Back')),
          ],
        ),
      ),
    );
  }
}
