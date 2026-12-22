import 'dart:async';

import '../api/client.dart';

/// Small interface over Firebase Messaging so tests use a fake without starting Firebase.
abstract class FcmClient {
  Future<void> initialize();
  Future<void> requestPermission();
  Future<String?> getToken();
  Stream<String> get onTokenRefresh;
  Future<Map<String, dynamic>?> getInitialMessageData();
  Stream<Map<String, dynamic>> get onMessageOpenedAppData;
}

/// Route to open when the user taps an FCM alert notification.
String reviewLocationFromAlertData(Map<String, dynamic> data) {
  final jobId = int.tryParse('${data['job_id'] ?? ''}'.trim());
  if (jobId != null) {
    return '/jobs?stage=review&job_id=$jobId';
  }
  return '/jobs?stage=review';
}

/// Safe default when Firebase is not wired (for widget and unit tests).
class NoopFcmClient implements FcmClient {
  const NoopFcmClient();

  @override
  Future<void> initialize() async {}

  @override
  Future<void> requestPermission() async {}

  @override
  Future<String?> getToken() async => null;

  @override
  Stream<String> get onTokenRefresh => const Stream.empty();

  @override
  Future<Map<String, dynamic>?> getInitialMessageData() async => null;

  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData =>
      const Stream.empty();
}

/// Coordinates FCM token registration and alert tap routing.
class FcmController {
  FcmController({
    required this.fcm,
    required this.onOpenRoute,
    this.permissionAlreadyPrompted = false,
    this.onPermissionPrompted,
  });

  final FcmClient fcm;
  final void Function(String location) onOpenRoute;
  bool permissionAlreadyPrompted;
  final FutureOr<void> Function()? onPermissionPrompted;
  Future<void>? _initFuture;
  StreamSubscription<String>? _refreshSub;
  StreamSubscription<Map<String, dynamic>>? _openedSub;
  ApiClient? _client;
  String? _lastRegisteredKey;
  String? _inFlightKey;
  bool _started = false;
  bool _permissionRequested = false;
  bool _disposed = false;

  Future<void> _ensureInitialized() {
    return _initFuture ??= () async {
      try {
        await fcm.initialize();
      } catch (_) {}
    }();
  }

  Future<void> start() async {
    if (_started || _disposed) return;
    _started = true;
    await _ensureInitialized();
    if (_disposed) return;
    try {
      _refreshSub = fcm.onTokenRefresh.listen(
        (token) => unawaited(_registerToken(token)),
        onError: (_) {},
      );
    } catch (_) {}
    try {
      _openedSub = fcm.onMessageOpenedAppData.listen(
        _handleOpenedMessage,
        onError: (_) {},
      );
    } catch (_) {}
    try {
      final initial = await fcm.getInitialMessageData();
      if (!_disposed && initial != null) {
        _handleOpenedMessage(initial);
      }
    } catch (_) {}
  }

  void _handleOpenedMessage(Map<String, dynamic> data) {
    if (_disposed) return;
    onOpenRoute(reviewLocationFromAlertData(data));
  }

  Future<void> setClient(ApiClient? client) async {
    _client = client;
    if (_disposed || client == null) return;
    await _ensureInitialized();
    if (_disposed || _client != client) return;
    if (!_permissionRequested) {
      _permissionRequested = true;
      if (!permissionAlreadyPrompted) {
        try {
          await fcm.requestPermission();
        } catch (_) {}
        try {
          await onPermissionPrompted?.call();
        } catch (_) {}
      }
    }
    if (_disposed || _client != client) return;
    try {
      final token = await fcm.getToken();
      if (_disposed || _client != client || token == null || token.isEmpty) {
        return;
      }
      await _registerToken(token, client: client);
    } catch (_) {}
  }

  Future<void> _registerToken(String token, {ApiClient? client}) async {
    final target = client ?? _client;
    if (_disposed || target == null || token.isEmpty) return;
    final key = '${target.baseUrl}|${target.token}|$token';
    if (_lastRegisteredKey == key || _inFlightKey == key) return;
    _inFlightKey = key;
    try {
      await target.registerFcmToken(token);
      _lastRegisteredKey = key;
    } catch (_) {
      // Ignore registration failures so nothing scary is shown and the app stays unblocked.
    } finally {
      if (_inFlightKey == key) _inFlightKey = null;
    }
  }

  void dispose() {
    _disposed = true;
    unawaited(_refreshSub?.cancel());
    unawaited(_openedSub?.cancel());
  }
}
