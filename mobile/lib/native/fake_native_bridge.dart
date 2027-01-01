import 'package:flutter/foundation.dart';

import 'native_bridge.dart';

/// For tests: remembers what the app asked of Android and plays its answers.
///
/// `nativeBridgeProvider.overrideWithValue(FakeNativeBridge())`
class FakeNativeBridge implements NativeBridge {
  final looks = <NativeLook>[];

  /// Every notification that was sent, and null for every removal.
  final notices = <NoticeFacts?>[];

  /// What is in the shade now.
  NoticeFacts? notice;
  int forgotten = 0;

  /// Set to play a phone that does not allow notifications.
  bool allowed = true;
  String? folder;

  String? _swiped;
  NativeTap? _tap;
  VoidCallback? _listener;

  @override
  Future<void> setLook(NativeLook look) async => looks.add(look);

  @override
  Future<NoticeState> showRun(NoticeFacts facts) async {
    notices.add(facts);
    if (facts.stay <= Duration.zero) {
      notice = null;
      return NoticeState.ended;
    }
    if (_swiped == facts.runId) return NoticeState.swiped;
    if (!allowed) return NoticeState.off;
    notice = facts;
    return NoticeState.shown;
  }

  @override
  Future<void> hideRun({bool forget = false}) async {
    notices.add(null);
    notice = null;
    if (forget) {
      forgotten++;
      _swiped = null;
    }
  }

  /// The owner swipes the notification away.
  void swipe() {
    _swiped = notice?.runId;
    notice = null;
  }

  /// The owner taps the notification, or its Stop.
  void tap(String runId, {bool stop = false}) {
    _tap = NativeTap(runId: runId, askStop: stop);
    _listener?.call();
  }

  @override
  Future<NativeTap?> takeTap() async {
    final tap = _tap;
    _tap = null;
    return tap;
  }

  @override
  set onTapped(VoidCallback? listener) => _listener = listener;

  @override
  Future<String?> privateFolder() async => folder;
}
