import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/client.dart';

/// Small interface over Firebase Messaging so tests use a fake without starting Firebase.
abstract class FcmClient {
  Future<void> initialize();
  Future<void> requestPermission();
  Future<String?> getToken();
  Stream<String> get onTokenRefresh;
  Future<Map<String, dynamic>?> getInitialMessageData();
  Stream<Map<String, dynamic>> get onMessageOpenedAppData;

  /// Data of pushes that arrive while the app is open (used to sync with the server).
  Stream<Map<String, dynamic>> get onForegroundMessageData;
}

enum NotificationPermission { enabled, denied, unknown }

/// Optional capability: reads the device notification permission without prompting.
abstract class NotificationPermissionReader implements FcmClient {
  Future<NotificationPermission> readNotificationPermission();
}

/// Route to open when the user taps an FCM alert notification.
String reviewLocationFromAlertData(Map<String, dynamic> data) {
  final kind = '${data['kind'] ?? ''}'.trim().toLowerCase();
  final parsedJobId = int.tryParse('${data['job_id'] ?? ''}'.trim());
  final jobId = parsedJobId != null && parsedJobId > 0 ? parsedJobId : null;
  final parsedAttId = int.tryParse('${data['attention_id'] ?? ''}'.trim());
  final attId = parsedAttId != null && parsedAttId > 0 ? parsedAttId : null;
  if (kind == 'form_question') return '/questions';
  // LinkedIn, Naukri or Indeed ended a saved sign-in: open the screen that starts a new one.
  if (kind == 'site_login') return '/tools/login_platform';
  // A question or code a form waits for now: the page with exactly that one.
  if (attId != null && (kind == 'otp' || kind == 'question')) {
    return '/questions?attention_id=$attId';
  }
  if (kind == 'otp') return '/';
  if (const {'login', 'human_check', 'captcha'}.contains(kind) &&
      attId != null) {
    return '/attention/$attId/view';
  }
  if (kind == 'question' && jobId == null) return '/questions';
  if (kind == 'email_reply' || kind == 'reply') return '/inbox';
  if (kind == 'job_match') return '/jobs?stage=ready';
  if (kind == 'whatsapp_reply') return '/whatsapp';
  if (kind == 'key_alert') return '/settings';
  // A message that may or may not have gone out: only the owner can tell.
  if (kind == 'message_unknown') return '/decisions';
  // A shared service is down: Home says what is paused.
  if (kind == 'service') return '/';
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

  @override
  Stream<Map<String, dynamic>> get onForegroundMessageData =>
      const Stream.empty();
}

/// Registration means the server acknowledged this installation's token.
/// Android notification permission and actual delivery are separate checks.
enum PushRegistration {
  idle,
  registering,
  retrying,
  registered,
  rejected,
  failed,
}

/// Coordinates FCM token registration and alert tap routing.
class FcmController extends ValueNotifier<PushRegistration> {
  FcmController({
    required this.fcm,
    required this.onOpenRoute,
    this.permissionAlreadyPrompted = false,
    this.onPermissionPrompted,
    this.onSyncMessage,
  }) : super(PushRegistration.idle);

  final FcmClient fcm;
  final void Function(String location) onOpenRoute;
  bool permissionAlreadyPrompted;
  final FutureOr<void> Function()? onPermissionPrompted;
  final void Function(Map<String, dynamic> data)? onSyncMessage;

  static const _timeout = Duration(seconds: 15);
  static const _delays = [2, 4, 8, 16];
  Future<bool>? _initFuture;
  Future<void>? _permission;
  StreamSubscription<String>? _refreshSub;
  StreamSubscription<Map<String, dynamic>>? _openedSub;
  StreamSubscription<Map<String, dynamic>>? _foregroundSub;
  ApiClient? _client;
  Timer? _timer;
  int _attempt = 0;
  int _generation = 0;
  String? _pending;
  String? _registered;
  bool _busy = false;
  bool _disposed = false;

  Future<void> start() async {
    if (!_disposed) await _ensureInitialized();
  }

  Future<bool> _ensureInitialized() => _initFuture ??= _initialize();

  /// Unknown when the client cannot report it or the read fails.
  Future<NotificationPermission> readNotificationPermission() async {
    final client = fcm;
    if (_disposed || client is! NotificationPermissionReader) {
      return NotificationPermission.unknown;
    }
    try {
      if (!await _ensureInitialized()) return NotificationPermission.unknown;
      return await client.readNotificationPermission().timeout(_timeout);
    } catch (_) {
      return NotificationPermission.unknown;
    }
  }

  Future<bool> _initialize() async {
    try {
      // Convert synchronous plugin throws to asynchronous failures so that
      // the caller has stored the shared future before we clear it.
      await Future.sync(fcm.initialize).timeout(_timeout);
      if (_disposed) return false;
      _refreshSub ??= fcm.onTokenRefresh.listen(_refresh, onError: (_) {});
      _openedSub ??= fcm.onMessageOpenedAppData.listen(
        _handleOpenedMessage,
        onError: (_) {},
      );
      _foregroundSub ??= fcm.onForegroundMessageData.listen((data) {
        if (!_disposed) onSyncMessage?.call(data);
      }, onError: (_) {});
      unawaited(_openInitialMessage());
      return true;
    } catch (_) {
      // Only cache successful initialization. A retry must re-enter Firebase.
      _initFuture = null;
      return false;
    }
  }

  Future<void> _openInitialMessage() async {
    try {
      final initial = await fcm.getInitialMessageData();
      if (initial != null) _handleOpenedMessage(initial);
    } catch (_) {
      // A missing tap must not prevent registration.
    }
  }

  void _handleOpenedMessage(Map<String, dynamic> data) {
    if (!_disposed) onOpenRoute(reviewLocationFromAlertData(data));
  }

  Future<void> _prompt() async {
    try {
      await Future.sync(fcm.requestPermission);
    } catch (_) {
      _permission = null;
      rethrow;
    }
    if (_disposed) return;
    permissionAlreadyPrompted = true;
    try {
      final persist = onPermissionPrompted;
      if (persist != null) await Future.sync(persist).timeout(_timeout);
    } catch (_) {
      // Storage failure should not prevent registration in this session.
    }
  }

  Future<void> setClient(ApiClient? client) async {
    if (_disposed || identical(client, _client)) return;
    _generation++;
    _timer?.cancel();
    _attempt = 0;
    _busy = false;
    _pending = _registered = null;
    _client = client;
    if (client == null || identical(fcm, const NoopFcmClient())) {
      value = PushRegistration.idle;
      return;
    }
    await _register();
  }

  void _refresh(String token) {
    if (_disposed || _client == null || token.isEmpty || token == _pending) {
      return;
    }
    if (token == _registered && _pending == null) return;
    _pending = token;
    _attempt = 0;
    _timer?.cancel();
    if (!_busy) unawaited(_register());
  }

  Future<void> retry() async {
    if (_disposed ||
        _busy ||
        _client == null ||
        value == PushRegistration.registered) {
      return;
    }
    _timer?.cancel();
    _attempt = 0;
    await _register();
  }

  Future<void> _register() async {
    final client = _client;
    if (_disposed || client == null || _busy) return;
    final generation = _generation;
    bool current() => !_disposed && generation == _generation;
    _busy = true;
    value = PushRegistration.registering;
    String? sent;
    var rejected = false;
    try {
      if (!await _ensureInitialized() || !current()) return;
      if (!permissionAlreadyPrompted) await (_permission ??= _prompt());
      if (!current()) return;
      if (_pending == null) {
        final fetched = await fcm.getToken().timeout(_timeout);
        if (!current()) return;
        // A refresh received during getToken is fresher than its result.
        _pending ??= fetched;
      }
      sent = _pending;
      if (sent == null || sent.isEmpty) {
        _pending = null;
        return;
      }
      final saved = await client.registerFcmToken(sent);
      if (current() && saved && sent == _pending) {
        _registered = sent;
        _pending = null;
        value = PushRegistration.registered;
      }
    } on ApiException catch (e) {
      final status = e.status;
      rejected =
          status != null &&
          status >= 400 &&
          status < 500 &&
          status != 408 &&
          status != 429;
    } catch (_) {
      // Temporary platform and network errors share the bounded retry path.
    } finally {
      if (current()) {
        _busy = false;
        if (sent != null && _pending != null && sent != _pending) {
          // Serialize uploads so an old response cannot replace a refresh.
          unawaited(_register());
        } else if (value != PushRegistration.registered) {
          if (rejected) {
            _pending = null;
            value = PushRegistration.rejected;
          } else if (_attempt == _delays.length) {
            value = PushRegistration.failed;
          } else {
            value = PushRegistration.retrying;
            _timer = Timer(Duration(seconds: _delays[_attempt++]), _register);
          }
        }
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    unawaited(_refreshSub?.cancel());
    unawaited(_openedSub?.cancel());
    unawaited(_foregroundSub?.cancel());
    super.dispose();
  }
}
