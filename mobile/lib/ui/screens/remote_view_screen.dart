import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../screens/tool_run_screen.dart' show requireClientFrom;
import '../theme.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import '../widgets/nr_glass.dart';
import '../widgets/remote_controls.dart';
import '../widgets/remote_frame_loop.dart';

/// Full-screen in-app remote browser for login and security-check attention waits.
///
/// Frames come over the authenticated API (`GET /api/v1/attention/:id/view/frame`) through a [RemoteFrameLoop];
/// allowlisted touch, scroll, key, text and navigation commands go out through a [RemoteInputQueue]. The two run
/// side by side, so a waiting frame never holds back a tap and a travelling tap never blocks the next one.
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
  final _canvasKey = GlobalKey();
  final _typeBoxKey = GlobalKey();
  final _meter = RemoteLinkMeter();

  late final RemoteFrameLoop _loop;
  late final RemoteInputQueue _queue;
  Timer? _slowTimer;
  Timer? _noteTimer;
  Timer? _warmTimer;
  bool _foreground = true;
  bool _resolving = false;
  bool _obscureText = true;
  bool _ended = false;
  bool _fullScreen = false;
  bool _controlsInFullScreen = false;

  /// The page keys stand there while the typing box is in use, or by their
  /// button.
  bool _keysOpen = false;
  bool _typeBoxActive = false;
  RemoteTouch _touch = RemoteTouch.tap;
  RemoteLink _link = RemoteLink.connecting;
  String? _note;
  IconData? _noteIcon;
  Object? _lastSendError;

  Uint8List? _frameBytes;
  int _pageWidth = 1280;
  int _pageHeight = 780;
  String _pageUrl = '';
  String _pageTitle = '';
  String? _errorText;
  bool _connectSlow = false;
  bool _captureFailed = false;
  String _sessionState = '';

  bool get _canNav =>
      !_ended &&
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
      return 'Authentication expired. Check your access code in Settings.';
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
    _loop = RemoteFrameLoop(
      pollInterval: widget.pollInterval,
      fetch: _fetchFrame,
      onFrame: _onFrame,
      onError: _onFrameError,
    );
    _queue = RemoteInputQueue(
      canBatch: () => _loop.features.batch,
      canResend: () => _loop.features.resend,
      onRetry: () {
        _meter.failed();
        _updateLink();
      },
      send: _sendCommands,
      onRoundTrip: (time) {
        _meter
          ..recovered()
          ..add(time);
        _updateLink();
      },
    );
    _startSlowTimer();
    _connect();
  }

  void _connect() {
    if (ref.read(clientProvider) == null) {
      scheduleMicrotask(
        () => _endSession('Connect your server in Settings first.'),
      );
      return;
    }
    _loop.start();
    unawaited(_warmUp());
    // Inside the client's one-minute idle limit, so a tap after a long read is as quick as the others.
    _warmTimer?.cancel();
    _warmTimer = Timer.periodic(
      const Duration(seconds: 45),
      (_) => unawaited(_timeRoundTrip()),
    );
  }

  /// Opens the connection the first tap will use, then times one plain round trip on it for the connection label.
  Future<void> _warmUp() async {
    if (await ref.read(clientProvider)?.warmUp() ?? false) {
      await _timeRoundTrip();
    }
  }

  Future<void> _timeRoundTrip() async {
    if (!mounted || !_loop.running) return;
    final watch = Stopwatch()..start();
    if (!(await ref.read(clientProvider)?.warmUp() ?? false)) return;
    if (!mounted) return;
    _meter.add(watch.elapsed);
    _updateLink();
  }

  void _updateLink() {
    final next = _meter.link;
    if (mounted && !_ended && next != _link) setState(() => _link = next);
  }

  void _endSession(String message) {
    _slowTimer?.cancel();
    _warmTimer?.cancel();
    _loop.stop();
    _queue.close();
    _textController.clear();
    if (!mounted) return;
    _setFullScreen(false);
    setState(() {
      _ended = true;
      _resolving = false;
      _errorText = message;
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // `inactive` is only a covered screen, such as the notification shade the owner opens to read a code.
    if (state == AppLifecycleState.inactive) return;
    final active = state == AppLifecycleState.resumed;
    if (_foreground == active) return;
    _foreground = active;
    if (!active) {
      _loop.stop();
      _warmTimer?.cancel();
      _queue.clear();
      _textController.clear();
    } else if (!_ended && !_resolving) {
      _connect();
    }
  }

  @override
  void dispose() {
    _loop.stop();
    _queue.close();
    _slowTimer?.cancel();
    _noteTimer?.cancel();
    _warmTimer?.cancel();
    if (_fullScreen) _showSystemBars(true);
    _textController.clear();
    _textController.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<RemoteViewFrame> _fetchFrame({
    String? etag,
    required int waitMs,
    String? quality,
    int? maxWidth,
    required Future<void> abort,
  }) {
    final client = ref.read(clientProvider);
    if (client == null) {
      throw ApiException('Connect your server in Settings first.', status: 401);
    }
    return client.attentionViewFrame(
      widget.attentionId,
      etag: etag,
      waitMs: waitMs,
      quality: quality,
      maxWidth: maxWidth,
      abort: abort,
    );
  }

  void _onFrame(RemoteViewFrame frame) {
    if (!mounted || _ended) return;
    _meter.recovered();
    setState(() {
      _link = _meter.link;
      _errorText = null;
      if (frame.statusCode == 204) {
        final isCaptureFailure = frame.captureError == 'capture_failed';
        // A short capture failure keeps the typed text; any other loss of the page clears it.
        if (!isCaptureFailure) {
          _textController.clear();
        }
        if (_frameBytes != null) {
          // Never aim at a picture that is no longer the page.
          _frameBytes = null;
          _pageTitle = _pageUrl = '';
          _startSlowTimer();
        }
        _sessionState = frame.sessionState;
        _captureFailed = isCaptureFailure;
        return;
      }
      if (frame.statusCode == 200 && frame.bytes != null) {
        _slowTimer?.cancel();
        _captureFailed = _connectSlow = false;
        _frameBytes = frame.bytes;
      }
      _pageWidth = frame.width;
      _pageHeight = frame.height;
      _pageUrl = frame.url;
      _pageTitle = frame.title;
    });
  }

  bool _onFrameError(Object error) {
    if (!mounted || _ended) return false;
    if (error is ApiException && (error.status == 404 || error.status == 401)) {
      _endSession(_endedMessageFrom(error));
      return false;
    }
    // The last picture stays; the loop asks again with the same session and tag.
    _meter.failed();
    setState(() {
      _link = _meter.link;
      _errorText = error is ApiException && error.status != null
          ? error.message
          : 'Connection interrupted. Retrying...';
    });
    return true;
  }

  Future<void> _sendCommands(
    List<Map<String, dynamic>> commands,
    int seq,
  ) async {
    final client = ref.read(clientProvider);
    if (client == null) throw const RemoteInputDropped();
    if (_loop.features.batch) {
      await client.attentionViewInputBatch(widget.attentionId, commands, seq);
    } else {
      await client.attentionViewInput(widget.attentionId, commands.single);
    }
  }

  /// Queues one command. True once the server accepted it.
  Future<bool> _sendInput(
    Map<String, dynamic> cmd, {
    bool allowWithoutFrame = false,
  }) async {
    if (_ended || _resolving || (!allowWithoutFrame && _frameBytes == null)) {
      return false;
    }
    final error = await _queue.add(cmd);
    if (!mounted || _ended) return error == null;
    if (error == null) {
      _loop.nudge();
      return true;
    }
    if (error is RemoteInputDropped || identical(error, _lastSendError)) {
      return false; // Already reported for the command that failed first.
    }
    _lastSendError = error;
    if (error is ApiException && (error.status == 404 || error.status == 401)) {
      _endSession(_endedMessageFrom(error));
    } else if (error is ApiException && error.status != null) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(content: Text(error.message)));
    } else {
      _meter.failed();
      _updateLink();
      _showNote(
        'No reply. Look at the page before you try again.',
        Icons.wifi_off_rounded,
      );
    }
    return false;
  }

  void _showNote(String text, IconData icon, {bool stay = false}) {
    _noteTimer?.cancel();
    if (!mounted) return;
    setState(() {
      _note = text;
      _noteIcon = icon;
    });
    if (stay) return;
    _noteTimer = Timer(const Duration(milliseconds: 1600), () {
      if (mounted) setState(() => _note = null);
    });
  }

  /// Sends with a note that says when the server has it.
  Future<bool> _sendNoted(
    List<Map<String, dynamic>> commands, {
    required String sending,
    required String sent,
  }) async {
    if (_frameBytes == null || _ended) return false;
    _showNote(sending, Icons.schedule_rounded, stay: true);
    final results = await Future.wait([
      for (final c in commands) _sendInput(c),
    ]);
    if (!mounted || _ended) return false;
    final ok = !results.contains(false);
    if (ok) {
      _showNote(sent, Icons.check_rounded);
    } else if (_note == sending) {
      setState(() => _note = null);
    }
    return ok;
  }

  Future<void> _sendText() async {
    final text = _textController.text;
    if (text.isEmpty || _frameBytes == null) return;
    _textController.clear();
    final ok = await _sendNoted(
      [
        for (final part in splitRemoteText(text))
          {'type': 'text', 'text': part},
      ],
      sending: 'Sending your text',
      sent: 'Text sent',
    );
    // Give the text back for another try, unless the owner moved on or left.
    if (!ok &&
        mounted &&
        !_ended &&
        _foreground &&
        _frameBytes != null &&
        _textController.text.isEmpty) {
      _textController.text = text;
    }
  }

  Future<void> _paste() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final text = data?.text ?? '';
    if (!mounted) return;
    if (text.isEmpty) {
      _showNote(
        'Nothing to paste. Copy some text first.',
        Icons.info_outline_rounded,
      );
      return;
    }
    if (text.length > 5000) {
      _showNote('That text is too long to paste.', Icons.info_outline_rounded);
      return;
    }
    final type = _loop.features.paste ? 'paste' : 'text';
    await _sendNoted(
      [
        for (final part in splitRemoteText(text)) {'type': type, 'text': part},
      ],
      sending: 'Pasting',
      sent: 'Pasted',
    );
  }

  void _sendKey(String key, String label) {
    HapticFeedback.selectionClick();
    unawaited(
      _sendNoted(
        [
          {'type': 'key', 'key': key},
        ],
        sending: 'Sending $label',
        sent: '$label sent',
      ),
    );
  }

  Future<void> _onTouch(RemoteTouch touch, Offset at) async {
    if (_touch == RemoteTouch.doubleTap || _touch == RemoteTouch.hold) {
      setState(() => _touch = RemoteTouch.tap); // These two are for one touch.
    }
    await _sendInput({
      'type': switch (touch) {
        RemoteTouch.doubleTap => 'dblclick',
        RemoteTouch.hold => 'longpress',
        _ => 'click',
      },
      'x': at.dx,
      'y': at.dy,
    });
  }

  Future<void> _onDrag(Offset from, Offset to) => _sendInput({
    'type': 'drag',
    'x': from.dx,
    'y': from.dy,
    'x2': to.dx,
    'y2': to.dy,
  });

  void _onScroll(Offset at, Offset pixels) {
    double cap(double v) => v.clamp(-2000.0, 2000.0).roundToDouble();
    unawaited(
      _sendInput({
        if (_loop.features.scroll) ...{
          'type': 'scroll',
          'x': at.dx,
          'y': at.dy,
        } else
          'type': 'wheel',
        'dx': cap(pixels.dx),
        'dy': cap(pixels.dy),
      }),
    );
  }

  void _showSystemBars(bool show) => unawaited(
    SystemChrome.setEnabledSystemUIMode(
      show ? SystemUiMode.edgeToEdge : SystemUiMode.immersiveSticky,
    ),
  );

  void _setFullScreen(bool value) {
    if (value == _fullScreen) return;
    _showSystemBars(!value);
    setState(() {
      _fullScreen = value;
      _controlsInFullScreen = false;
    });
  }

  Future<void> _resolve(String status) async {
    if (_resolving) return;
    // Whatever was typed or tapped just before "I'm done" must arrive first.
    if (status == 'done' && _queue.busy) {
      setState(() => _resolving = true);
      await _queue.idle.timeout(const Duration(seconds: 5), onTimeout: () {});
      if (!mounted || _ended) return;
    }
    setState(() => _resolving = true);
    _loop.stop();
    try {
      final result = await requireClientFrom(
        ref,
      ).call('attention_resolve', {'id': widget.attentionId, 'status': status});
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
        if (_foreground && !_ended) _loop.start();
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

  /// One line on what to do here. A problem takes its place.
  Widget _hint(BuildContext context) {
    final error = _errorText;
    final (fill, ink) = nrToneColors(
      context,
      error != null ? NrTone.needsYou : NrTone.info,
    );
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        width: double.infinity,
        // Always this high: a shorter hint must not move the page under the
        // finger.
        constraints: BoxConstraints(
          minHeight:
              MediaQuery.textScalerOf(context).scale(16) *
                  (nrVeryLargeText(context) ? 3 : 2) +
              s16,
        ),
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
        color: fill,
        child: Text(
          error ??
              _touch.hint ??
              (widget.kind == 'login'
                      ? "Sign in below, then tap I'm done."
                      : "Finish what the page asks, then tap I'm done.") +
                  // Large text needs the height for the page.
                  (nrLargeText(context)
                      ? ''
                      : ' Slide to scroll, pinch to zoom.'),
          // A problem is never cut, nor is large text.
          maxLines: error != null || nrLargeText(context) ? null : 2,
          style: nrType(context, NrType.small, strong: true, color: ink),
        ),
      ),
    );
  }

  /// The page before its first picture: quiet, on the dark picture area.
  Widget _connecting(bool hasFallback) {
    final c = remoteStage(context);
    final stuck = _captureFailed || _connectSlow;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(s24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (!_captureFailed) ...[
              SizedBox.square(
                dimension: s32,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: c.text,
                  backgroundColor: c.soft,
                ),
              ),
              const SizedBox(height: s16),
            ],
            Text(
              _connectionMessage,
              style: nrType(context, NrType.text, color: c.text),
              textAlign: TextAlign.center,
            ),
            if (stuck && hasFallback) ...[
              const SizedBox(height: s16),
              OutlinedButton.icon(
                onPressed: _openFallback,
                icon: LucideIcon('external-link', size: s24, color: c.text),
                label: const Text('Open in browser'),
                style: OutlinedButton.styleFrom(
                  foregroundColor: c.text,
                  backgroundColor: Colors.transparent,
                  side: BorderSide(color: c.controlEdge),
                ),
              ),
            ] else if (stuck && ref.watch(attentionProvider).hasError) ...[
              const SizedBox(height: s16),
              // The address is in the list of requests, which did not load.
              Text(
                'The link for your own browser could not be loaded.',
                style: nrType(context, NrType.small, color: c.text2),
                textAlign: TextAlign.center,
              ),
              TextButton(
                style: TextButton.styleFrom(foregroundColor: c.link),
                onPressed: () => ref.invalidate(attentionProvider),
                child: const Text('Try again'),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _picture(String fallbackUrl) {
    final bytes = _frameBytes;
    final features = _loop.features;
    return ColoredBox(
      color: remoteStage(context).ground,
      child: _ended
          ? _EndedView(
              message:
                  _errorText ?? 'This browser session has ended or expired.',
              onBack: () {
                if (Navigator.of(context).canPop()) {
                  Navigator.of(context).pop();
                }
              },
            )
          : Stack(
              fit: StackFit.expand,
              children: [
                if (bytes == null)
                  _connecting(fallbackUrl.isNotEmpty)
                else
                  RemoteCanvas(
                    key: _canvasKey,
                    bytes: bytes,
                    page: Size(_pageWidth.toDouble(), _pageHeight.toDouble()),
                    touch: _touch,
                    allowHold: features.longPress,
                    onTouch: _onTouch,
                    onDrag: features.drag ? _onDrag : null,
                    onScroll: _onScroll,
                  ),
                if (_note != null)
                  Positioned(
                    top: s8,
                    left: s8,
                    right: _fullScreen ? 120 : s8,
                    child: IgnorePointer(
                      child: Align(
                        alignment: Alignment.topCenter,
                        child: RemoteBubble(text: _note!, icon: _noteIcon),
                      ),
                    ),
                  ),
                if (_fullScreen)
                  Positioned(
                    top: s8,
                    right: s8,
                    child: RemoteFullScreenButtons(
                      controlsShown: _controlsInFullScreen,
                      onControls: () => setState(
                        () => _controlsInFullScreen = !_controlsInFullScreen,
                      ),
                      onExit: () => _setFullScreen(false),
                    ),
                  ),
              ],
            ),
    );
  }

  /// [side] is the landscape panel, where typing comes first because the keys do not all fit. [tight] leaves only what
  /// typing needs, for an open phone keyboard. [finish] keeps Skip job and I'm done.
  Widget _controls({
    required bool side,
    required bool tight,
    required bool finish,
  }) {
    // In full screen one button already shows the keyboard and the keys.
    final fixed = side || _fullScreen;
    final showKeys = fixed || tight || _typeBoxActive || _keysOpen;
    final keys = RemoteKeyPanel(
      enabled: _frameBytes != null && !_resolving,
      features: _loop.features,
      touch: _touch,
      showTouch: !tight,
      wrap: side,
      onTouchMode: (mode) => setState(() => _touch = mode),
      onKey: _sendKey,
      onPaste: () => unawaited(_paste()),
      onClear: () => unawaited(
        _sendNoted(
          [
            {'type': 'clear'},
          ],
          sending: 'Clearing the field',
          sent: 'Field cleared',
        ),
      ),
      onScroll: (direction) => _onScroll(
        const Offset(.5, .5),
        Offset(0, direction * _pageHeight * .6),
      ),
    );
    final typeBox = Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onFocusChange: (active) {
        if (mounted && active != _typeBoxActive) {
          setState(() => _typeBoxActive = active);
        }
      },
      child: RemoteTypeBox(
        key: _typeBoxKey,
        controller: _textController,
        enabled: _frameBytes != null && !_resolving,
        obscure: _obscureText,
        onObscure: (value) => setState(() => _obscureText = value),
        onSend: () => unawaited(_sendText()),
        keysShown: showKeys,
        // While the box is in use the keys belong to it.
        onKeys: fixed || tight || _typeBoxActive
            ? null
            : () => setState(() => _keysOpen = !_keysOpen),
      ),
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!side && showKeys) ...[keys, const SizedBox(height: s8)],
        typeBox,
        if (finish) ...[
          const SizedBox(height: s8),
          RemoteFinishRow(
            busy: _resolving,
            onDone: () => unawaited(_resolve('done')),
            onSkip: () => unawaited(_resolve('skipped')),
          ),
        ],
        if (side) ...[const SizedBox(height: s8), keys],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final fallbackUrl = _resolvedFallbackUrl();
    final title = _headerTitle();
    final sub = _pageUrl.isNotEmpty ? _pageUrl : (widget.job ?? '').trim();
    final screen = MediaQuery.sizeOf(context);
    final typing = MediaQuery.viewInsetsOf(context).bottom > 0;
    final side = !_ended && screen.width > screen.height && screen.height < 520;
    final showControls = !_ended && (!_fullScreen || _controlsInFullScreen);
    final c = NrColors.of(context);
    final edge = BorderSide(color: c.hairline);
    // Skip job and I'm done stay while typing, unless the keyboard leaves too
    // little of the page.
    final room = screen.height - MediaQuery.viewInsetsOf(context).bottom >= 480;

    final picture = Expanded(child: _picture(fallbackUrl));
    final Widget body;
    if (side) {
      body = Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          picture,
          if (showControls)
            Container(
              width: math.min(320, screen.width * .44),
              decoration: BoxDecoration(
                color: c.card,
                border: Border(left: edge),
              ),
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(s8),
                child: _controls(side: true, tight: typing, finish: !typing),
              ),
            ),
        ],
      );
    } else {
      final tight = typing || (_fullScreen && _controlsInFullScreen);
      body = Column(
        children: [
          picture,
          if (showControls)
            Container(
              decoration: BoxDecoration(
                color: c.card,
                border: Border(top: edge),
              ),
              padding: const EdgeInsets.all(s8),
              child: _controls(
                side: false,
                tight: tight,
                finish: !tight || (!_fullScreen && room),
              ),
            ),
        ],
      );
    }

    final pill = RemoteLinkPill(link: _link);
    final address = sub.isEmpty
        ? null
        : Text(
            sub,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: nrType(context, NrType.small),
          );
    // Connection, full screen and the menu are in the bar, which stays while
    // the owner types. On a low screen the connection stands beside the
    // address.
    final lines = side ? 40 : 56;
    final bar = AppBar(
      titleSpacing: s4,
      backgroundColor: c.card,
      toolbarHeight: math.max(
        side ? s48 : s64,
        MediaQuery.textScalerOf(context).scale(lines.toDouble()) + s8,
      ),
      title: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: nrType(context, NrType.text, strong: true),
          ),
          if (side)
            Row(
              children: [
                if (!_ended) ...[pill, const SizedBox(width: s8)],
                if (address != null) Expanded(child: address),
              ],
            )
          else ...[
            ?address,
            if (!_ended) pill,
          ],
        ],
      ),
      actions: [
        if (!_ended)
          IconButton(
            tooltip: 'Full screen',
            icon: const Icon(Icons.fullscreen_rounded, size: s24),
            onPressed: _frameBytes == null ? null : () => _setFullScreen(true),
          ),
        RemotePageMenu(
          features: _loop.features,
          quality: _loop.quality,
          onQuality: (q) => setState(() => _loop.quality = q),
          onNav: !_canNav
              ? null
              : (action) => _sendInput({
                  'type': 'nav',
                  'action': action,
                }, allowWithoutFrame: true),
          onOpenBrowser: fallbackUrl.isEmpty ? null : _openFallback,
        ),
        const SizedBox(width: s4),
      ],
    );

    return PopScope(
      canPop: !_fullScreen,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) _setFullScreen(false);
      },
      // The page belongs to someone else: solid bars and no light over it.
      child: NrGlassScope(
        glass: false,
        child: Scaffold(
          // The strip under the controls belongs to them.
          backgroundColor: _fullScreen ? null : c.card,
          appBar: _fullScreen ? null : bar,
          body: SafeArea(
            child: Column(
              children: [
                // While typing, or on a low screen, only a problem is worth the space.
                if (!_ended &&
                    (_errorText != null ||
                        (_frameBytes != null &&
                            !typing &&
                            !_fullScreen &&
                            (!side || _touch.hint != null))))
                  _hint(context),
                Expanded(child: body),
              ],
            ),
          ),
        ),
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
    final c = remoteStage(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(s24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            LucideIcon('circle-x', color: c.text2, size: 40),
            const SizedBox(height: s16),
            Text(
              message,
              style: nrType(context, NrType.text, strong: true, color: c.text),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: s16),
            NrButton(label: 'Back', expand: false, onPressed: onBack),
          ],
        ),
      ),
    );
  }
}
