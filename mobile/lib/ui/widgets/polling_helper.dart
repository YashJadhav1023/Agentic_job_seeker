import 'dart:async';

import 'package:flutter/widgets.dart';

/// Adaptive polling controller: polls every [fastInterval] (6 s) when active
/// and every [idleInterval] (30 s) when idle, pausing in the background and
/// refreshing immediately on resume.
class AdaptivePoller {
  AdaptivePoller({
    required this.onPoll,
    this.fastInterval = const Duration(seconds: 6),
    this.idleInterval = const Duration(seconds: 30),
  });

  final VoidCallback onPoll;
  final Duration fastInterval;
  final Duration idleInterval;

  Timer? _timer;
  bool _active = false;
  bool _foreground = true;
  bool _visible = true;
  bool _disposed = false;

  bool get isActive => _active;
  bool get isForeground => _foreground;
  bool get isVisible => _visible;
  bool get isPaused => !_foreground || !_visible;
  Duration get interval => _active ? fastInterval : idleInterval;

  void start() {
    if (!_disposed && !isPaused) {
      _schedule();
    }
  }

  void setActive(bool active) {
    if (_active == active) return;
    _active = active;
    if (!_disposed && !isPaused) {
      _schedule();
    }
  }

  void setVisible(bool visible) {
    if (_visible == visible) return;
    _visible = visible;
    if (isPaused) {
      _timer?.cancel();
      _timer = null;
    } else if (!_disposed) {
      _schedule();
    }
  }

  void handleLifecycle(AppLifecycleState state) {
    final fg = state == AppLifecycleState.resumed;
    if (fg == _foreground) return;
    _foreground = fg;
    if (!_foreground) {
      _timer?.cancel();
      _timer = null;
    } else if (!isPaused && !_disposed) {
      onPoll();
      _schedule();
    }
  }

  void _schedule() {
    _timer?.cancel();
    if (_disposed || isPaused) {
      _timer = null;
      return;
    }
    _timer = Timer(interval, () {
      if (_disposed || isPaused) return;
      onPoll();
      _schedule();
    });
  }

  void dispose() {
    _disposed = true;
    _timer?.cancel();
    _timer = null;
  }
}
