import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'native/native_start.dart';
import 'notifications/firebase_fcm_client.dart';
import 'state/providers.dart';
import 'ui/app.dart';

void main(List<String> arguments) {
  final binding = WidgetsFlutterBinding.ensureInitialized();
  final container = ProviderContainer(
    overrides: [
      fcmClientProvider.overrideWithValue(const FirebaseFcmClient()),
      startLookProvider.overrideWithValue(startLook(arguments)),
    ],
  );
  startNative(container);
  unawaited(holdFirstFrame(binding, container.read(settingsProvider.future)));
  runApp(
    UncontrolledProviderScope(
      container: container,
      child: const JobSeekerApp(),
    ),
  );
}
