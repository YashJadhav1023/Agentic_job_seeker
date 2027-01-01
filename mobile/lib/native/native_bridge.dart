import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../ui/theme.dart' show NrColors, NrPalette;

/// The theme as Android needs it: for the splash of the next start, the window
/// behind Flutter and the small icon of a notification.
@immutable
class NativeLook {
  const NativeLook({
    required this.palette,
    required this.dark,
    required this.ground,
    required this.accent,
  });

  factory NativeLook.of(NrPalette palette, Brightness brightness) {
    final colors = NrColors.forTheme(palette, brightness);
    return NativeLook(
      palette: palette,
      dark: brightness == Brightness.dark,
      ground: colors.ground,
      accent: colors.button,
    );
  }

  final NrPalette palette;
  final bool dark;
  final Color ground;
  final Color accent;

  @override
  bool operator ==(Object other) =>
      other is NativeLook &&
      other.palette == palette &&
      other.dark == dark &&
      other.ground == ground &&
      other.accent == accent;
  @override
  int get hashCode => Object.hash(palette, dark, ground, accent);
}

/// A tap on the notification of the running task.
@immutable
class NativeTap {
  const NativeTap({required this.runId, required this.askStop});
  final String runId;

  /// The owner tapped Stop. Nothing is stopped yet: open the task and ask with
  /// `cancelTask`, the same question as the Stop button in the app.
  final bool askStop;

  /// The page of the task.
  String get location => '/runs/${Uri.encodeComponent(runId)}';
}

/// What became of the notification.
enum NoticeState {
  /// It is there, or was replaced with the newer facts.
  shown,

  /// The owner swiped it away for this task. It stays away for this task.
  swiped,

  /// Notifications are not allowed. The app says nothing about it here.
  off,

  /// The last news is too old to show.
  ended,

  /// No Android, as in tests, or Android refused.
  unavailable,
}

/// Exactly what the notification shows. Built by `RunNotice` only.
@immutable
class NoticeFacts {
  const NoticeFacts({
    required this.runId,
    required this.title,
    required this.live,
    required this.seen,
    required this.isLive,
    required this.done,
    required this.total,
    required this.canStop,
    required this.heardAt,
    required this.stay,
  });

  final String runId;
  final String title;

  /// The words while the app is on the screen and hears from the server.
  final String live;

  /// The words as soon as it does not: "Last seen 9:05".
  final String seen;
  final bool isLive;
  final int? done;
  final int? total;
  final bool canStop;
  final DateTime heardAt;

  /// Android removes it after this time, also when the app is gone.
  final Duration stay;
}

/// Everything Dart asks of the Android side of this app, next to the updates.
/// Tests use `FakeNativeBridge`.
abstract class NativeBridge {
  Future<void> setLook(NativeLook look);
  Future<NoticeState> showRun(NoticeFacts facts);

  /// [forget] also forgets for which task it was swiped away. For a disconnect.
  Future<void> hideRun({bool forget = false});

  /// The tap that opened the app or came since the last call, once.
  Future<NativeTap?> takeTap();

  /// Called when a tap is waiting. Null stops it.
  set onTapped(VoidCallback? listener);

  /// A folder only this app can read, which Android never puts into a backup
  /// or on a new phone. Null when there is none.
  Future<String?> privateFolder();
}

/// Nothing here may ever break the app: a failure of Android is no news.
class ChannelNativeBridge implements NativeBridge {
  ChannelNativeBridge();

  static const _channel = MethodChannel('nextrole/native');

  Future<T?> _ask<T>(String method, [Map<String, Object?>? arguments]) async {
    try {
      return await _channel.invokeMethod<T>(method, arguments);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  Future<void> setLook(NativeLook look) => _ask('setLook', {
    'palette': look.palette.name,
    'dark': look.dark,
    'ground': look.ground.toARGB32(),
    'accent': look.accent.toARGB32(),
  });

  @override
  Future<NoticeState> showRun(NoticeFacts facts) async {
    final state = await _ask<String>('showRun', {
      'run': facts.runId,
      'title': facts.title,
      'live': facts.live,
      'seen': facts.seen,
      'isLive': facts.isLive,
      'done': facts.done,
      'total': facts.total,
      'canStop': facts.canStop,
      'heardAt': facts.heardAt.millisecondsSinceEpoch,
      'stayMs': facts.stay.inMilliseconds,
    });
    return NoticeState.values.asNameMap()[state] ?? NoticeState.unavailable;
  }

  @override
  Future<void> hideRun({bool forget = false}) =>
      _ask('hideRun', {'forget': forget});

  @override
  Future<NativeTap?> takeTap() async {
    final raw = await _ask<Map<Object?, Object?>>('takeTap');
    final run = raw?['run'];
    return run is String && run.isNotEmpty
        ? NativeTap(runId: run, askStop: raw?['stop'] == true)
        : null;
  }

  @override
  set onTapped(VoidCallback? listener) => _channel.setMethodCallHandler(
    listener == null
        ? null
        : (call) async {
            if (call.method == 'tapped') listener();
          },
  );

  @override
  Future<String?> privateFolder() => _ask<String>('privateFolder');
}

final nativeBridgeProvider = Provider<NativeBridge>(
  (ref) => ChannelNativeBridge(),
);
