import 'dart:async';
import 'dart:math' as math;

import '../../api/client.dart';

/// Picture quality the owner picks for the live window.
enum RemoteQuality {
  auto('auto', null),
  high('high', null),
  low('low', 720);

  const RemoteQuality(this.query, this.maxWidth);
  final String query;
  final int? maxWidth;
}

/// What the server can do, from its `X-Remote-Features` header. A server without the header gets only the commands
/// that every version understands.
class RemoteFeatures {
  const RemoteFeatures(this.tokens);
  const RemoteFeatures.legacy() : tokens = null;

  final Set<String>? tokens;

  bool has(String name) => tokens?.contains(name) ?? false;

  bool get longPoll => has('wait_ms');
  bool get batch => has('batch');
  bool get quality => has('quality');
  bool get doubleTap => has('dblclick');
  bool get longPress => has('longpress');
  bool get drag => has('drag');
  bool get scroll => has('scroll');
  bool get paste => has('paste');
  bool get clear => has('clear');
  bool get forward => has('forward');

  /// Shift+Tab, Ctrl+A and Ctrl+Z.
  bool get comboKeys => has('shortcuts');

  /// A repeated batch with the same number is accepted but not applied twice.
  bool get resend => has('seq');
}

typedef RemoteFrameFetch = Future<RemoteViewFrame> Function({
  String? etag,
  required int waitMs,
  String? quality,
  int? maxWidth,
  required Future<void> abort,
});

/// Fetches frames one after another, on its own, so input never waits for it.
///
/// Newer server: each request is held until the picture changes, so a change arrives half a round trip after it
/// happens and a still page costs one request per [longPollWait]. Older server: asks every [pollInterval], and
/// faster for a moment after each input.
class RemoteFrameLoop {
  RemoteFrameLoop({
    required this.fetch,
    required this.onFrame,
    required this.onError,
    this.pollInterval = const Duration(milliseconds: 500),
    this.longPollWait = const Duration(seconds: 8),
  });

  final RemoteFrameFetch fetch;
  final void Function(RemoteViewFrame frame) onFrame;

  /// Return false to stop the loop (the session is over).
  final bool Function(Object error) onError;
  final Duration pollInterval;

  /// Below the server's ten-second viewer timeout, so the page keeps being captured.
  final Duration longPollWait;

  static const _afterInput = Duration(milliseconds: 120);
  static const _firstRetry = Duration(seconds: 2);
  static const _maxRetry = Duration(seconds: 8);

  RemoteFeatures features = const RemoteFeatures.legacy();
  String? _etag;
  RemoteQuality _quality = RemoteQuality.auto;
  Timer? _timer;
  Completer<void>? _abort;
  int _gen = 0;
  int _failures = 0;
  int _quickPolls = 0;
  bool _running = false;
  bool _inFlight = false;

  bool get running => _running;
  RemoteQuality get quality => _quality;

  set quality(RemoteQuality value) {
    if (value == _quality) return;
    _quality = value;
    // Same page, different picture: ask again without the old tag. The held request is left to finish by itself, so
    // its connection stays usable.
    _etag = null;
    if (_running) {
      _gen++;
      _abort = null;
      _inFlight = false;
      _schedule(Duration.zero);
    }
  }

  void start() {
    if (_running) return;
    _running = true;
    _failures = 0;
    _schedule(Duration.zero);
  }

  /// Stops and drops the held request. The frame tag is kept, so [start] carries on with the same session.
  void stop() {
    _running = false;
    _gen++;
    _inFlight = false;
    _timer?.cancel();
    _timer = null;
    final abort = _abort;
    _abort = null;
    if (abort != null && !abort.isCompleted) abort.complete();
  }

  /// Call after an input. A held request already reports the change; only polling needs a push.
  void nudge() {
    if (!_running || features.longPoll) return;
    _quickPolls = 4;
    if (!_inFlight) _schedule(_shorter(_afterInput, pollInterval));
  }

  static Duration _shorter(Duration a, Duration b) => a < b ? a : b;

  void _schedule(Duration delay) {
    _timer?.cancel();
    if (_running) _timer = Timer(delay, () => unawaited(_once()));
  }

  Future<void> _once() async {
    if (!_running || _inFlight) return;
    final gen = _gen;
    final abort = _abort = Completer<void>();
    _inFlight = true;
    // Guards against a tight loop if the server answers "no change" at once.
    var answeredEarly = true;
    final floor = Timer(pollInterval, () => answeredEarly = false);
    Duration next;
    try {
      final frame = await fetch(
        etag: _etag,
        // After a break, ask for an answer at once, so the owner sees that the connection is back.
        waitMs: features.longPoll && _failures == 0
            ? longPollWait.inMilliseconds
            : 0,
        quality: features.quality ? _quality.query : null,
        maxWidth: features.quality ? _quality.maxWidth : null,
        abort: abort.future,
      );
      if (gen != _gen) return;
      _failures = 0;
      // A 304 without the header (some proxies trim it) says nothing about the server's version.
      if (frame.features != null) {
        features = RemoteFeatures(frame.features);
      } else if (frame.statusCode != 304) {
        features = const RemoteFeatures.legacy();
      }
      if (frame.statusCode != 304) _etag = frame.etag;
      onFrame(frame);
      if (gen != _gen) return;
      if (features.longPoll &&
          (!answeredEarly || (frame.statusCode == 200 && _etag != null))) {
        next = Duration.zero;
      } else if (_quickPolls > 0) {
        _quickPolls--;
        next = _shorter(_afterInput, pollInterval);
      } else {
        next = pollInterval;
      }
    } catch (error) {
      if (gen != _gen) return;
      if (!onError(error)) {
        stop();
        return;
      }
      if (gen != _gen) return;
      next = _firstRetry * math.pow(2, math.min(_failures++, 2)).toInt();
      if (next > _maxRetry) next = _maxRetry;
    } finally {
      floor.cancel();
      if (gen == _gen) _inFlight = false;
    }
    if (gen == _gen) _schedule(next);
  }
}

typedef RemoteInputSend = Future<void> Function(
  List<Map<String, dynamic>> commands,
  int seq,
);

/// Sends commands in order without ever blocking the owner: the first goes out at once, and whatever is added while
/// it travels goes together in the next request.
class RemoteInputQueue {
  RemoteInputQueue({
    required this.send,
    required this.canBatch,
    required this.canResend,
    this.onRoundTrip,
    this.onRetry,
  });

  final RemoteInputSend send;
  final bool Function() canBatch;

  /// True when sending the same batch again cannot apply it twice.
  final bool Function() canResend;

  /// Time of each successful request, for the connection label.
  final void Function(Duration time)? onRoundTrip;

  /// The connection dropped and the batch is being sent again.
  final void Function()? onRetry;

  static const maxBatch = 20;
  static const maxPending = 200;
  static const _maxScroll = 2000.0;
  static const _retryAfter = Duration(milliseconds: 300);
  static const _retries = 3;

  final _pending = <_Pending>[];
  bool _sending = false;
  bool _closed = false;

  /// Starts from the clock: the server remembers recent numbers, and a reopened screen must not repeat them.
  int _seq = DateTime.now().millisecondsSinceEpoch * 1000;
  int _epoch = 0;
  Completer<void>? _idle;

  bool get busy => _sending || _pending.isNotEmpty;

  /// Completes when everything added so far was sent or failed.
  Future<void> get idle =>
      busy ? (_idle ??= Completer<void>()).future : Future<void>.value();

  /// Completes with null once the server accepted [command], or with the error. A dropped command gives
  /// [RemoteInputDropped].
  Future<Object?> add(Map<String, dynamic> command) {
    if (_closed || _pending.length >= maxPending) {
      return Future.value(const RemoteInputDropped());
    }
    if (_mergeScroll(command)) return _pending.last.done.future;
    final item = _Pending(command);
    _pending.add(item);
    unawaited(_drain());
    return item.done.future;
  }

  bool _mergeScroll(Map<String, dynamic> command) {
    final type = command['type'];
    if (_pending.isEmpty || (type != 'scroll' && type != 'wheel')) return false;
    final last = _pending.last.command;
    if (last['type'] != type) return false;
    final dx = (last['dx'] as num) + (command['dx'] as num);
    final dy = (last['dy'] as num) + (command['dy'] as num);
    if (dx.abs() > _maxScroll || dy.abs() > _maxScroll) return false;
    last['dx'] = dx;
    last['dy'] = dy;
    return true;
  }

  Future<void> _drain() async {
    if (_sending) return;
    _sending = true;
    final epoch = _epoch;
    while (epoch == _epoch && _pending.isNotEmpty) {
      final count = canBatch() ? math.min(maxBatch, _pending.length) : 1;
      final batch = _pending.sublist(0, count);
      _pending.removeRange(0, count);
      final commands = [for (final item in batch) item.command];
      final seq = ++_seq;
      Object? error;
      for (var attempt = 1; ; attempt++) {
        final watch = Stopwatch()..start();
        try {
          await send(commands, seq);
          onRoundTrip?.call(watch.elapsed);
          error = null;
          break;
        } catch (e) {
          error = e;
          if (epoch != _epoch || attempt > _retries || !_mayRepeat(e)) break;
          if (e is ApiException && e.status == null) onRetry?.call();
          await Future<void>.delayed(_retryAfter * attempt);
          if (epoch != _epoch) break;
        }
      }
      for (final item in batch) {
        item.finish(error);
      }
      // Later keys were meant for the state the failed ones would have made.
      if (error != null && epoch == _epoch) _dropPending();
    }
    if (epoch != _epoch) return;
    _sending = false;
    _finishIdle();
  }

  /// "Busy" means the server took nothing. A lost reply says nothing, so that is repeated only when the server
  /// recognises the number.
  bool _mayRepeat(Object error) =>
      error is ApiException &&
      (error.status == 429 || (error.status == null && canResend()));

  void _finishIdle() {
    final idle = _idle;
    _idle = null;
    if (idle != null && !idle.isCompleted) idle.complete();
  }

  void _dropPending() {
    for (final item in _pending) {
      item.finish(const RemoteInputDropped());
    }
    _pending.clear();
  }

  /// Forgets everything not sent yet, including typed text.
  void clear() {
    _epoch++;
    _sending = false;
    _dropPending();
    _finishIdle();
  }

  void close() {
    _closed = true;
    clear();
  }
}

class RemoteInputDropped implements Exception {
  const RemoteInputDropped();
}

class _Pending {
  _Pending(Map<String, dynamic> command) : command = {...command};
  final Map<String, dynamic> command;
  final done = Completer<Object?>();

  void finish(Object? error) {
    if (!done.isCompleted) done.complete(error);
  }
}

/// Splits text into pieces the server accepts, never inside a surrogate pair.
List<String> splitRemoteText(String text, {int max = 500}) {
  final out = <String>[];
  var start = 0;
  while (start < text.length) {
    var end = math.min(start + max, text.length);
    if (end < text.length && (text.codeUnitAt(end - 1) & 0xFC00) == 0xD800) {
      end--;
    }
    out.add(text.substring(start, end));
    start = end;
  }
  return out;
}

/// Connection label in plain words, from real round-trip times.
enum RemoteLink {
  connecting('Connecting'),
  good('Good'),
  slow('Slow'),
  verySlow('Very slow'),
  lost('Reconnecting');

  const RemoteLink(this.label);
  final String label;
}

class RemoteLinkMeter {
  double? _ms;
  bool _lost = false;

  void add(Duration time) {
    final ms = time.inMicroseconds / 1000;
    final old = _ms;
    _ms = old == null ? ms : old * .6 + ms * .4;
  }

  void failed() => _lost = true;
  void recovered() => _lost = false;

  RemoteLink get link {
    if (_lost) return RemoteLink.lost;
    final ms = _ms;
    if (ms == null) return RemoteLink.connecting;
    if (ms < 600) return RemoteLink.good;
    if (ms < 1500) return RemoteLink.slow;
    return RemoteLink.verySlow;
  }
}
