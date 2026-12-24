import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';

import 'fcm_service.dart';

/// Real Firebase Cloud Messaging implementation used by the app entrypoint.
class FirebaseFcmClient implements NotificationPermissionReader {
  const FirebaseFcmClient();

  @override
  Future<NotificationPermission> readNotificationPermission() async {
    final settings = await FirebaseMessaging.instance.getNotificationSettings();
    return switch (settings.authorizationStatus) {
      AuthorizationStatus.authorized ||
      AuthorizationStatus.provisional => NotificationPermission.enabled,
      AuthorizationStatus.denied ||
      AuthorizationStatus.deniedPermanently => NotificationPermission.denied,
      _ => NotificationPermission.unknown,
    };
  }

  @override
  Future<void> initialize() async {
    if (Firebase.apps.isEmpty) {
      await Firebase.initializeApp();
    }
  }

  @override
  Future<void> requestPermission() async {
    final settings = await FirebaseMessaging.instance.getNotificationSettings();
    if (settings.authorizationStatus == AuthorizationStatus.notDetermined) {
      await FirebaseMessaging.instance.requestPermission();
    }
  }

  // Server sends notifications using standard FCM device registration tokens;
  // FID-based register() is disabled by default on Android.
  @override
  // ignore: deprecated_member_use
  Future<String?> getToken() => FirebaseMessaging.instance.getToken();

  @override
  Stream<String> get onTokenRefresh =>
      // ignore: deprecated_member_use
      FirebaseMessaging.instance.onTokenRefresh;

  @override
  Future<Map<String, dynamic>?> getInitialMessageData() async {
    final msg = await FirebaseMessaging.instance.getInitialMessage();
    return msg?.data;
  }

  @override
  Stream<Map<String, dynamic>> get onMessageOpenedAppData =>
      FirebaseMessaging.onMessageOpenedApp.map((m) => m.data);

  @override
  Stream<Map<String, dynamic>> get onForegroundMessageData =>
      FirebaseMessaging.onMessage.map((m) => m.data);
}
